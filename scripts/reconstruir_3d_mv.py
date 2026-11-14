from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.settings import get_settings

import json
import shutil
from pathlib import Path

from gradio_client import Client, handle_file


def copy_result_file(result_item, destination: Path) -> Path:
    """
    O gradio_client pode retornar string, dict ou objeto semelhante.
    Esta funcao tenta extrair o caminho local e copiar para o destino.
    """
    source_path = None

    if isinstance(result_item, str):
        source_path = Path(result_item)

    elif isinstance(result_item, dict):
        for key in ("path", "name"):
            value = result_item.get(key)
            if value:
                source_path = Path(value)
                break

    else:
        value = getattr(result_item, "name", None)
        if value:
            source_path = Path(value)

    if source_path is None or not source_path.exists():
        raise FileNotFoundError(
            f"Nao foi possivel localizar o arquivo retornado pelo Gradio: {result_item}"
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_path, destination)
    return destination


def main():
    root = Path(__file__).resolve().parent.parent
    export_root = root / "export"
    object_name = "heroi_base"

    normalizada_dir = export_root / object_name / "normalizada"
    out_3d_dir = export_root / object_name / "3d"
    out_3d_dir.mkdir(parents=True, exist_ok=True)

    front = normalizada_dir / f"{object_name}_front_normalizada.png"
    back = normalizada_dir / f"{object_name}_back_normalizada.png"
    left = normalizada_dir / f"{object_name}_left_normalizada.png"
    right = normalizada_dir / f"{object_name}_right_normalizada.png"

    for path in (front, back, left, right):
        if not path.is_file():
            raise FileNotFoundError(f"Arquivo nao encontrado: {path}")

    print("=== CONECTANDO AO HUNYUAN3D-2MV ===")
    client = Client(get_settings().hunyuan_url)

    print("[OK] Servidor conectado.")
    print("=== INICIANDO RECONSTRUCAO 3D ===")

    result = client.predict(
        "",                         # Text Prompt
        None,                       # Image
        handle_file(str(front)),    # Front
        handle_file(str(back)),     # Back
        handle_file(str(left)),     # Left
        handle_file(str(right)),    # Right
        5,                          # Inference Steps
        5.0,                        # Guidance Scale
        1234,                       # Seed
        256,                        # Octree Resolution
        False,                      # Remove Background
        8000,                       # Number of Chunks
        False,                      # Randomize seed
        api_name="/generation_all"
    )

    # Estrutura esperada:
    # [raw_file, textured_file, html_output, mesh_stats, seed]
    raw_file = result[0]
    textured_file = result[1]
    html_output = result[2]
    mesh_stats = result[3]
    final_seed = result[4]

    final_glb = out_3d_dir / f"{object_name}.glb"
    raw_glb = out_3d_dir / f"{object_name}_raw.glb"
    report_path = out_3d_dir / f"{object_name}_3d_report.json"

    saved_raw = copy_result_file(raw_file, raw_glb)
    saved_textured = copy_result_file(textured_file, final_glb)

    report = {
        "object_name": object_name,
        "input_views": {
            "front": str(front),
            "back": str(back),
            "left": str(left),
            "right": str(right),
        },
        "outputs": {
            "raw": str(saved_raw),
            "textured": str(saved_textured),
            "final_glb": str(saved_textured),
        },
        "html_output": html_output,
        "mesh_stats": mesh_stats,
        "seed": final_seed,
        "status": "PASS",
    }

    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print()
    print("=== RECONSTRUCAO CONCLUIDA ===")
    print("RAW:", saved_raw)
    print("FINAL:", saved_textured)
    print("RELATORIO:", report_path)


if __name__ == "__main__":
    main()
