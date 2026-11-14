import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

config_path = ROOT / "logs" / "hunyuan_gradio_config.json"

config = json.loads(config_path.read_text(encoding="utf-8-sig"))

while isinstance(config, str):
    config = json.loads(config)

components = {
    c["id"]: c
    for c in config.get("components", [])
}

for dep in config.get("dependencies", []):
    if dep.get("api_name") not in (
        "generation_all",
        "shape_generation",
        "on_export_click"
    ):
        continue

    print("\n" + "=" * 55)
    print("FUNCAO:", dep.get("api_name"))
    print("=" * 55)

    print("\nENTRADAS:")

    for index, component_id in enumerate(dep.get("inputs", [])):
        component = components.get(component_id, {})
        props = component.get("props", {})

        print(
            f"[{index}] ID={component_id}",
            f"tipo={component.get('type')}",
            f"nome={props.get('label')}",
            f"valor={repr(props.get('value'))}"
        )

    print("\nSAIDAS:")

    for index, component_id in enumerate(dep.get("outputs", [])):
        component = components.get(component_id, {})
        props = component.get("props", {})

        print(
            f"[{index}] ID={component_id}",
            f"tipo={component.get('type')}",
            f"nome={props.get('label')}"
        )

print("\nINSPECAO CONCLUIDA")
