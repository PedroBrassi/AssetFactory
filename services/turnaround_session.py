import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from agents.image_agent import ROOT, ImageAgent
from services.flux_turnaround import FluxTurnaroundService


VIEWS = ("front", "back", "left", "right")
GENERATED_VIEWS = ("back", "left", "right")

VIEW_ANGLES = {
    "back": "direct rear view, camera rotated 180 degrees",
    "left": "strict left side profile, camera rotated 90 degrees",
    "right": "strict right side profile, camera rotated 90 degrees",
}


def default_prompt(view, description):
    angle = VIEW_ANGLES[view]

    return (
        f"Use the provided image as the exact visual reference. "
        f"Show the SAME subject from this camera angle: {angle}. "
        f"Subject description: {description}. "
        "Preserve identity, silhouette, proportions, materials, "
        "clothing, colors, accessories and artistic style. "
        "Show exactly one complete subject, centered, with the "
        "same pose and consistent lighting. "
        "Use a neutral background. No text or extra subjects. "
        "Reveal the surfaces visible from the requested angle."
    )


def now():
    return datetime.now(timezone.utc).isoformat()


class TurnaroundSession:
    def __init__(self, name):
        self.agent = ImageAgent()
        self.agent._validate_name(name)

        self.name = name
        self.folder = ROOT / "output" / name / "images"
        self.metadata_path = self.folder / "turnaround_session.json"
        self.flux = FluxTurnaroundService(self.agent)

    def save(self, data):
        self.folder.mkdir(parents=True, exist_ok=True)
        data["updated_at"] = now()

        temporary = self.metadata_path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
        os.replace(temporary, self.metadata_path)

    def load(self):
        if not self.metadata_path.is_file():
            raise FileNotFoundError(
                f"Sessao inexistente: {self.metadata_path}"
            )

        data = json.loads(
            self.metadata_path.read_text(encoding="utf-8-sig")
        )

        if data.get("name") != self.name:
            raise ValueError("Nome inconsistente nos metadados.")

        return data

    def start(self, description):
        if self.metadata_path.exists():
            raise FileExistsError(
                "Ja existe uma sessao para este nome. "
                "Use a opcao de retomar."
            )

        base = self.folder / "base.png"
        if not base.is_file():
            raise FileNotFoundError(
                f"Imagem base nao encontrada: {base}"
            )

        front = self.folder / "front.png"
        if not front.exists():
            shutil.copy2(base, front)

        data = {
            "name": self.name,
            "description": description,
            "status": "in_progress",
            "created_at": now(),
            "views": {
                "front": {
                    "approved": True,
                    "prompt": description,
                    "attempts": 0,
                }
            },
        }

        for view in GENERATED_VIEWS:
            data["views"][view] = {
                "approved": False,
                "prompt": default_prompt(view, description),
                "attempts": 0,
            }

        self.save(data)
        return data

    def pending_views(self):
        data = self.load()
        pending = []

        for view in GENERATED_VIEWS:
            approved = data["views"][view]["approved"]
            exists = (self.folder / f"{view}.png").is_file()

            if not (approved and exists):
                pending.append(view)

        return pending

    def generate_candidate(self, view, prompt=None):
        if view not in GENERATED_VIEWS:
            raise ValueError(f"Vista invalida: {view}")

        data = self.load()
        info = data["views"][view]

        if info["approved"] and (
            self.folder / f"{view}.png"
        ).is_file():
            raise RuntimeError(
                f"Vista {view} ja aprovada."
            )

        if prompt is not None:
            if not prompt.strip():
                raise ValueError("Prompt vazio.")
            info["prompt"] = prompt.strip()

        info["attempts"] += 1
        self.save(data)

        result = self.flux.generate_view(
            name=self.name,
            reference_path=self.folder / "front.png",
            prompt=info["prompt"],
            view=view,
        )

        info["candidate"] = str(
            Path("candidates") / f"{view}_candidate.png"
        )
        info["prompt_id"] = result["prompt_id"]
        info["seed"] = result["seed"]

        self.save(data)
        return result

    def approve(self, view):
        if view not in GENERATED_VIEWS:
            raise ValueError(f"Vista invalida: {view}")

        data = self.load()
        info = data["views"][view]

        if info["approved"] and (
            self.folder / f"{view}.png"
        ).is_file():
            return self.folder / f"{view}.png"

        candidate = (
            self.folder / "candidates" /
            f"{view}_candidate.png"
        )

        if not candidate.is_file():
            raise FileNotFoundError(
                f"Candidato nao encontrado: {candidate}"
            )

        destination = self.folder / f"{view}.png"
        shutil.copy2(candidate, destination)

        info["approved"] = True
        info["approved_at"] = now()

        self.save(data)

        if not self.pending_views():
            data["status"] = "completed"
            data["completed_at"] = now()
            self.save(data)

        return destination

    def summary(self):
        data = self.load()

        return {
            "name": self.name,
            "status": data["status"],
            "approved": {
                view: bool(
                    data["views"][view]["approved"]
                    and (self.folder / f"{view}.png").is_file()
                )
                for view in VIEWS
            },
            "pending": self.pending_views(),
        }
