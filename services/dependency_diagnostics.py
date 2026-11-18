from services.settings import load_settings, ConfigurationError, Settings, DEFAULTS, find_blender
from copy import deepcopy
"""Read-only dependency checks. No model imports, downloads or subprocesses."""
from dataclasses import dataclass
from importlib import metadata, util
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
SDXL_CHECKPOINT = DEFAULTS["models"]["sdxl_checkpoint"]
MODEL_FOLDERS = {
    "ckpt_name": ("checkpoints",),
    "unet_name": ("diffusion_models", "unet"),
    "clip_name": ("text_encoders", "clip"),
    "vae_name": ("vae",),
}


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: str
    detail: str


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def fetch_json(url):
    # Finite socket timeout and response size; GET requests only.
    with urlopen(url, timeout=1.5) as response:
        data = response.read(4 * 1024 * 1024 + 1)
    if len(data) > 4 * 1024 * 1024:
        raise ValueError("Resposta maior que o limite de 4 MiB")
    return json.loads(data)


def validate_workflow(data):
    if not isinstance(data, dict) or not data:
        raise ValueError("Esperado um workflow API não vazio")
    for node_id, node in data.items():
        if not isinstance(node, dict) or not isinstance(node.get("class_type"), str):
            raise ValueError(f"Nó inválido: {node_id}")
        if not isinstance(node.get("inputs"), dict):
            raise ValueError(f"Inputs inválidos: {node_id}")
        for value in node["inputs"].values():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
                if value[0] not in data or type(value[1]) is not int or value[1] < 0:
                    raise ValueError(f"Conexão inválida no nó {node_id}: {value}")
    return data


class DependencyDiagnostics:
    def __init__(self, root=ROOT, fetch=fetch_json, blender_finder=None):
        self.root = Path(root)
        self.fetch = fetch
        self.blender_finder = blender_finder
        try:
            self.settings = load_settings(self.root)
            self.configuration_error = None
        except ConfigurationError as error:
            self.settings = None
            self.configuration_error = str(error)
        self.comfy = self.settings.comfy_app if self.settings else self.root / "tools/ComfyUI/ComfyUI"
        self.hunyuan = self.settings.hunyuan_root if self.settings else self.root / "tools/Hunyuan3D/Hunyuan3D2_WinPortable"
        self.extra_folders = {}
        self.extra_paths_uncertain = False

    def _extra_paths(self):
        self.extra_folders = {}
        self.extra_paths_uncertain = False
        path = self.comfy / "extra_model_paths.yaml"
        if not path.is_file():
            return CheckResult("ComfyUI — caminhos de modelos", "ok", "Usando os diretórios padrão locais.")
        try:
            import yaml
            config = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
            if not isinstance(config, dict):
                raise ValueError("Esperado um mapa de configurações YAML")
            folders = {}
            for group in config.values():
                if group is None:
                    continue
                if not isinstance(group, dict):
                    raise ValueError("Grupo de caminhos inválido")
                base = Path(os.path.expandvars(os.path.expanduser(group.get("base_path", ""))))
                if not base.is_absolute():
                    base = path.parent / base
                for family in {folder for values in MODEL_FOLDERS.values() for folder in values}:
                    value = group.get(family, "")
                    if not isinstance(value, str):
                        raise ValueError(f"Caminhos inválidos para {family}")
                    for line in value.splitlines():
                        if line:
                            folders.setdefault(family, []).append((base / line).resolve())
            self.extra_folders = folders
            count = sum(map(len, folders.values()))
            return CheckResult("ComfyUI — caminhos de modelos", "ok", f"{count} caminho(s) adicional(is) lido(s) de {path}")
        except Exception as error:
            self.extra_paths_uncertain = True
            return CheckResult("ComfyUI — caminhos de modelos", "warning",
                               f"Não foi possível ler {path}: {error}. Para leitura local do YAML é necessário PyYAML; o catálogo da API tem prioridade.")

    def _files(self, name, paths):
        missing = [str(p) for p in paths if not p.is_file() or p.stat().st_size == 0]
        return CheckResult(name, "error" if missing else "ok",
                           "Ausente ou vazio: " + "; ".join(missing) if missing
                           else "Arquivos presentes: " + "; ".join(map(str, paths)))

    def _packages(self):
        for distribution, module in (
            ("PySide6", "PySide6"), ("PySide6 WebEngine", "PySide6.QtWebEngineWidgets"),
            ("Pillow", "PIL"), ("rembg", "rembg"),
            ("onnxruntime", "onnxruntime"), ("gradio_client", "gradio_client"),
            ("requests", "requests"),
        ):
            try:
                if util.find_spec(module) is None:
                    raise ImportError("Módulo não localizado no Python atual")
                package = "PySide6" if distribution.startswith("PySide6") else distribution
                version = metadata.version(package)
                yield CheckResult(distribution, "ok", f"{version} — {sys.executable}")
            except (ImportError, ValueError, metadata.PackageNotFoundError) as error:
                yield CheckResult(distribution, "error", str(error))

    def _model(self, name, key, filename, loader, nodes, optional=False):
        # Use ComfyUI's own options when available (supports extra_model_paths).
        info = (nodes or {}).get(loader, {}).get("input", {})
        spec = info.get("required", {}).get(key) or info.get("optional", {}).get(key)
        if isinstance(spec, (list, tuple)) and spec and isinstance(spec[0], list):
            if filename in spec[0]:
                return CheckResult(name, "ok", f"Disponível no ComfyUI: {filename}")
            return CheckResult(name, "warning" if optional else "error",
                               f"Loader {loader} não oferece {filename}. Confira os modelos do servidor.")
        # Never read weight contents. Reject empty files and broken symlinks.
        relative = Path(filename)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"Nome de modelo inválido: {filename}")
        folders = [self.comfy / "models" / folder for folder in MODEL_FOLDERS[key]]
        for family in MODEL_FOLDERS[key]:
            folders.extend(self.extra_folders.get(family, []))
        for folder in folders:
            for candidate in folder.rglob(filename):
                if candidate.is_file() and candidate.stat().st_size > 0:
                    return CheckResult(name, "ok", f"Arquivo local presente (integridade não verificada): {candidate}")
        return CheckResult(name, "warning" if optional or self.extra_paths_uncertain else "error",
                           f"Não localizado: {filename}. Procurado em: " + "; ".join(map(str, folders))
                           + ". Outros caminhos só podem ser confirmados com a API ativa."
                           + (" Ramo opcional de upsampler." if optional else ""))

    def checks(self, cancelled=lambda: False):
        """Stream results; cancellation is checked between bounded operations."""
        try:
            self.settings = load_settings(self.root)
            self.configuration_error = None
        except ConfigurationError as error:
            self.settings = Settings(self.root, deepcopy(DEFAULTS), self.root / "config/application.json")
            self.configuration_error = str(error)
        settings = self.settings
        self.comfy, self.hunyuan = settings.comfy_app, settings.hunyuan_root
        yield CheckResult("Python atual", "ok" if sys.version_info >= (3, 10) else "error",
                          f"{sys.version.split()[0]} — {sys.executable}; necessário Python 3.10+")
        yield self._files("Python da aplicação", [settings.app_python if settings else self.root / ".venv/Scripts/python.exe"])
        for result in self._packages():
            if cancelled():
                return
            yield result
        installations = (
            ("ComfyUI — instalação", [self.comfy / "main.py", (settings.comfy_python if settings else self.comfy.parent / ".venv/Scripts/python.exe")]),
            ("Hunyuan3D-2mv — instalação", [(settings.hunyuan_python if settings else self.hunyuan / "python_standalone/python.exe"),
                (settings.hunyuan_app if settings else self.hunyuan / "Hunyuan3D-2/gradio_app.py"),
                (settings.hunyuan_rasterizer / "custom_rasterizer/__init__.py" if settings else self.hunyuan / "Hunyuan3D-2/hy3dgen/texgen/custom_rasterizer/custom_rasterizer/__init__.py")]),
        )
        for name, paths in installations:
            if cancelled():
                return
            yield self._files(name, paths)
        if cancelled():
            return
        try:
            blender = self.blender_finder() if self.blender_finder is not None else find_blender(settings)
            yield self._files("Blender", [Path(blender)])
        except Exception as error:
            yield CheckResult("Blender", "error", str(error))

        cache = (settings.hunyuan_cache if settings else self.hunyuan / "HuggingFaceHub") / "models--tencent--Hunyuan3D-2mv/snapshots"
        weights = [p for pattern in ("*/hunyuan3d-dit-v2-mv/*.safetensors", "*/hunyuan3d-dit-v2-mv/*.ckpt")
                   for p in cache.glob(pattern) if p.is_file() and p.stat().st_size > 0]
        local = settings.hunyuan_cache / "tencent/Hunyuan3D-2mv/hunyuan3d-dit-v2-mv"
        weights.extend(p for p in local.glob("*.safetensors") if p.is_file() and p.stat().st_size > 0)
        yield CheckResult("Hunyuan3D-2mv — pesos locais", "ok" if weights else "warning",
                          "Checkpoint presente; integridade e texturização não verificadas." if weights
                          else f"Checkpoint multiview não localizado em {cache}. Nenhum download realizado.")
        nodes = None
        try:
            if self.configuration_error:
                raise ConfigurationError(self.configuration_error)
            url = settings.comfy_url
            yield CheckResult("Configuração ComfyUI", "ok", url)
        except Exception as error:
            url = None
            yield CheckResult("Configuração ComfyUI", "error", str(error))
        endpoints = [("ComfyUI — API", url + "/system_stats" if url else None),
                     ("ComfyUI — nós", url + "/object_info" if url else None),
                     ("Hunyuan3D-2mv — API", (settings.hunyuan_url + "/gradio_api/info" if settings else None))]
        for name, endpoint in endpoints:
            if cancelled():
                return
            if endpoint is None:
                yield CheckResult(name, "warning", "Verificação pendente: configuração inválida.")
                continue
            try:
                data = self.fetch(endpoint)
            except Exception as error:
                yield CheckResult(name, "warning", f"Serviço indisponível ou resposta ilegível: {error}. Nenhum servidor iniciado.")
                continue
            try:
                if not isinstance(data, dict) or not data:
                    raise ValueError("Resposta de API inválida")
                if name == "ComfyUI — API" and not isinstance(data.get("devices"), list):
                    raise ValueError("Resposta sem lista devices do ComfyUI")
                if name == "ComfyUI — nós":
                    if any(not isinstance(value, dict) for value in data.values()):
                        raise ValueError("Catálogo de nós inválido")
                    nodes = data
                if name == "Hunyuan3D-2mv — API":
                    api = data.get("named_endpoints", {}).get("/generation_all", {})
                    params = {p.get("parameter_name") for p in api.get("parameters", [])}
                    required = {"image", "mv_image_front", "mv_image_back", "mv_image_left", "mv_image_right",
                                "caption", "steps", "guidance_scale", "seed", "octree_resolution",
                                "check_box_rembg", "num_chunks", "randomize_seed"}
                    if not required.issubset(params) or len(api.get("returns", [])) != 5:
                        raise ValueError("/generation_all incompatível com o MeshAgent (parâmetros ou cinco retornos ausentes)")
                yield CheckResult(name, "ok", f"Resposta compatível: {endpoint}")
            except Exception as error:
                yield CheckResult(name, "error", str(error))

        if cancelled():
            return
        yield self._extra_paths()
        if cancelled():
            return
        yield self._model("Modelo SDXL da prévia", "ckpt_name", settings.models["sdxl_checkpoint"] if settings else SDXL_CHECKPOINT, "CheckpointLoaderSimple", nodes)
        for filename in ("preview_api.json", "turnaround_edit_api.json"):
            if cancelled():
                return
            label = "Workflow " + filename
            try:
                kind = "preview" if filename == "preview_api.json" else "turnaround"
                workflow = validate_workflow(read_json(settings.workflow_path(kind) if settings else self.root / "workflows" / filename))
                if filename == "turnaround_edit_api.json":
                    expected = {"28": "PrimitiveStringMultiline", "133": "LoadImage", "9": "SaveImage", "128:107": "KSampler"}
                    if any(workflow.get(key, {}).get("class_type") != value for key, value in expected.items()):
                        raise ValueError("IDs/tipos de nós incompatíveis com FluxTurnaroundService")
                if settings:
                    workflow = settings.workflow_models(workflow, kind)
                yield CheckResult(label, "ok", f"JSON API e conexões válidos; {len(workflow)} nós."
                                  + (" Arquivo auxiliar; a prévia atual constrói o workflow no código." if filename == "preview_api.json" else ""))
                missing = sorted({n["class_type"] for n in workflow.values()} - set(nodes or {}))
                yield CheckResult(label + " — nós", "warning" if nodes is None else "error" if missing else "ok",
                                  "Compatibilidade pendente: ComfyUI indisponível." if nodes is None
                                  else "Nós ausentes: " + ", ".join(missing) if missing else "Todos os tipos de nós disponíveis.")
                for node in workflow.values():
                    for key in MODEL_FOLDERS:
                        value = node["inputs"].get(key)
                        if isinstance(value, str):
                            if cancelled():
                                return
                            yield self._model(label + " — " + value, key, value, node["class_type"], nodes,
                                              optional="prompt_upsampler" in value and workflow.get("127:116", {}).get("inputs", {}).get("switch") is False)
            except Exception as error:
                yield CheckResult(label, "error", str(error))

    def run(self, emit, cancelled=lambda: False):
        try:
            for result in self.checks(cancelled):
                if cancelled():
                    break
                emit(result)
        except Exception as error:
            emit(CheckResult("Diagnóstico", "error", f"Falha na verificação: {error}"))
