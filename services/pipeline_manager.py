
import json
import os
import re
import uuid

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = ROOT / "output"

STAGES = (
    "image",
    "perspectives",
    "preparation",
    "reconstruction",
    "optimization",
    "export",
)

STATUSES = (
    "pending",
    "running",
    "awaiting_approval",
    "completed",
    "rejected",
    "failed",
    "skipped",
)

NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class PipelineManager:
    """
    Gerencia o estado persistente dos ativos.

    Não executa IA ou Blender.
    Não sobrescreve arquivos de modelos.
    """

    def __init__(self, output_root=None):
        self.output_root = Path(
            output_root or OUTPUT_ROOT
        ).resolve()

        self.output_root.mkdir(
            parents=True,
            exist_ok=True,
        )

    def _validate_name(self, name):
        if not isinstance(name, str):
            raise ValueError("O nome deve ser texto.")

        if not NAME_PATTERN.fullmatch(name):
            raise ValueError(
                "Use apenas letras ASCII, "
                "números, hífen e sublinhado."
            )

        return name

    def asset_dir(self, name):
        name = self._validate_name(name)
        return self.output_root / name

    def manifest_path(self, name):
        return (
            self.asset_dir(name)
            / "pipeline_state.json"
        )

    def _save(self, name, data):
        path = self.manifest_path(name)
        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        data["updated_at"] = utc_now()

        temporary = path.with_name(
            path.name + "." + uuid.uuid4().hex + ".tmp"
        )

        try:
            temporary.write_text(
                json.dumps(
                    data,
                    indent=2,
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            os.replace(temporary, path)

        finally:
            if temporary.exists():
                temporary.unlink()

        return deepcopy(data)

    def create_asset(self, name):
        name = self._validate_name(name)
        path = self.manifest_path(name)

        if path.exists():
            raise FileExistsError(
                f"O ativo já existe: {name}"
            )

        now = utc_now()

        data = {
            "schema_version": 1,
            "name": name,
            "created_at": now,
            "updated_at": now,
            "current_stage": "image",
            "stages": {
                stage: {
                    "status": "pending",
                    "started_at": None,
                    "finished_at": None,
                    "error": None,
                    "files": {},
                }
                for stage in STAGES
            },
        }

        return self._save(name, data)

    def load_asset(self, name):
        path = self.manifest_path(name)

        if not path.is_file():
            raise FileNotFoundError(
                f"Estado do ativo não encontrado: {name}"
            )

        data = json.loads(
            path.read_text(encoding="utf-8")
        )

        if (
            data.get("schema_version") != 1
            or data.get("name") != name
            or not isinstance(data.get("stages"), dict)
        ):
            raise ValueError(
                "Manifesto inválido ou incompatível."
            )

        for stage in STAGES:
            if stage not in data["stages"]:
                raise ValueError(
                    f"Etapa ausente: {stage}"
                )

        return data

    def get_or_create(self, name):
        if self.manifest_path(name).is_file():
            return self.load_asset(name)

        return self.create_asset(name)

    def update_stage(
        self,
        name,
        stage,
        status,
        files=None,
        error=None,
    ):
        if stage not in STAGES:
            raise ValueError(
                f"Etapa desconhecida: {stage}"
            )

        if status not in STATUSES:
            raise ValueError(
                f"Status inválido: {status}"
            )

        if files is not None and not isinstance(files, dict):
            raise TypeError(
                "O argumento files deve ser um dicionário."
            )

        data = self.get_or_create(name)
        item = data["stages"][stage]

        if status in ("awaiting_approval", "completed") and files:
            for key, value in files.items():
                path = Path(value).resolve()

                if not path.is_file():
                    raise FileNotFoundError(path)

                item["files"][str(key)] = str(path)

        now = utc_now()

        if status == "running":
            item["started_at"] = now
            item["finished_at"] = None
            item["error"] = None

        elif status in (
            "awaiting_approval",
            "completed",
            "rejected",
            "failed",
            "skipped",
        ):
            item["finished_at"] = now
            item["error"] = (
                str(error)
                if status == "failed" and error
                else None
            )

        item["status"] = status
        data["current_stage"] = stage

        return self._save(name, data)

    def register_model(self, name, model_path):
        model = Path(model_path).resolve()

        if not model.is_file():
            raise FileNotFoundError(model)

        if model.suffix.lower() != ".glb":
            raise ValueError(
                "O modelo precisa ser um GLB."
            )

        return self.update_stage(
            name=name,
            stage="reconstruction",
            status="completed",
            files={"model": model},
        )

    def list_assets(self):
        results = []

        for path in sorted(
            self.output_root.iterdir()
        ):
            if not path.is_dir():
                continue

            manifest = (
                path / "pipeline_state.json"
            )

            if not manifest.is_file():
                continue

            try:
                results.append(
                    self.load_asset(path.name)
                )
            except (
                OSError,
                ValueError,
                KeyError,
            ):
                continue

        return results

    def summary(self, name):
        data = self.load_asset(name)

        return {
            "name": data["name"],
            "current_stage": data["current_stage"],
            "updated_at": data["updated_at"],
            "stages": {
                stage: value["status"]
                for stage, value
                in data["stages"].items()
            },
        }
