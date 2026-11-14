from services.settings import get_settings
import json
import time
import uuid
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

class ImageAgent:
    def __init__(self, settings=None):
        self.settings = settings or get_settings()
        self.config = {"server_url": self.settings.comfy_url,
                       **{"default_" + key: value for key, value in self.settings.image.items()}}
        self.url = self.settings.comfy_url
        self.comfy_root = self.settings.comfy_app
        self.comfy_input = self.comfy_root / "input"

    def request_json(self, endpoint, data=None):
        payload = None if data is None else json.dumps(data).encode("utf-8")
        req = urllib.request.Request(
            self.url + endpoint,
            data=payload,
            headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {error.code}: {detail}") from error

    def diagnose(self):
        try:
            stats = self.request_json("/system_stats")
            nodes = self.request_json("/object_info")
            return {
                "status": "PASS",
                "devices": stats.get("devices", []),
                "node_count": len(nodes)
            }
        except Exception as error:
            return {"status": "FAIL", "error": str(error)}

    def _validate_name(self, name):
        if not name or not all(
            c.isascii() and (c.isalnum() or c in "-_")
            for c in name
        ):
            raise ValueError("Nome invalido: use letras, numeros, - e _.")

    def _output_folder(self, name):
        folder = ROOT / "output" / name / "images"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def _submit_and_wait(self, workflow):
        response = self.request_json("/prompt", {
            "prompt": workflow,
            "client_id": str(uuid.uuid4())
        })

        prompt_id = response.get("prompt_id")
        if not prompt_id:
            raise RuntimeError(f"Workflow rejeitado: {response}")

        print("[ImageAgent] ID:", prompt_id)

        deadline = time.monotonic() + 900
        history = None

        while time.monotonic() < deadline:
            data = self.request_json("/history/" + prompt_id)
            if prompt_id in data:
                history = data[prompt_id]
                break
            time.sleep(3)

        if history is None:
            raise TimeoutError(
                "Tempo esgotado. Confira o terminal do ComfyUI."
            )

        if history.get("status", {}).get("status_str") == "error":
            raise RuntimeError(
                "Erro na execucao: " +
                json.dumps(history.get("status"), default=str)
            )

        return prompt_id, history

    def _download_history_image(self, image_info, destination):
        query = urllib.parse.urlencode({
            "filename": image_info["filename"],
            "subfolder": image_info.get("subfolder", ""),
            "type": image_info.get("type", "output")
        })

        with urllib.request.urlopen(
            self.url + "/view?" + query, timeout=60
        ) as result:
            content = result.read()

        if not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError("O servidor nao retornou um PNG valido.")

        destination.write_bytes(content)

    def generate(self, name, prompt, negative=None, seed=None):
        seed = self.settings.image["seed"] if seed is None else seed
        if seed == -1:
            seed = uuid.uuid4().int % (2**53)
        self._validate_name(name)
        folder = self._output_folder(name)

        negative = negative or self.config["default_negative_prompt"]
        checkpoint = self.settings.models["sdxl_checkpoint"]

        workflow = {
            "4": {
                "class_type": "CheckpointLoaderSimple",
                "inputs": {"ckpt_name": checkpoint}
            },
            "5": {
                "class_type": "EmptyLatentImage",
                "inputs": {
                    "width": self.settings.image["width"],
                    "height": self.settings.image["height"],
                    "batch_size": self.settings.image["batch_size"]
                }
            },
            "6": {
                "class_type": "CLIPTextEncode",
                "inputs": {"text": prompt, "clip": ["4", 1]}
            },
            "7": {
                "class_type": "CLIPTextEncode",
                "inputs": {"text": negative, "clip": ["4", 1]}
            },
            "3": {
                "class_type": "KSampler",
                "inputs": {
                    "model": ["4", 0],
                    "positive": ["6", 0],
                    "negative": ["7", 0],
                    "latent_image": ["5", 0],
                    "seed": seed,
                    "steps": self.settings.image["steps"],
                    "cfg": self.settings.image["cfg"],
                    "sampler_name": self.settings.image["sampler"],
                    "scheduler": self.settings.image["scheduler"],
                    "denoise": 1.0
                }
            },
            "8": {
                "class_type": "VAEDecode",
                "inputs": {
                    "samples": ["3", 0],
                    "vae": ["4", 2]
                }
            },
            "9": {
                "class_type": "SaveImage",
                "inputs": {
                    "images": ["8", 0],
                    "filename_prefix": "AssetFactory"
                }
            }
        }

        (folder / "workflow_api.json").write_text(
            json.dumps(workflow, indent=2),
            encoding="utf-8"
        )

        print("[ImageAgent] Enviando workflow ao ComfyUI...")
        prompt_id, history = self._submit_and_wait(workflow)

        images = history.get("outputs", {}).get("9", {}).get("images", [])
        if not images:
            raise RuntimeError(
                "Workflow finalizou sem imagem: " +
                json.dumps(history.get("status"), default=str)
            )

        path = folder / "base.png"
        self._download_history_image(images[0], path)

        report = {
            "name": name,
            "checkpoint": checkpoint,
            "prompt": prompt,
            "negative_prompt": negative,
            "seed": seed,
            "prompt_id": prompt_id,
            "image": str(path),
            "status": "PASS"
        }

        (folder / "image_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

        print("[ImageAgent] Imagem salva:", path)
        return path

    def _prepare_reference_for_comfy(self, name, source_path):
        if not source_path.exists():
            raise FileNotFoundError(f"Referencia nao encontrada: {source_path}")

        self.comfy_input.mkdir(parents=True, exist_ok=True)

        comfy_name = f"ascensao_ref_{name}_{uuid.uuid4().hex[:8]}.png"
        comfy_path = self.comfy_input / comfy_name
        shutil.copy2(source_path, comfy_path)
        return comfy_name, comfy_path

    def _build_multiview_workflow(
        self,
        reference_filename,
        positive_prompt,
        negative_prompt,
        seed
    ):
        checkpoint = self.settings.models["sdxl_checkpoint"]

        return {
            "1": {
                "class_type": "CheckpointLoaderSimple",
                "inputs": {
                    "ckpt_name": checkpoint
                }
            },
            "2": {
                "class_type": "CLIPVisionLoader",
                "inputs": {
                    "clip_name": self.settings.models["clip_vision"]
                }
            },
            "3": {
                "class_type": "IPAdapterModelLoader",
                "inputs": {
                    "ipadapter_file": self.settings.models["ipadapter"]
                }
            },
            "4": {
                "class_type": "LoadImage",
                "inputs": {
                    "image": reference_filename
                }
            },
            "5": {
                "class_type": "IPAdapterAdvanced",
                "inputs": {
                    "model": ["1", 0],
                    "ipadapter": ["3", 0],
                    "clip_vision": ["2", 0],
                    "image": ["4", 0],
                    "weight": 0.70,
                    "weight_type": "style and composition",
                    "combine_embeds": "concat",
                    "start_at": 0.0,
                    "end_at": 0.85,
                    "embeds_scaling": "V only"
                }
            },
            "6": {
                "class_type": "EmptyLatentImage",
                "inputs": {
                    "width": self.settings.image["width"],
                    "height": self.settings.image["height"],
                    "batch_size": self.settings.image["batch_size"]
                }
            },
            "7": {
                "class_type": "CLIPTextEncode",
                "inputs": {
                    "text": positive_prompt,
                    "clip": ["1", 1]
                }
            },
            "8": {
                "class_type": "CLIPTextEncode",
                "inputs": {
                    "text": negative_prompt,
                    "clip": ["1", 1]
                }
            },
            "9": {
                "class_type": "KSampler",
                "inputs": {
                    "model": ["5", 0],
                    "positive": ["7", 0],
                    "negative": ["8", 0],
                    "latent_image": ["6", 0],
                    "seed": seed,
                    "steps": self.settings.image["steps"],
                    "cfg": self.settings.image["cfg"],
                    "sampler_name": self.settings.image["sampler"],
                    "scheduler": self.settings.image["scheduler"],
                    "denoise": 1.0
                }
            },
            "10": {
                "class_type": "VAEDecode",
                "inputs": {
                    "samples": ["9", 0],
                    "vae": ["1", 2]
                }
            },
            "11": {
                "class_type": "SaveImage",
                "inputs": {
                    "images": ["10", 0],
                    "filename_prefix": "AscensaoMultiview"
                }
            }
        }

    def generate_multiview(self, name, seed=None):
        seed = self.settings.image["seed"] if seed is None else seed
        if seed == -1:
            seed = uuid.uuid4().int % (2**53)
        self._validate_name(name)
        folder = self._output_folder(name)
        base_path = folder / "base.png"

        if not base_path.exists():
            raise FileNotFoundError(
                f"base.png nao encontrado em {base_path}"
            )

        front_path = folder / "front.png"
        shutil.copy2(base_path, front_path)

        negative = self.config["default_negative_prompt"]

        reference_filename, comfy_ref_path = self._prepare_reference_for_comfy(
            name, base_path
        )

        views = {
            "back": (
                "Full body character turnaround sheet, back view, "
                "same character as reference image, same clothes, same colors, "
                "same hairstyle, same proportions, Greek fantasy hero, "
                "stylized illustrated fantasy game art, hand-painted look, "
                "neutral A-pose, arms slightly away from the body, "
                "standing upright, symmetrical anatomy, feet fully visible, "
                "centered character, plain neutral background, "
                "orthographic character sheet, soft even lighting, "
                "single character, no text, no props"
            ),
            "left": (
                "Full body character turnaround sheet, left side view, "
                "same character as reference image, same clothes, same colors, "
                "same hairstyle, same proportions, Greek fantasy hero, "
                "stylized illustrated fantasy game art, hand-painted look, "
                "neutral A-pose, arms slightly away from the body, "
                "standing upright, symmetrical anatomy, feet fully visible, "
                "centered character, plain neutral background, "
                "orthographic character sheet, soft even lighting, "
                "single character, no text, no props"
            ),
            "right": (
                "Full body character turnaround sheet, right side view, "
                "same character as reference image, same clothes, same colors, "
                "same hairstyle, same proportions, Greek fantasy hero, "
                "stylized illustrated fantasy game art, hand-painted look, "
                "neutral A-pose, arms slightly away from the body, "
                "standing upright, symmetrical anatomy, feet fully visible, "
                "centered character, plain neutral background, "
                "orthographic character sheet, soft even lighting, "
                "single character, no text, no props"
            )
        }

        report = {
            "name": name,
            "reference": str(base_path),
            "front": str(front_path),
            "views": {},
            "status": "IN_PROGRESS"
        }

        try:
            for index, (view_name, positive_prompt) in enumerate(views.items(), start=1):
                print(f"[ImageAgent] Gerando vista: {view_name}")

                workflow = self._build_multiview_workflow(
                    reference_filename=reference_filename,
                    positive_prompt=positive_prompt,
                    negative_prompt=negative,
                    seed=seed + index
                )

                (folder / f"workflow_{view_name}.json").write_text(
                    json.dumps(workflow, indent=2),
                    encoding="utf-8"
                )

                prompt_id, history = self._submit_and_wait(workflow)

                images = history.get("outputs", {}).get("11", {}).get("images", [])
                if not images:
                    raise RuntimeError(
                        f"Sem imagem para {view_name}: " +
                        json.dumps(history.get("status"), default=str)
                    )

                output_path = folder / f"{view_name}.png"
                self._download_history_image(images[0], output_path)

                report["views"][view_name] = {
                    "path": str(output_path),
                    "prompt_id": prompt_id,
                    "seed": seed + index
                }

                print(f"[ImageAgent] Vista salva: {output_path}")

            report["status"] = "PASS"

        finally:
            try:
                comfy_ref_path.unlink(missing_ok=True)
            except Exception:
                pass

        report_path = folder / "multiview_report.json"
        report_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

        return {
            "front": front_path,
            "back": folder / "back.png",
            "left": folder / "left.png",
            "right": folder / "right.png",
            "report": report_path
        }

if __name__ == "__main__":
    agent = ImageAgent()
    print(agent.diagnose())
