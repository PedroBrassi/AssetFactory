from services.settings import get_settings
"""Read-only NVIDIA telemetry; never imports CUDA or controls other processes."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET


@dataclass(frozen=True)
class GpuDevice:
    index: int
    uuid: str
    name: str
    total_mib: float | None
    used_mib: float | None
    free_mib: float | None
    utilization: float | None

    @property
    def memory_percent(self):
        if self.total_mib and self.used_mib is not None:
            return min(100.0, max(0.0, 100 * self.used_mib / self.total_mib))
        return None


@dataclass(frozen=True)
class GpuProcess:
    pid: int
    name: str
    service: str | None
    gpu_uuid: str | None
    memory_mib: float | None
    kind: str


@dataclass(frozen=True)
class GpuSnapshot:
    status: str
    devices: tuple = ()
    processes: tuple = ()
    notices: tuple = ()
    captured_at: float = 0.0


@dataclass(frozen=True)
class GpuAdvice:
    level: str
    text: str


def metric(text):
    """N/A stays unknown, rather than becoming a misleading zero."""
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(MiB|GiB|KiB|B|%)?\s*", text or "")
    if not match:
        return None
    value = float(match.group(1))
    return value * {"GiB": 1024, "KiB": 1 / 1024, "B": 1 / 1048576}.get(match.group(2), 1)


def identify_service(executable, command_line=""):
    text = (str(executable or "") + " " + str(command_line or "")).replace("\\", "/").casefold()
    if "/comfyui/" in text or "/iniciar_comfyui.py" in text:
        return "ComfyUI"
    if any(token in text for token in ("/hunyuan3d/", "/hunyuan3d-2/", "/hunyuan3d2_winportable/", "/iniciar_hunyuan_mv.py")):
        return "Hunyuan3D"
    return None


def parse_nvidia_xml(xml):
    if len(xml) > 8 * 1024 * 1024:
        raise ValueError("Resposta do driver maior que 8 MiB")
    root = ET.fromstring(xml)
    if root.tag != "nvidia_smi_log":
        raise ValueError("Resposta inesperada do driver NVIDIA")
    devices, processes = [], []
    for index, gpu in enumerate(root.findall("gpu")):
        uuid = gpu.findtext("uuid") or gpu.get("id") or f"gpu-{index}"
        devices.append(GpuDevice(
            index, uuid, gpu.findtext("product_name") or f"GPU {index}",
            metric(gpu.findtext("fb_memory_usage/total")),
            metric(gpu.findtext("fb_memory_usage/used")),
            metric(gpu.findtext("fb_memory_usage/free")),
            metric(gpu.findtext("utilization/gpu_util")),
        ))
        for process in gpu.findall("processes/process_info"):
            pid = process.findtext("pid") or ""
            if not pid.isdigit() or int(pid) <= 0:
                continue
            name = process.findtext("process_name") or "Processo não identificado"
            processes.append(GpuProcess(int(pid), name, identify_service(name), uuid,
                                        metric(process.findtext("used_memory")), process.findtext("type") or "Não informado"))
    return tuple(devices), tuple(processes)


def assess_gpu(snapshot, comfy_active=False, hunyuan_active=False):
    config = get_settings().data["gpu"]
    messages = []
    services = {p.service for p in snapshot.processes if p.service}
    comfy_active = comfy_active or "ComfyUI" in services
    hunyuan_active = hunyuan_active or "Hunyuan3D" in services
    shared = []
    for device in snapshot.devices:
        on_device = {p.service for p in snapshot.processes if p.gpu_uuid == device.uuid}
        if {"ComfyUI", "Hunyuan3D"}.issubset(on_device):
            shared.append(f"GPU {device.index}")
        if ((device.memory_percent is not None and device.memory_percent >= config["warning_percent"])
                or (device.free_mib is not None and device.free_mib < config["minimum_free_mib"])):
            messages.append(f"GPU {device.index} com pouca VRAM livre. Evite iniciar outro servidor antes de liberar memória.")
    if shared:
        messages.insert(0, "ComfyUI e Hunyuan3D estão usando a mesma " + ", ".join(shared)
                        + ". Encerre o servidor que não estiver em uso antes de gerar.")
    elif comfy_active and hunyuan_active:
        messages.insert(0, "ComfyUI e Hunyuan3D estão ativos ao mesmo tempo e podem disputar VRAM. Confira os processos antes de gerar.")
    if messages:
        return GpuAdvice("warning", " ".join(messages))
    if snapshot.status != "ok":
        return GpuAdvice("unavailable", "Leitura de GPU indisponível. " + " ".join(snapshot.notices))
    return GpuAdvice("ok", "Nenhum alerta de conflito detectado nesta leitura. Confira a VRAM livre antes de iniciar uma nova geração.")


def find_nvidia_smi():
    found = shutil.which("nvidia-smi")
    if found:
        return found
    for base, suffix in ((os.environ.get("SystemRoot", "C:/Windows"), "System32/nvidia-smi.exe"),
                         (os.environ.get("ProgramFiles", "C:/Program Files"), "NVIDIA Corporation/NVSMI/nvidia-smi.exe")):
        candidate = Path(base) / suffix
        if candidate.is_file():
            return str(candidate)
    return None


class GpuTelemetry:
    def __init__(self, nvidia_smi=None, runner=subprocess.run, metadata_provider=None):
        configured = get_settings().data["gpu"]["nvidia_smi"]
        self.nvidia_smi = (str(get_settings().path(configured)) if configured else find_nvidia_smi()) if nvidia_smi is None else nvidia_smi
        self.runner = runner
        self.metadata_provider = metadata_provider or self._process_metadata

    def _run(self, command, timeout):
        return self.runner(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, shell=False, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def _process_metadata(self, pids):
        if os.name != "nt":
            return []
        powershell = shutil.which("powershell.exe")
        if not powershell:
            raise RuntimeError("PowerShell indisponível para identificar os servidores")
        # Only validated integer PIDs enter this fixed read-only CIM query.
        filters = ["Name LIKE 'python%'"] + [f"ProcessId = {pid}" for pid in sorted(pids)[:256]]
        query = " OR ".join(filters)
        script = (
            "$ErrorActionPreference = 'Stop'; "
            "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(); "
            f'Get-CimInstance Win32_Process -Filter "{query}" | '
            "Select-Object ProcessId,Name,ExecutablePath,CommandLine | ConvertTo-Json -Compress"
        )
        result = self._run([powershell, "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script], 3)
        if result.returncode:
            raise RuntimeError("Não foi possível ler os detalhes dos processos")
        rows = json.loads(result.stdout.lstrip("\ufeff") or "[]")
        return [rows] if isinstance(rows, dict) else rows

    def collect(self, cancelled=lambda: False):
        stamp = time.time()
        devices, processes, notices = (), (), []
        if self.nvidia_smi:
            try:
                result = self._run([self.nvidia_smi, "-q", "-x"], 3)
                if result.returncode:
                    raise RuntimeError((result.stderr or result.stdout or "Driver indisponível").strip()[:300])
                devices, processes = parse_nvidia_xml(result.stdout)
                if not devices:
                    notices.append("Nenhuma GPU NVIDIA informada pelo driver.")
            except Exception as error:
                notices.append(f"Não foi possível consultar o driver NVIDIA: {error}")
        else:
            notices.append("nvidia-smi não encontrado; as métricas atuais exigem uma GPU e driver NVIDIA.")
        if cancelled():
            return GpuSnapshot("unavailable", captured_at=stamp)
        try:
            rows = self.metadata_provider({p.pid for p in processes})
            metadata = {int(row["ProcessId"]): row for row in rows if isinstance(row, dict) and str(row.get("ProcessId", "")).isdigit()}
            enriched = []
            for process in processes:
                row = metadata.get(process.pid, {})
                service = identify_service(row.get("ExecutablePath"), row.get("CommandLine")) or process.service
                name = row.get("ExecutablePath") or row.get("Name") or process.name
                enriched.append(GpuProcess(process.pid, name, service, process.gpu_uuid, process.memory_mib, process.kind))
            known_pids = {p.pid for p in processes}
            for pid, row in metadata.items():
                service = identify_service(row.get("ExecutablePath"), row.get("CommandLine"))
                if service and pid not in known_pids:
                    enriched.append(GpuProcess(pid, row.get("Name") or "Python", service, None, None, "Servidor local"))
            processes = tuple(enriched)
        except Exception:
            notices.append("Detalhes de processos indisponíveis; a identificação de servidores pode estar incompleta.")
        return GpuSnapshot("ok" if devices else "unavailable", devices, processes, tuple(notices), stamp)
