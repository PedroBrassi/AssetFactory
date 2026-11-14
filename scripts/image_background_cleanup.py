
import argparse
import json
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw
from rembg import new_session, remove


ROOT = Path(__file__).resolve().parents[1]
ALPHA_THRESHOLD = 16


def alpha_metrics(image):
    alpha = image.getchannel("A")

    mask = alpha.point(
        lambda value: 255
        if value >= ALPHA_THRESHOLD
        else 0
    )

    bbox = mask.getbbox()

    if bbox is None:
        return {
            "valid": False,
            "bbox": None,
            "width_occupancy": 0,
            "height_occupancy": 0,
        }

    left, top, right, bottom = bbox
    width, height = image.size

    return {
        "valid": True,
        "bbox": [left, top, right, bottom],
        "width_occupancy": round(
            (right - left) / width, 4
        ),
        "height_occupancy": round(
            (bottom - top) / height, 4
        ),
        "alpha_extrema": list(alpha.getextrema()),
    }


def create_preview(image):
    width, height = image.size

    # Fundo xadrez apenas para inspeção.
    # O PNG clean permanece transparente.
    checker = Image.new(
        "RGBA",
        (width, height),
        (210, 210, 210, 255),
    )

    draw = ImageDraw.Draw(checker)
    tile = 40

    for y in range(0, height, tile):
        for x in range(0, width, tile):
            if (x // tile + y // tile) % 2:
                draw.rectangle(
                    (
                        x,
                        y,
                        min(x + tile - 1, width - 1),
                        min(y + tile - 1, height - 1),
                    ),
                    fill=(115, 115, 115, 255),
                )

    checker.alpha_composite(image)

    return checker.convert("RGB")


def process(source, asset_name, session):
    source = Path(source).resolve()

    if not source.is_file():
        raise FileNotFoundError(source)

    run_id = datetime.now().strftime(
        "cleanup_%Y%m%d_%H%M%S_%f"
    )

    output_dir = (
        ROOT
        / "output"
        / asset_name
        / "image_cleanup"
        / run_id
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=False,
    )

    name = source.stem.removesuffix("_upscaled")

    with Image.open(source) as original:
        original.load()
        visual = original.convert("RGBA")

    print("[1/4] Preservando referência visual")

    visual_path = output_dir / f"{name}_visual.png"
    visual.save(visual_path)

    print("[2/4] Gerando máscara com rembg")

    # O fundo do PNG recebido é opaco.
    # Portanto, não utilizamos seu alfa original.
    rgb = visual.convert("RGB")

    result = remove(
        rgb,
        session=session,
        alpha_matting=False,
    )

    clean = result.convert("RGBA")

    # Remove as cores de pixels totalmente
    # transparentes, evitando resíduos ocultos.
    pixels = clean.load()

    for y in range(clean.height):
        for x in range(clean.width):
            r, g, b, a = pixels[x, y]
            if a == 0:
                pixels[x, y] = (0, 0, 0, 0)

    clean_path = output_dir / f"{name}_clean.png"
    clean.save(clean_path)

    print("[3/4] Criando prévia de transparência")

    preview = create_preview(clean)
    preview_path = output_dir / f"{name}_preview.png"
    preview.save(preview_path)

    print("[4/4] Gerando diagnóstico")

    metrics = alpha_metrics(clean)

    warnings = []

    if not metrics["valid"]:
        warnings.append(
            "A segmentação não identificou um objeto."
        )

    elif metrics["height_occupancy"] < 0.40:
        warnings.append(
            "Objeto ocupa menos de 40% da altura. "
            "Verifique se partes foram removidas."
        )

    if metrics["valid"]:
        if metrics["alpha_extrema"] == [255, 255]:
            warnings.append(
                "A imagem continua totalmente opaca."
            )

    report = {
        "asset_name": asset_name,
        "source": str(source),
        "resolution": list(visual.size),
        "segmentation_model": "u2net",
        "files": {
            "clean": str(clean_path),
            "visual": str(visual_path),
            "preview": str(preview_path),
        },
        "metrics": metrics,
        "warnings": warnings,
        "status": "PENDING_VISUAL_APPROVAL",
    }

    report_path = output_dir / "report.json"

    report_path.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n=== RESULTADO ===")
    print("Clean:", clean_path)
    print("Visual:", visual_path)
    print("Preview:", preview_path)
    print("Relatório:", report_path)
    print("Avisos:", warnings or "Nenhum aviso automático")

    return output_dir


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--source",
        required=True,
    )

    parser.add_argument(
        "--asset",
        default="afrodite",
    )

    args = parser.parse_args()

    print("=== ASSETFACTORY BACKGROUND CLEANUP ===")
    print("Carregando modelo U2Net...")

    session = new_session("u2net")

    process(
        source=args.source,
        asset_name=args.asset,
        session=session,
    )


if __name__ == "__main__":
    main()
