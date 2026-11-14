import json
import os
import re
import shutil
import subprocess

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThread, Signal

ROOT = Path(__file__).resolve().parents[2]

OPTIMIZER_SCRIPT = (
    ROOT / "scripts" / "blender_optimize_mesh.py"
)

BLENDER_INSTALL_DIR = Path(
    r"C:\Program Files\Blender Foundation"
)

QUALITY_PROFILES = {
    "conservador": 0.90,
    "equilibrado": 0.70,
    "agressivo": 0.50,
}


def find_blender():
    """
    Localiza automaticamente o executável do Blender.

    Prioriza a instalação mais recente encontrada
    em Program Files.
    """

    candidates = []

    if BLENDER_INSTALL_DIR.is_dir():
        candidates.extend(
            BLENDER_INSTALL_DIR.glob(
                "Blender */blender.exe"
            )
        )

    def version_key(path):
        match = re.search(
            r"Blender\s+(\d+)\.(\d+)",
            str(path.parent),
            flags=re.IGNORECASE,
        )

        if match:
            return (
                int(match.group(1)),
                int(match.group(2)),
            )

        return (0, 0)

    candidates.sort(
        key=version_key,
        reverse=True,
    )

    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()

    # Alternativa: Blender disponível no PATH.
    executable = shutil.which("blender")

    if executable:
        return Path(executable).resolve()

    raise FileNotFoundError(
        "Blender não encontrado. "
        "Verifique a instalação ou o PATH."
    )


class OptimizationWorker(QThread):
    """
    Executa o Blender em um processo separado.

    Não altera o GLB de origem.
    """

    optimization_started = Signal()
    status_changed = Signal(str)
    log_received = Signal(str)
    optimization_finished = Signal(dict)
    optimization_failed = Signal(str)

    def __init__(
        self,
        source_path,
        profile="equilibrado",
        parent=None,
    ):
        super().__init__(parent)

        self.source_path = Path(
            source_path
        ).resolve()

        self.profile = profile

    def run(self):
        self.optimization_started.emit()

        try:
            self._execute()

        except Exception as error:
            self.optimization_failed.emit(
                str(error)
            )

    def _execute(self):
        # ==================================
        # Validação
        # ==================================

        if self.profile not in QUALITY_PROFILES:
            raise ValueError(
                "Perfil de otimização inválido: "
                f"{self.profile}"
            )

        if not self.source_path.is_file():
            raise FileNotFoundError(
                f"GLB não encontrado: "
                f"{self.source_path}"
            )

        if self.source_path.suffix.lower() != ".glb":
            raise ValueError(
                "O arquivo de origem deve ser .glb."
            )

        if not OPTIMIZER_SCRIPT.is_file():
            raise FileNotFoundError(
                f"Script não encontrado: "
                f"{OPTIMIZER_SCRIPT}"
            )

        ratio = QUALITY_PROFILES[
            self.profile
        ]

        blender = find_blender()

        self.status_changed.emit(
            f"Blender localizado: {blender.parent.name}"
        )

        # ==================================
        # Arquivos de saída
        # ==================================

        output_dir = (
            self.source_path.parent / "blender"
        )

        output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        base_name = (
            f"{self.source_path.stem}_"
            f"{self.profile}_{timestamp}"
        )

        destination = (
            output_dir / f"{base_name}.glb"
        )

        report_path = (
            output_dir / f"{base_name}.json"
        )

        # ==================================
        # Comando Blender
        # ==================================

        command = [
            str(blender),
            "--background",
            "--factory-startup",
            "--python",
            str(OPTIMIZER_SCRIPT),
            "--",
            str(self.source_path),
            str(destination),
            str(report_path),
            str(ratio),
        ]

        self.status_changed.emit(
            "Importando e otimizando malha..."
        )

        self.log_received.emit(
            "[OptimizationWorker] Iniciando Blender."
        )

        # ==================================
        # Execução externa
        # ==================================

        startup_info = None

        if os.name == "nt":
            startup_info = (
                subprocess.STARTUPINFO()
            )

            startup_info.dwFlags |= (
                subprocess.STARTF_USESHOWWINDOW
            )

        process = subprocess.Popen(
            command,
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            startupinfo=startup_info,
        )

        output_lines = []

        assert process.stdout is not None

        for line in process.stdout:
            clean_line = line.rstrip()

            if not clean_line:
                continue

            output_lines.append(clean_line)

            self.log_received.emit(
                clean_line
            )

            if "Starting glTF 2.0 export" in clean_line:
                self.status_changed.emit(
                    "Exportando GLB otimizado..."
                )

        return_code = process.wait()

        if return_code != 0:
            recent_logs = "\n".join(
                output_lines[-15:]
            )

            raise RuntimeError(
                "O Blender falhou "
                f"(código {return_code}).\n\n"
                f"{recent_logs}"
            )

        # ==================================
        # Verificação dos resultados
        # ==================================

        if not destination.is_file():
            raise RuntimeError(
                "O Blender terminou, mas "
                "não gerou o GLB."
            )

        if not report_path.is_file():
            raise RuntimeError(
                "O Blender terminou, mas "
                "não gerou o relatório JSON."
            )

        with destination.open("rb") as file:
            signature = file.read(4)

        if signature != b"glTF":
            raise RuntimeError(
                "O GLB otimizado é inválido."
            )

        report = json.loads(
            report_path.read_text(
                encoding="utf-8"
            )
        )

        if report.get("status") != (
            "PENDING_VISUAL_APPROVAL"
        ):
            raise RuntimeError(
                "Status inesperado no relatório."
            )

        # Metadados utilizados pela interface.
        report["profile"] = self.profile
        report["report_path"] = str(
            report_path
        )

        self.status_changed.emit(
            "Otimização concluída. "
            "Aguardando aprovação visual."
        )

        self.optimization_finished.emit(
            report
        )
