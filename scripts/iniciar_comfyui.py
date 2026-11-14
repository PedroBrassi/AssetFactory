import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMFY_HOME = ROOT / "tools" / "ComfyUI"
COMFY_APP = COMFY_HOME / "ComfyUI"
COMFY_PYTHON = COMFY_HOME / ".venv" / "Scripts" / "python.exe"

def main():
    if not COMFY_APP.exists():
        raise FileNotFoundError(f"ComfyUI nao encontrado: {COMFY_APP}")

    if not COMFY_PYTHON.exists():
        raise FileNotFoundError(f"Python do ComfyUI nao encontrado: {COMFY_PYTHON}")

    env = os.environ.copy()

    print("=" * 50)
    print("ASSET FACTORY - COMFYUI")
    print("=" * 50)
    print("Modo: API local")
    print("Pasta:", COMFY_APP)
    print("Python:", COMFY_PYTHON)
    print("Porta: 8188")
    print("\nIniciando ComfyUI...\n", flush=True)

    subprocess.run(
        [
            str(COMFY_PYTHON),
            "main.py",
            "--listen", "127.0.0.1",
            "--port", "8188",
            "--disable-auto-launch",
            "--lowvram"
        ],
        cwd=str(COMFY_APP),
        env=env,
        check=True
    )

if __name__ == "__main__":
    main()
