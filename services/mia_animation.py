"""Versioned MIA runs. The external Python/CUDA environment stays in WSL."""
from datetime import datetime
import json
from pathlib import Path, PureWindowsPath
import re
import shutil
import uuid

from services.animation_workspace import ROOT, digest, write_json


def wsl_path(value):
    path = PureWindowsPath(str(value))
    if not path.is_absolute() or not re.fullmatch(r"[A-Za-z]:", path.drive):
        raise ValueError("O MIA precisa de arquivos em uma unidade local do Windows.")
    return "/mnt/" + path.drive[0].lower() + "/" + "/".join(path.parts[1:])


def bridge_command(settings, mode, request):
    if mode not in ("check", "generate"):
        raise ValueError("Operação MIA inválida.")
    cfg = settings.data["mia"]
    # WSL resolves '~' for --cd; execute Python directly, without a shell.
    python = cfg["python"] or "./miniforge3/envs/" + cfg["environment"] + "/bin/python"
    return ["wsl.exe", "-d", cfg["distribution"], "--cd", "~", "--exec", python,
            wsl_path(ROOT / "scripts/mia_bridge.py"), mode, wsl_path(request)]


def create_run(source, asset_name, output_root, pose, no_fingers, animation):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", asset_name or ""):
        raise ValueError("Selecione um ativo válido.")
    if pose not in ("A-pose", "T-pose", "No") or animation not in ("none", "run"):
        raise ValueError("Opções MIA inválidas.")
    if type(no_fingers) is not bool:
        raise ValueError("Opção de dedos inválida.")
    source = Path(source).resolve()
    if source.suffix.lower() != ".glb" or not source.is_file():
        raise ValueError("Escolha um modelo estático GLB existente.")
    before = digest(source)
    folder = Path(output_root).resolve()/asset_name/"animation"/("mia_"+datetime.now().strftime("%Y%m%d_%H%M%S_")+uuid.uuid4().hex[:8])
    folder.mkdir(parents=True, exist_ok=False)
    shutil.copy2(source, folder/"input.glb")
    if digest(source) != before or digest(folder/"input.glb") != before:
        raise ValueError("A origem mudou durante a cópia.")
    write_json(folder/"report.json", {"schema_version": 1, "backend": "mia_v2", "status": "PROCESSING",
        "source": str(source), "source_sha256": before, "pose": pose,
        "no_fingers": no_fingers, "animation": animation})
    return folder


def load_result(folder):
    folder = Path(folder).resolve()
    report = json.loads((folder/"report.json").read_text(encoding="utf-8"))
    if report.get("backend") != "mia_v2" or report.get("status") != "READY_FOR_VISUAL_REVIEW":
        raise ValueError("Este resultado MIA ainda não está pronto para revisão.")
    if digest(folder/"input.glb") != report.get("source_sha256"):
        raise ValueError("O modelo de entrada deste resultado mudou.")
    for key,name in (("glb","model.glb"),("fbx","model.fbx"),("blend","review.blend")):
        if not (folder/name).is_file() or Path(report.get(key,"")).resolve() != folder/name:
            raise ValueError("Resultado MIA incompleto: "+name)
    return report
