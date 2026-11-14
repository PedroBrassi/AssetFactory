import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def fetch_json(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))

def main():
    base = "http://127.0.0.1:8188"

    print("=== COMFYUI DIAGNOSTICO ===")

    try:
        stats = fetch_json(base + "/system_stats")
        print("STATUS: PASS")
        print("Dispositivos:", len(stats.get("devices", [])))

        for device in stats.get("devices", []):
            print("Nome:", device.get("name"))
            print("Tipo:", device.get("type"))
            print("VRAM total:", device.get("vram_total"))
            print("VRAM free:", device.get("vram_free"))
            print("-" * 30)

        object_info = fetch_json(base + "/object_info")
        print("Nos disponiveis:", len(object_info.keys()))

    except Exception as error:
        print("STATUS: FAIL")
        print("ERRO:", repr(error))

if __name__ == "__main__":
    main()
