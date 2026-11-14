import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.settings import get_settings
import hashlib
import shutil
from pathlib import Path
from huggingface_hub import hf_hub_download

ROOT = Path(__file__).resolve().parent.parent
MODELS = get_settings().comfy_app / "models"
STAGING = MODELS / "_downloads_ipadapter"

files = [
    {
        "source": "sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors",
        "destination": MODELS / "ipadapter" / "ip-adapter-plus_sdxl_vit-h.safetensors",
        "sha256": "3f5062b8400c94b7159665b21ba5c62acdcd7682262743d7f2aefedef00e6581"
    },
    {
        "source": "models/image_encoder/model.safetensors",
        "destination": MODELS / "clip_vision" / "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors",
        "sha256": "6ca9667da1ca9e0b0f75e46bb030f7e011f44f86cbfb8d5a36590fcd7507b030"
    }
]

def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

for entry in files:
    destination = entry["destination"]
    destination.parent.mkdir(parents=True, exist_ok=True)

    print("\nModelo:", destination.name, flush=True)

    if destination.exists() and sha256(destination) == entry["sha256"]:
        print("[OK] Ja instalado e validado.")
        continue

    downloaded = Path(hf_hub_download(
        repo_id="h94/IP-Adapter",
        filename=entry["source"],
        local_dir=str(STAGING)
    ))

    if sha256(downloaded) != entry["sha256"]:
        raise RuntimeError("SHA256 incorreto: " + downloaded.name)

    shutil.copy2(downloaded, destination)

    if sha256(destination) != entry["sha256"]:
        destination.unlink(missing_ok=True)
        raise RuntimeError("Copia invalida: " + destination.name)

    print("[OK] Modelo instalado e validado.", flush=True)

print("\nMODELOS INSTALADOS COM SUCESSO")
