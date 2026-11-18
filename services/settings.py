"""Validated application settings shared by UI, clients, diagnostics and launchers."""
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = {
    "preparation": {"auto_after_import": True, "canvas_width": 1536, "canvas_height": 1536,
                    "height_ratio": 0.86, "baseline_ratio": 0.92, "width_ratio": 0.88,
                    "accessory_ratio": 0.82, "preserve_uniform_details": True, "apply_enhancement": False},
    "application": {"python": None},
    "comfyui": {"root": "tools/ComfyUI", "app_dir": None, "python": None,
                "host": "127.0.0.1", "port": 8188, "low_vram": True},
    "hunyuan": {"root": "tools/Hunyuan3D/Hunyuan3D2_WinPortable", "app": None,
                "python": None, "cache": None, "rasterizer": None,
                "host": "127.0.0.1", "port": 8080, "profile": 5},
    "blender": {"executable": None, "installation_dir": "C:/Program Files/Blender Foundation"},
    "mia": {"distribution": "Ubuntu-24.04", "environment": "assetfactory-mia",
            "host": "127.0.0.1", "port": 7860, "timeout_seconds": 1200,
            "python": None, "app_dir": None, "hf_home": None},
    "image": {"width": 768, "height": 1024, "steps": 25, "cfg": 6.0,
              "sampler": "dpmpp_2m", "scheduler": "karras", "seed": -1, "batch_size": 1,
              "negative_prompt": "low quality, blurry, deformed, bad anatomy, extra limbs, cropped, watermark, text, signature, duplicate body parts"},
    "flux": {"steps": 16, "cfg": 1.0},
    "models": {"sdxl_checkpoint": "juggernautXL_v8Rundiffusion.safetensors",
               "ipadapter": "ip-adapter-plus_sdxl_vit-h.safetensors",
               "clip_vision": "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors",
               "flux_unet": "flux3-image-klein-int8-convrot.safetensors",
               "flux_text_encoder": "qwen3vl_4b_int8_convrot.safetensors",
               "flux_vae": "flux2-vae.safetensors",
               "flux_upsampler": "qwen3.5_9b_flux3_prompt_upsampler_int8_convrot.safetensors",
               "upscaler": "RealESRGAN_x4plus.pth"},
    "workflows": {"preview": "workflows/preview_api.json", "turnaround": "workflows/turnaround_edit_api.json"},
    "gpu": {"nvidia_smi": None, "poll_interval_ms": 5000, "warning_percent": 90, "minimum_free_mib": 1024},
}
ENV_KEYS = {
    "ASSETFACTORY_MIA_PYTHON": ("mia", "python"),
    "ASSETFACTORY_MIA_APP": ("mia", "app_dir"),
    "ASSETFACTORY_MIA_HF_HOME": ("mia", "hf_home"),
    "ASSETFACTORY_APP_PYTHON": ("application", "python"),
    "ASSETFACTORY_COMFY_ROOT": ("comfyui", "root"),
    "ASSETFACTORY_COMFY_APP": ("comfyui", "app_dir"),
    "ASSETFACTORY_COMFY_PYTHON": ("comfyui", "python"),
    "ASSETFACTORY_COMFY_HOST": ("comfyui", "host"),
    "ASSETFACTORY_COMFY_PORT": ("comfyui", "port"),
    "ASSETFACTORY_HUNYUAN_ROOT": ("hunyuan", "root"),
    "ASSETFACTORY_HUNYUAN_PYTHON": ("hunyuan", "python"),
    "ASSETFACTORY_HUNYUAN_HOST": ("hunyuan", "host"),
    "ASSETFACTORY_HUNYUAN_PORT": ("hunyuan", "port"),
    "ASSETFACTORY_BLENDER": ("blender", "executable"),
    "ASSETFACTORY_SDXL_CHECKPOINT": ("models", "sdxl_checkpoint"),
    "ASSETFACTORY_NVIDIA_SMI": ("gpu", "nvidia_smi"),
}


class ConfigurationError(ValueError):
    pass


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise ConfigurationError(f"Não foi possível ler a configuração {path}: {error}") from error


def _merge(target, source):
    if not isinstance(source, dict):
        raise ConfigurationError("A configuração deve ser um objeto JSON")
    for section, values in source.items():
        if section not in target or not isinstance(values, dict):
            raise ConfigurationError(f"Seção inválida na configuração: {section}")
        for key, value in values.items():
            if key not in target[section]:
                raise ConfigurationError(f"Opção desconhecida: {section}.{key}")
            target[section][key] = value


def _dotenv(path):
    values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, separator, value = line.partition("=")
            key = key.strip()
            if separator and (key in ENV_KEYS or key == "ASSETFACTORY_CONFIG"):
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                values[key] = value
    return values


def _validate(data):
    for section, values in data.items():
        for key, value in values.items():
            expected = DEFAULTS[section][key]
            if expected is None:
                valid = value is None or isinstance(value, str) and bool(value.strip())
            elif type(expected) is bool:
                valid = type(value) is bool
            elif type(expected) in (int, float):
                valid = type(value) in (int, float) and (type(expected) is float or type(value) is int)
            else:
                valid = isinstance(value, str) and bool(value.strip())
            if section == "image" and key == "negative_prompt":
                valid = isinstance(value, str)
            if not valid:
                raise ConfigurationError(f"Valor inválido para {section}.{key}")
    prep = data["preparation"]
    for key in ("canvas_width", "canvas_height"):
        if not 64 <= prep[key] <= 8192:
            raise ConfigurationError(f"preparation.{key} deve estar entre 64 e 8192")
    if not 0 < prep["height_ratio"] < prep["baseline_ratio"] < 1:
        raise ConfigurationError("Altura e linha dos pés de preparação inválidas")
    if not 0 < prep["width_ratio"] < 1 or not 0 < prep["accessory_ratio"] < 1:
        raise ConfigurationError("Margens de preparação inválidas")
    for key in ("distribution", "environment"):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", data["mia"][key]):
            raise ConfigurationError(f"Valor inválido para mia.{key}")
    if not 30 <= data["mia"]["timeout_seconds"] <= 7200:
        raise ConfigurationError("mia.timeout_seconds deve estar entre 30 e 7200")
    for name in ("comfyui", "hunyuan", "mia"):
        if not re.fullmatch(r"[a-zA-Z0-9_.:\-]+", data[name]["host"]):
            raise ConfigurationError(f"Host inválido: {name}.host")
        if not 1 <= data[name]["port"] <= 65535:
            raise ConfigurationError(f"Porta inválida: {name}.port")
    for key in ("width", "height"):
        if not 64 <= data["image"][key] <= 8192 or data["image"][key] % 8:
            raise ConfigurationError(f"image.{key} deve ser múltiplo de 8, entre 64 e 8192")
    for section, key, low, high in (("image", "steps", 1, 200), ("image", "cfg", 0, 100),
            ("image", "batch_size", 1, 64), ("image", "seed", -1, 2**63 - 1),
            ("flux", "steps", 1, 200), ("flux", "cfg", 0, 100),
            ("gpu", "poll_interval_ms", 1000, 60000), ("gpu", "warning_percent", 1, 100),
            ("gpu", "minimum_free_mib", 0, 1048576), ("hunyuan", "profile", 1, 5)):
        if not low <= data[section][key] <= high:
            raise ConfigurationError(f"Valor fora do intervalo para {section}.{key}")


@dataclass(frozen=True)
class Settings:
    root: Path
    data: dict
    source: Path

    def path(self, value):
        path = Path(os.path.expandvars(os.path.expanduser(str(value))))
        return path.resolve() if path.is_absolute() else (self.root / path).resolve()

    @property
    def app_python(self):
        return self.path(self.data["application"]["python"] or ".venv/Scripts/python.exe")

    @property
    def comfy_root(self):
        return self.path(self.data["comfyui"]["root"])

    @property
    def comfy_app(self):
        return self.path(self.data["comfyui"]["app_dir"]) if self.data["comfyui"]["app_dir"] else self.comfy_root / "ComfyUI"

    @property
    def comfy_python(self):
        return self.path(self.data["comfyui"]["python"]) if self.data["comfyui"]["python"] else self.comfy_root / ".venv/Scripts/python.exe"

    @property
    def hunyuan_root(self):
        return self.path(self.data["hunyuan"]["root"])

    @property
    def hunyuan_app(self):
        return self.path(self.data["hunyuan"]["app"]) if self.data["hunyuan"]["app"] else self.hunyuan_root / "Hunyuan3D-2/gradio_app.py"

    @property
    def hunyuan_python(self):
        return self.path(self.data["hunyuan"]["python"]) if self.data["hunyuan"]["python"] else self.hunyuan_root / "python_standalone/python.exe"

    @property
    def hunyuan_cache(self):
        return self.path(self.data["hunyuan"]["cache"]) if self.data["hunyuan"]["cache"] else self.hunyuan_root / "HuggingFaceHub"

    @property
    def hunyuan_rasterizer(self):
        return self.path(self.data["hunyuan"]["rasterizer"]) if self.data["hunyuan"]["rasterizer"] else self.hunyuan_app.parent / "hy3dgen/texgen/custom_rasterizer"

    def service_url(self, section):
        host, port = self.data[section]["host"], self.data[section]["port"]
        host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
        return f"http://{'[' + host + ']' if ':' in host else host}:{port}"

    @property
    def comfy_url(self):
        return self.service_url("comfyui")

    @property
    def hunyuan_url(self):
        return self.service_url("hunyuan")

    @property
    def image(self):
        return self.data["image"]

    @property
    def models(self):
        return self.data["models"]

    def workflow_path(self, kind):
        return self.path(self.data["workflows"][kind])

    def workflow_models(self, data, kind):
        result = deepcopy(data)
        if kind == "turnaround":
            bindings = (("128:101", "unet_name", "flux_unet"), ("128:102", "clip_name", "flux_text_encoder"),
                        ("128:103", "vae_name", "flux_vae"), ("127:112", "clip_name", "flux_upsampler"))
            for node, field, setting in bindings:
                if node not in result or field not in result[node].get("inputs", {}):
                    raise ConfigurationError(f"Workflow FLUX incompatível: nó {node}, entrada {field}")
                result[node]["inputs"][field] = self.models[setting]
        else:
            for node in result.values():
                if node.get("class_type") == "CheckpointLoaderSimple":
                    node["inputs"]["ckpt_name"] = self.models["sdxl_checkpoint"]
        return result


def load_settings(root=ROOT, environ=None):
    root = Path(root).resolve()
    env = _dotenv(root / ".env")
    env.update(os.environ if environ is None else environ)
    data = deepcopy(DEFAULTS)
    source = Path(env.get("ASSETFACTORY_CONFIG") or "config/application.json")
    if not source.is_absolute():
        source = root / source
    if source.is_file():
        _merge(data, _read_json(source))
    elif env.get("ASSETFACTORY_CONFIG"):
        raise ConfigurationError(f"Arquivo de configuração não encontrado: {source}")
    else:
        legacy = root / "config/image_generation.json"
        if legacy.is_file():
            old = _read_json(legacy)
            if not isinstance(old, dict):
                raise ConfigurationError("A configuração legada deve ser um objeto JSON")
            parsed = urlsplit(old.get("server_url", "http://127.0.0.1:8188"))
            if parsed.scheme != "http" or not parsed.hostname or parsed.path not in ("", "/"):
                raise ConfigurationError("server_url legado inválido; configure comfyui.host e comfyui.port")
            try:
                data["comfyui"].update(host=parsed.hostname, port=parsed.port or 80)
            except ValueError as error:
                raise ConfigurationError("Porta inválida no server_url legado") from error
            if "default_negative_prompt" in old:
                data["image"]["negative_prompt"] = old["default_negative_prompt"]
            source = legacy
    for name, (section, key) in ENV_KEYS.items():
        if name in env and env[name] != "":
            value = env[name]
            try:
                data[section][key] = int(value) if type(DEFAULTS[section][key]) is int else value
            except ValueError as error:
                raise ConfigurationError(f"{name} deve ser um número inteiro") from error
    _validate(data)
    return Settings(root, data, source)


@lru_cache(maxsize=1)
def get_settings():
    return load_settings()


def find_blender(settings=None):
    settings = settings or get_settings()
    configured = settings.data["blender"]["executable"]
    if configured:
        candidate = settings.path(configured)
        if not candidate.is_file():
            raise FileNotFoundError(f"Blender configurado não encontrado: {candidate}")
        return candidate
    portable = settings.root / "tools/Blender/blender-5.3.0-windows-x64/blender.exe"
    if portable.is_file():
        return portable.resolve()
    directory = settings.path(settings.data["blender"]["installation_dir"])
    def version(path):
        numbers = re.findall(r"\d+", path.parent.name)
        return tuple(map(int, numbers))
    for candidate in sorted(directory.glob("Blender */blender.exe"), key=version, reverse=True):
        if candidate.is_file():
            return candidate.resolve()
    executable = shutil.which("blender")
    if executable:
        return Path(executable).resolve()
    raise FileNotFoundError("Blender não encontrado. Configure blender.executable ou o PATH.")


if __name__ == "__main__":
    try:
        settings = load_settings()
        print(f"Configuração válida: {settings.source}")
    except ConfigurationError as error:
        raise SystemExit(str(error))
