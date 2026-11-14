import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.settings import get_settings
from pathlib import Path
from huggingface_hub import hf_hub_download
import shutil

root = Path(__file__).resolve().parent.parent

destination = (
    get_settings().comfy_app / "models" / "controlnet" /
    "control-lora-openposeXL2-rank256.safetensors"
)

destination.parent.mkdir(parents=True, exist_ok=True)

source = hf_hub_download(
    repo_id="thibaud/controlnet-openpose-sdxl-1.0",
    filename="control-lora-openposeXL2-rank256.safetensors"
)

shutil.copy2(source, destination)

print("[OK] Modelo instalado:", destination)
print("[OK] Tamanho:", round(destination.stat().st_size / 1048576), "MB")
