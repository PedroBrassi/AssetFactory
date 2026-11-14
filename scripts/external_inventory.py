"""Read-only external-runtime reference; no imports of torch or model loading."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from services.settings import get_settings


def inventory(settings=None):
    settings = settings or get_settings()
    report = {"scope": "Referência das instalações externas; não é um instalador ou backup de pesos.", "tools": {}}
    code = "import sys,json; from importlib.metadata import distributions; print(json.dumps({'python':sys.version.split()[0], 'packages':dict(sorted((d.metadata['Name'],d.version) for d in distributions() if d.metadata['Name']))}))"
    for name, python, files in (
        ("comfyui", settings.comfy_python, {"main.py": settings.comfy_app / "main.py", "requirements.txt": settings.comfy_app / "requirements.txt"}),
        ("hunyuan", settings.hunyuan_python, {"gradio_app.py": settings.hunyuan_app,
             "requirements.txt": settings.hunyuan_app.parent / "requirements.txt",
             "custom_rasterizer/__init__.py": settings.hunyuan_rasterizer / "custom_rasterizer/__init__.py"}),
    ):
        item = {"source_sha256": {label: hashlib.sha256(path.read_bytes()).hexdigest() for label, path in files.items() if path.is_file()}}
        try:
            result = subprocess.run([str(python), "-s", "-B", "-c", code], capture_output=True,
                                    text=True, encoding="utf-8", errors="replace", timeout=30, check=True,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            item.update(json.loads(result.stdout))
        except (OSError, ValueError, subprocess.SubprocessError):
            item["status"] = "Ambiente não inspecionado"
        report["tools"][name] = item
    return report


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2, ensure_ascii=False))
