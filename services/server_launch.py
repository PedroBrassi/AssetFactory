"""Build external server commands from the same settings used by clients."""
import os
import subprocess
from services.settings import get_settings


def build_launch(service, settings=None):
    settings = settings or get_settings()
    env = os.environ.copy()
    if service == "comfyui":
        config = settings.data["comfyui"]
        python, app = settings.comfy_python, settings.comfy_app / "main.py"
        required = (python, app)
        command = [str(python), str(app), "--listen", config["host"], "--port", str(config["port"]), "--disable-auto-launch"]
        if config["low_vram"]:
            command.append("--lowvram")
    elif service in ("hunyuan", "hunyuan_mv"):
        config = settings.data["hunyuan"]
        python, app = settings.hunyuan_python, settings.hunyuan_app
        required = (python, app, settings.hunyuan_rasterizer)
        command = [str(python), "-s", str(app), "--profile", str(config["profile"])]
        if service == "hunyuan_mv":
            command.append("--mv")
        command.extend(["--host", config["host"], "--port", str(config["port"])])
        env.update(HF_HUB_CACHE=str(settings.hunyuan_cache), HY3DGEN_MODELS=str(settings.hunyuan_cache),
                   PYTHONPYCACHEPREFIX=str(settings.hunyuan_root / "pycache"), HF_HUB_DISABLE_SYMLINKS_WARNING="1")
        paths = [str(settings.hunyuan_rasterizer.parent), str(settings.hunyuan_rasterizer)]
        if env.get("PYTHONPATH"):
            paths.append(env["PYTHONPATH"])
        env["PYTHONPATH"] = os.pathsep.join(paths)
    else:
        raise ValueError("Servidor desconhecido")
    for path in required:
        if not path.exists():
            raise FileNotFoundError(f"Arquivo ou pasta não encontrado: {path}")
    return command, app.parent, env


def launch(service):
    command, directory, env = build_launch(service)
    print(f"[AssetFactory] Iniciando {service}: {directory}", flush=True)
    subprocess.run(command, cwd=str(directory), env=env, check=True)
