import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

HUNYUAN = (
    ROOT / "tools" / "Hunyuan3D" /
    "Hunyuan3D2_WinPortable"
)

PYTHON = HUNYUAN / "python_standalone" / "python.exe"
APP = HUNYUAN / "Hunyuan3D-2" / "gradio_app.py"

RASTERIZER = (
    HUNYUAN / "Hunyuan3D-2" /
    "hy3dgen" / "texgen" / "custom_rasterizer"
)


def main():
    for path in (PYTHON, APP, RASTERIZER):
        if not path.exists():
            raise FileNotFoundError(
                f"Arquivo ou pasta nao encontrado: {path}"
            )

    env = os.environ.copy()

    env["HF_HUB_CACHE"] = str(HUNYUAN / "HuggingFaceHub")
    env["HY3DGEN_MODELS"] = str(HUNYUAN / "HuggingFaceHub")
    env["PYTHONPYCACHEPREFIX"] = str(HUNYUAN / "pycache")

    env["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

    paths = [
        str(RASTERIZER.parent),
        str(RASTERIZER)
    ]

    if env.get("PYTHONPATH"):
        paths.append(env["PYTHONPATH"])

    env["PYTHONPATH"] = os.pathsep.join(paths)

    print("=" * 50)
    print("ASSET FACTORY - HUNYUAN3D")
    print("=" * 50)
    print("Modo: VRAM reduzida (profile 5)")
    print("Rasterizer:", RASTERIZER)
    print("Iniciando Hunyuan3D...", flush=True)

    subprocess.run(
        [
            str(PYTHON),
            "-s",
            str(APP),
            "--profile",
            "5"
        ],
        cwd=str(APP.parent),
        env=env,
        check=True
    )


if __name__ == "__main__":
    main()
