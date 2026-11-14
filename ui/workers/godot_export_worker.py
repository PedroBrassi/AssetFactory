import hashlib
import json
import shutil
import subprocess

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from ui.workers.optimization_worker import (
    ROOT,
    find_blender,
)


VALIDATOR_SCRIPT = (
    ROOT / "scripts" / "blender_validate_asset.py"
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as file:
        for block in iter(
            lambda: file.read(1024 * 1024),
            b"",
        ):
            digest.update(block)

    return digest.hexdigest()


class GodotExportWorker(QThread):
    status_changed = Signal(str)
    export_finished = Signal(dict)
    export_failed = Signal(str)

    def __init__(
        self,
        optimization_report_path,
        parent=None,
    ):
        super().__init__(parent)

        self.report_path = Path(
            optimization_report_path
        ).resolve()

    
    def run(self):
        try:
            result = self._export()

            if not isinstance(result, dict):
                raise RuntimeError(
                    "A exportação terminou sem "
                    "retornar um resultado válido."
                )

            required_fields = {
                "export_dir",
                "model",
                "manifest",
                "validation_status",
                "warnings",
                "triangles",
            }

            missing = required_fields - result.keys()

            if missing:
                raise RuntimeError(
                    "Resultado incompleto da exportação. "
                    f"Campos ausentes: {sorted(missing)}"
                )

            self.export_finished.emit(result)

        except Exception as error:
            print(
                "[GodotExportWorker] Erro:",
                repr(error),
                flush=True,
            )
            self.export_failed.emit(str(error))


    def _export(self):
        # ==================================
        # Verificar aprovação
        # ==================================

        if not self.report_path.is_file():
            raise FileNotFoundError(
                "Relatório de otimização não encontrado."
            )

        report = json.loads(
            self.report_path.read_text(
                encoding="utf-8"
            )
        )

        if report.get("status") != "APPROVED":
            raise RuntimeError(
                "A otimização precisa ser aprovada "
                "antes da exportação."
            )

        if not report.get("output"):
            raise RuntimeError(
                "Relatório sem caminho do GLB otimizado."
            )

        model = Path(report["output"]).resolve()

        if not model.is_file():
            raise FileNotFoundError(
                f"GLB otimizado não encontrado: {model}"
            )

        if model.suffix.lower() != ".glb":
            raise ValueError(
                "O modelo deve ter extensão .glb."
            )

        if not VALIDATOR_SCRIPT.is_file():
            raise FileNotFoundError(
                f"Validador não encontrado: "
                f"{VALIDATOR_SCRIPT}"
            )

        # ==================================
        # Preparar pasta versionada
        # ==================================

        # Estrutura esperada:
        # output/<asset>/blender/<modelo>.glb

        output_root = (ROOT / "output").resolve()

        try:
            relative_model = model.relative_to(output_root)
        except ValueError as error:
            raise RuntimeError(
                "O GLB precisa estar dentro da pasta output."
            ) from error

        if (
            len(relative_model.parts) != 3
            or relative_model.parts[1].lower() != "blender"
        ):
            raise RuntimeError(
                "Estrutura de saída não reconhecida."
            )

        asset_name = relative_model.parts[0]

        export_base = (
            output_root
            / asset_name
            / "exports"
            / "godot"
            / asset_name
        )

        export_base.mkdir(
            parents=True,
            exist_ok=True,
        )

        # Cria v001, v002, v003...
        # Sem sobrescrever versões existentes.

        version = 1

        while True:
            export_dir = (
                export_base / f"v{version:03d}"
            )

            try:
                export_dir.mkdir(
                    parents=False,
                    exist_ok=False,
                )
                break

            except FileExistsError:
                version += 1

        # ==================================
        # Executar exportação
        # ==================================

        try:
            return self._process(
                model,
                report,
                export_dir,
            )

        except Exception:
            # Remove somente a pasta desta
            # tentativa de exportação.
            shutil.rmtree(
                export_dir,
                ignore_errors=True,
            )
            raise



    def _process(
        self,
        model: Path,
        report: dict,
        export_dir: Path,
    ):
        self.status_changed.emit(
            "Executando validação no Blender..."
        )

        validation_path = (
            export_dir / "validation.json"
        )

        command = [
            str(find_blender()),
            "--background",
            "--factory-startup",
            "--python",
            str(VALIDATOR_SCRIPT),
            "--",
            str(model),
            str(validation_path),
        ]

        creationflags = 0

        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            creationflags = subprocess.CREATE_NO_WINDOW

        result = subprocess.run(
            command,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )

        if result.returncode != 0:
            raise RuntimeError(
                "Falha na validação do Blender:\n"
                + (result.stdout + "\n" + result.stderr)[-3000:]
            )

        if not validation_path.is_file():
            raise RuntimeError(
                "Blender não gerou validation.json."
            )

        validation = json.loads(
            validation_path.read_text(
                encoding="utf-8"
            )
        )

        if Path(
            validation.get("source", "")
        ).resolve() != model:
            raise RuntimeError(
                "O relatório de validação "
                "não corresponde ao GLB selecionado."
            )

        status = validation.get("status")

        if status not in ("PASS", "WARNING", "FAIL"):
            raise RuntimeError(
                f"Status de validação inválido: {status}"
            )

        if status == "FAIL":
            raise RuntimeError(
                "A validação encontrou erros impeditivos:\n"
                + "\n".join(
                    validation.get("errors", [])
                )
            )

        if validation["summary"]["total_triangles"] <= 0:
            raise RuntimeError(
                "O modelo não contém triângulos."
            )

        # ==================================
        # Exportar GLB sem alterar geometria
        # ==================================

        self.status_changed.emit(
            "Copiando GLB aprovado..."
        )

        destination = (
            export_dir / "model.glb"
        )

        shutil.copy2(
            model,
            destination,
        )

        original_hash = sha256_file(model)
        exported_hash = sha256_file(destination)

        if original_hash != exported_hash:
            raise RuntimeError(
                "Falha de integridade: hashes diferentes."
            )

        # Preservar relatório da otimização.
        shutil.copy2(
            self.report_path,
            export_dir / "optimization_report.json",
        )

        # ==================================
        # Manifesto
        # ==================================

        summary = validation["summary"]

        manifest = {
            "format": "AssetFactoryGodotExport",
            "schema_version": 1,
            "created_at": datetime.now().isoformat(),
            "target": "Godot 4",
            "asset_type": (
                "rigged" if summary["armatures"] > 0
                else "static"
            ),
            "model_file": "model.glb",
            "sha256": exported_hash,
            "source_model": str(model),
            "optimization_status": "APPROVED",
            "validation_status": status,
            "warnings": validation.get(
                "warnings", []
            ),
            "summary": summary,
            "files": {
                "model": "model.glb",
                "validation": "validation.json",
                "optimization": "optimization_report.json",
            },
            "notes": [
                "GLB copiado sem alteração de geometria.",
                "Validação executada no Blender.",
                "Importação final no Godot deve ser conferida.",
                "A presença de armature não garante rigging funcional.",
            ],
        }

        manifest_path = (
            export_dir / "manifest.json"
        )

        manifest_path.write_text(
            json.dumps(
                manifest,
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        self.status_changed.emit(
            "Exportação para Godot 4 concluída."
        )

        return {
            "export_dir": str(export_dir),
            "model": str(destination),
            "manifest": str(manifest_path),
            "validation_status": status,
            "warnings": validation.get(
                "warnings", []
            ),
            "triangles": summary["total_triangles"],
        }
