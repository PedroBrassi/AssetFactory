from services.settings import get_settings
import json
import uuid
from pathlib import Path

from agents.image_agent import ROOT, ImageAgent


VALID_VIEWS = ("back", "left", "right")


class FluxTurnaroundService:
    """Gera vistas adicionais usando FLUX.3 e o ComfyUI local."""

    def __init__(self, image_agent=None):
        self.agent = image_agent or ImageAgent()
        self.settings = self.agent.settings

    def build_workflow(self, reference_filename, prompt, seed):
        workflow_path = self.settings.workflow_path("turnaround")
        if not workflow_path.is_file():
            raise FileNotFoundError(workflow_path)

        workflow = json.loads(
            workflow_path.read_text(encoding="utf-8-sig")
        )
        workflow = self.settings.workflow_models(workflow, "turnaround")

        workflow["28"]["inputs"]["value"] = prompt
        workflow["133"]["inputs"]["image"] = reference_filename

        workflow["9"]["inputs"]["filename_prefix"] = (
            "AscensaoFlux3_" + uuid.uuid4().hex[:10]
        )

        sampler = workflow["128:107"]["inputs"]
        sampler["steps"] = self.settings.data["flux"]["steps"]
        sampler["cfg"] = self.settings.data["flux"]["cfg"]
        sampler["seed"] = int(seed)

        return workflow

    def generate_view(self, name, reference_path, prompt, view, seed=None):
        self.agent._validate_name(name)

        if view not in VALID_VIEWS:
            raise ValueError(f"Vista invalida: {view}")

        reference_path = Path(reference_path).resolve()

        if not reference_path.is_file():
            raise FileNotFoundError(reference_path)

        if seed is None:
            seed = uuid.uuid4().int % (2**53)

        reference_filename, temporary_reference = (
            self.agent._prepare_reference_for_comfy(
                name, reference_path
            )
        )

        try:
            workflow = self.build_workflow(
                reference_filename=reference_filename,
                prompt=prompt,
                seed=seed
            )

            prompt_id, history = self.agent._submit_and_wait(workflow)

            images = (
                history.get("outputs", {})
                .get("9", {})
                .get("images", [])
            )

            if not images:
                raise RuntimeError(
                    f"FLUX.3 nao produziu imagem para {view}. "
                    f"Prompt ID: {prompt_id}"
                )

            output_dir = (
                self.agent._output_folder(name) / "candidates"
            )
            output_dir.mkdir(parents=True, exist_ok=True)

            destination = output_dir / f"{view}_candidate.png"

            self.agent._download_history_image(
                images[0], destination
            )

            return {
                "view": view,
                "image_path": destination,
                "prompt_id": prompt_id,
                "seed": seed
            }

        finally:
            temporary_reference.unlink(missing_ok=True)
