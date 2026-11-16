"""Runs with MIA's WSL Python, never with the application's Python."""
import json
from pathlib import Path
import shutil
import sys
import urllib.request


def config_inputs(url):
    with urllib.request.urlopen(url+"/config", timeout=10) as response:
        config = json.load(response)
    components = {c["id"]: c for c in config["components"]}
    dependency = next(d for d in config["dependencies"] if d.get("api_name") == "pipeline")
    return [components[i] for i in dependency["inputs"] if components[i]["type"] != "state"]


def run(mode, request):
    from gradio_client import Client, handle_file
    request = Path(request)
    data = json.loads(request.read_text(encoding="utf-8"))
    url = data["url"].rstrip("/")
    fields = config_inputs(url)
    required = {"Input 3D Model", "No Fingers", "Input Rest Pose", "Input Rest Parts", "Input is GS",
        "Opacity Threshold", "Restore Global Transform", "Use Normal", "Weight Post-Processing",
        "Bone Name of Weight Visualization", "Reset to Rest", "Animation File",
        "Retarget Animation to Character", "In Place"}
    labels = [c["props"].get("label") for c in fields]
    if len(labels) != len(required) or set(labels) != required:
        raise RuntimeError("A interface do MIA mudou. Confira a compatibilidade antes de gerar.")
    result_path = request.parent/"bridge_result.json"
    if mode == "check":
        result_path.write_text(json.dumps({"ok": True, "message": "MIA local disponível e compatível."}), encoding="utf-8")
        return
    animation = None
    if data["animation"] == "run":
        field = next(c for c in fields if c["props"].get("label") == "Animation File")
        default = field["props"].get("value")
        default = default.get("path") if isinstance(default, dict) else default
        if not default or not Path(default).is_file():
            raise RuntimeError("A corrida de exemplo não está disponível no MIA. Selecione ‘Somente rig’.")
        animation = handle_file(default)
    values = {"Input 3D Model": handle_file(data["input"]), "No Fingers": data["no_fingers"],
        "Input Rest Pose": data["pose"], "Input Rest Parts": [], "Input is GS": False,
        "Opacity Threshold": 0.01, "Restore Global Transform": False, "Use Normal": True,
        "Weight Post-Processing": True, "Bone Name of Weight Visualization": "LeftArm",
        "Reset to Rest": True, "Animation File": animation,
        "Retarget Animation to Character": True, "In Place": True}
    client = Client(url, verbose=False)
    job = client.submit(*(values[label] for label in labels), api_name="/pipeline")
    final = job.result(timeout=data["timeout"])
    # Last generator yield contains gr.skip(), so retain earlier output snapshots too.
    candidates = {}
    def collect(value):
        if isinstance(value, str) and Path(value).is_file():
            candidates[Path(value).name] = Path(value)
        elif isinstance(value, (list, tuple)):
            for item in value: collect(item)
    for value in job.outputs(): collect(value)
    collect(final)
    stem = Path(data["input"]).stem
    for suffix in (".glb", ".fbx"):
        path = candidates.get(stem+suffix)
        if path is None or path.stat().st_size == 0:
            raise RuntimeError("MIA não entregou o resultado "+suffix+". Confira o terminal do servidor.")
        shutil.copy2(path, request.parent/("model"+suffix))
    result_path.write_text(json.dumps({"ok": True}), encoding="utf-8")


if __name__ == "__main__":
    try:
        run(*sys.argv[1:])
    except Exception as error:
        print("Falha no MIA: "+str(error), file=sys.stderr)
        sys.exit(1)
