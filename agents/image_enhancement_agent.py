from services.settings import get_settings

import json
import mimetypes
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request

from datetime import datetime
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]

COMFY_URL = get_settings().comfy_url

UPSCALE_MODEL = get_settings().models["upscaler"]


class ImageEnhancementAgent:
    def __init__(
        self,
        comfy_url=COMFY_URL,
        model_name=UPSCALE_MODEL,
        timeout_seconds=300,
    ):
        self.comfy_url = comfy_url.rstrip("/")
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self.client_id = str(uuid.uuid4())

    def _request_json(self, endpoint, payload=None):
        url = f"{self.comfy_url}{endpoint}"

        data = None
        headers = {}

        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"

        request = urllib.request.Request(
            url,
            data=data,
            headers=headers,
        )

        try:
            with urllib.request.urlopen(
                request,
                timeout=30,
            ) as response:
                return json.load(response)

        except urllib.error.HTTPError as error:
            details = error.read().decode(
                "utf-8",
                errors="replace",
            )
            raise RuntimeError(
                f"ComfyUI HTTP {error.code}: {details}"
            ) from error

    def check_connection(self):
        self._request_json("/system_stats")

        node_info = self._request_json(
            "/object_info/UpscaleModelLoader"
        )

        loader = node_info.get(
            "UpscaleModelLoader", {}
        )

        spec = (
            loader.get("input", {})
            .get("required", {})
            .get("model_name", [])
        )

        options = []

        if len(spec) > 1:
            options = spec[1].get("options", [])

        if self.model_name not in options:
            raise RuntimeError(
                "Modelo de upscale indisponível: "
                f"{self.model_name}"
            )

        return True

    def upload_image(self, path):
        path = Path(path).resolve()

        if not path.is_file():
            raise FileNotFoundError(path)

        if path.suffix.lower() not in {
            ".png", ".jpg", ".jpeg", ".webp"
        }:
            raise ValueError(
                f"Formato de imagem não suportado: {path.suffix}"
            )

        # Nome único no diretório de entrada
        # do ComfyUI.
        remote_name = (
            f"assetfactory_{uuid.uuid4().hex}"
            f"{path.suffix.lower()}"
        )

        content_type = (
            mimetypes.guess_type(path.name)[0]
            or "application/octet-stream"
        )

        boundary = f"AFBoundary{uuid.uuid4().hex}"

        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; '
            f'name="image"; filename="{remote_name}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8")

        body += path.read_bytes()
        body += (
            f"\r\n--{boundary}\r\n"
            'Content-Disposition: form-data; '
            'name="overwrite"\r\n\r\n'
            "false\r\n"
            f"--{boundary}--\r\n"
        ).encode("utf-8")

        request = urllib.request.Request(
            f"{self.comfy_url}/upload/image",
            data=body,
            headers={
                "Content-Type": (
                    f"multipart/form-data; boundary={boundary}"
                )
            },
            method="POST",
        )

        with urllib.request.urlopen(
            request,
            timeout=60,
        ) as response:
            result = json.load(response)

        uploaded_name = result.get("name")

        if not uploaded_name:
            raise RuntimeError(
                "ComfyUI não confirmou o upload."
            )

        return uploaded_name

    def build_workflow(self, uploaded_name):
        return {
            "1": {
                "class_type": "LoadImage",
                "inputs": {
                    "image": uploaded_name,
                },
            },
            "2": {
                "class_type": "UpscaleModelLoader",
                "inputs": {
                    "model_name": self.model_name,
                },
            },
            "3": {
                "class_type": "ImageUpscaleWithModel",
                "inputs": {
                    "upscale_model": ["2", 0],
                    "image": ["1", 0],
                },
            },
            "4": {
                "class_type": "SaveImage",
                "inputs": {
                    "filename_prefix": (
                        "AssetFactory/upscale"
                    ),
                    "images": ["3", 0],
                },
            },
        }

    def queue_workflow(self, workflow):
        result = self._request_json(
            "/prompt",
            {
                "prompt": workflow,
                "client_id": self.client_id,
            },
        )

        if "error" in result:
            raise RuntimeError(
                f"Workflow rejeitado: {result['error']}"
            )

        prompt_id = result.get("prompt_id")

        if not prompt_id:
            raise RuntimeError(
                "ComfyUI não retornou prompt_id. "
                f"Resposta: {result}"
            )

        return prompt_id

    def wait_for_result(self, prompt_id):
        deadline = (
            time.monotonic()
            + self.timeout_seconds
        )

        while time.monotonic() < deadline:
            history = self._request_json(
                f"/history/{prompt_id}"
            )

            execution = history.get(prompt_id)

            if execution:
                status = execution.get(
                    "status", {}
                )

                if status.get("status_str") == "error":
                    raise RuntimeError(
                        "ComfyUI apresentou erro na execução: "
                        f"{status.get('messages', [])}"
                    )

                outputs = execution.get(
                    "outputs", {}
                )

                images = outputs.get(
                    "4", {}
                ).get("images", [])

                if images:
                    return images[0]

                if status.get("completed"):
                    raise RuntimeError(
                        "Workflow concluído sem imagem de saída."
                    )

            time.sleep(2)

        raise TimeoutError(
            "Tempo limite de execução do ComfyUI atingido. "
            "Verifique o histórico antes de reenviar."
        )

    def download_image(self, image_info, destination):
        params = urllib.parse.urlencode({
            "filename": image_info["filename"],
            "subfolder": image_info.get(
                "subfolder", ""
            ),
            "type": image_info.get(
                "type", "output"
            ),
        })

        url = f"{self.comfy_url}/view?{params}"

        with urllib.request.urlopen(
            url,
            timeout=60,
        ) as response:
            content = response.read()

        destination = Path(destination).resolve()

        if destination.exists():
            raise FileExistsError(destination)

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        destination.write_bytes(content)

        # Verifica se recebemos uma imagem válida.
        with Image.open(destination) as image:
            image.verify()

        return destination

    def enhance(self, source, destination):
        source = Path(source).resolve()
        destination = Path(destination).resolve()

        if not source.is_file():
            raise FileNotFoundError(source)

        if destination.exists():
            raise FileExistsError(destination)

        print(f"[1/4] Enviando: {source.name}")

        uploaded_name = self.upload_image(
            source
        )

        print("[2/4] Construindo workflow Real-ESRGAN")

        workflow = self.build_workflow(
            uploaded_name
        )

        prompt_id = self.queue_workflow(
            workflow
        )

        print(
            f"[3/4] Processando no ComfyUI: {prompt_id}"
        )

        image_info = self.wait_for_result(
            prompt_id
        )

        print("[4/4] Salvando resultado")

        self.download_image(
            image_info,
            destination,
        )

        with Image.open(source) as original:
            original_size = list(original.size)

        with Image.open(destination) as enhanced:
            enhanced_size = list(enhanced.size)

        return {
            "source": str(source),
            "output": str(destination),
            "model": self.model_name,
            "workflow": "RealESRGAN_x4plus",
            "prompt_id": prompt_id,
            "original_resolution": original_size,
            "enhanced_resolution": enhanced_size,
            "created_at": datetime.now().isoformat(),
            "status": "PENDING_VISUAL_APPROVAL",
        }

    def enhance_batch(
        self,
        asset_name,
        sources,
    ):
        self.check_connection()

        if not sources:
            raise ValueError(
                "Nenhuma imagem fornecida."
            )

        run_name = datetime.now().strftime(
            "upscale_%Y%m%d_%H%M%S_%f"
        )

        output_dir = (
            ROOT
            / "output"
            / asset_name
            / "image_upscaled"
            / run_name
        )

        output_dir.mkdir(
            parents=True,
            exist_ok=False,
        )

        results = {}

        for label, source in sources.items():
            print(
                f"\n=== PROCESSANDO {label.upper()} ==="
            )

            destination = (
                output_dir
                / f"{label}_upscaled.png"
            )

            try:
                results[label] = self.enhance(
                    source,
                    destination,
                )

                print(f"[OK] {label}")

            except Exception as error:
                results[label] = {
                    "source": str(source),
                    "status": "FAILED",
                    "error": str(error),
                }

                print(
                    f"[ERRO] {label}: {error}"
                )

        report = {
            "asset_name": asset_name,
            "model": self.model_name,
            "created_at": datetime.now().isoformat(),
            "status": "PENDING_VISUAL_APPROVAL",
            "results": results,
        }

        report_path = output_dir / "report.json"

        report_path.write_text(
            json.dumps(
                report,
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        return output_dir, report_path
