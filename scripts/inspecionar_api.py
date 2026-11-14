import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"


def load_json(name):
    path = LOGS / name

    if not path.exists():
        print("Arquivo nao encontrado:", path)
        return None

    data = json.loads(path.read_text(encoding="utf-8-sig"))

    # Tratar JSON serializado como string
    for _ in range(3):
        if not isinstance(data, str):
            break

        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            break

    return data


print("\n=== OPENAPI ===")

api = load_json("hunyuan_openapi.json")

if isinstance(api, dict):
    print("Titulo:", api.get("info", {}).get("title"))

    paths = api.get("paths", {})

    print("Quantidade de endpoints:", len(paths))

    for endpoint, methods in paths.items():
        print(endpoint, list(methods.keys()))
else:
    print("Tipo de resposta:", type(api).__name__)


print("\n=== CONFIGURACAO GRADIO ===")

config = load_json("hunyuan_gradio_config.json")

if isinstance(config, dict):
    print("Versao Gradio:", config.get("version"))

    dependencies = config.get("dependencies", [])

    print("Dependencias:", len(dependencies))

    for index, dep in enumerate(dependencies):
        print(
            f"[{index}]",
            "api_name:", dep.get("api_name"),
            "inputs:", dep.get("inputs"),
            "outputs:", dep.get("outputs")
        )

else:
    print("Tipo de resposta:", type(config).__name__)
    print("Conteudo inicial:", repr(str(config)[:500]))


print("\n=== FINALIZADO ===")
