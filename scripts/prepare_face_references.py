
import argparse
import json
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageStat


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_SIZE = 1024
ALPHA_THRESHOLD = 16


def find_latest_image(asset, view):
    base = ROOT / "output" / asset / "image_final"

    if not base.exists():
        raise FileNotFoundError(base)

    candidates = list(
        base.glob(f"final_*/{view}_final.png")
    )

    if not candidates:
        raise FileNotFoundError(
            f"Imagem final não encontrada: {view}"
        )

    return max(
        candidates,
        key=lambda path: path.stat().st_mtime,
    )


def visible_bounds(image):
    alpha = image.getchannel("A")

    mask = alpha.point(
        lambda value: 255
        if value >= ALPHA_THRESHOLD
        else 0
    )

    bounds = mask.getbbox()

    if bounds is None:
        raise ValueError(
            "Imagem sem conteúdo visível."
        )

    return bounds


def extract_head_region(image, view):
    """
    Extrai a região superior do personagem.

    Importante:
    é um recorte geométrico da cabeça,
    não um detector semântico de rostos.
    """
    left, top, right, bottom = visible_bounds(image)

    character_height = bottom - top
    center_x = (left + right) / 2

    region_height = character_height * 0.36
    region_width = character_height * 0.48

    x0 = center_x - region_width / 2
    x1 = center_x + region_width / 2

    y0 = top
    y1 = top + region_height

    # Mantém os limites dentro do canvas.
    x0 = max(0, int(x0))
    y0 = max(0, int(y0))
    x1 = min(image.width, int(x1))
    y1 = min(image.height, int(y1))

    if x1 <= x0 or y1 <= y0:
        raise ValueError(
            f"Região inválida para {view}."
        )

    crop = image.crop((x0, y0, x1, y1))

    return crop, [x0, y0, x1, y1]


def square_reference(crop):
    """
    Gera referência quadrada sem deformar
    as proporções da imagem.
    """
    width, height = crop.size

    scale = min(
        OUTPUT_SIZE / width,
        OUTPUT_SIZE / height,
    )

    target_width = max(1, round(width * scale))
    target_height = max(1, round(height * scale))

    resized = crop.resize(
        (target_width, target_height),
        Image.Resampling.LANCZOS,
    )

    canvas = Image.new(
        "RGBA",
        (OUTPUT_SIZE, OUTPUT_SIZE),
        (0, 0, 0, 0),
    )

    x = (OUTPUT_SIZE - target_width) // 2
    y = (OUTPUT_SIZE - target_height) // 2

    canvas.alpha_composite(
        resized,
        (x, y),
    )

    return canvas


def make_preview(image):
    background = Image.new(
        "RGBA",
        image.size,
        (230, 230, 230, 255),
    )

    background.alpha_composite(image)
    return background.convert("RGB")


def measure_sharpness(crop):
    """
    Estimativa de nitidez da região recortada.

    Não equivale à nitidez específica do rosto:
    cabelos e acessórios também influenciam.
    """
    rgb = crop.convert("RGB")

    edges = rgb.convert("L").filter(
        ImageFilter.FIND_EDGES
    )

    return round(
        ImageStat.Stat(edges).var[0],
        3,
    )


def process_view(view, asset, output_dir):
    source = find_latest_image(asset, view)

    with Image.open(source) as image:
        image = image.convert("RGBA")
        image.load()

    crop, coordinates = extract_head_region(
        image,
        view,
    )

    reference = square_reference(crop)

    crop_path = output_dir / f"head_{view}_crop.png"
    ref_path = output_dir / f"head_{view}_reference.png"
    preview_path = output_dir / f"head_{view}_preview.png"

    crop.save(crop_path)
    reference.save(ref_path)

    make_preview(reference).save(preview_path)

    return {
        "source": str(source),
        "crop_coordinates": coordinates,
        "native_crop_resolution": list(crop.size),
        "reference_resolution": list(reference.size),
        "sharpness_indicator": measure_sharpness(crop),
        "crop": str(crop_path),
        "reference": str(ref_path),
        "preview": str(preview_path),
        "status": "PENDING_VISUAL_REVIEW",
    }


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--asset",
        default="afrodite",
    )

    args = parser.parse_args()

    run_id = datetime.now().strftime(
        "faces_%Y%m%d_%H%M%S_%f"
    )

    output_dir = (
        ROOT
        / "output"
        / args.asset
        / "face_references"
        / run_id
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=False,
    )

    results = {}

    print("=== ASSETFACTORY FACE REFERENCES ===")

    for view in ("front", "side"):
        try:
            result = process_view(
                view,
                args.asset,
                output_dir,
            )

            results[view] = result

            print(f"[OK] {view}")
            print(
                "  Recorte original:",
                result["native_crop_resolution"],
            )
            print(
                "  Nitidez estimada:",
                result["sharpness_indicator"],
            )

        except Exception as error:
            print(f"[ERRO] {view}: {error}")

            results[view] = {
                "status": "FAILED",
                "error": str(error),
            }

    report = {
        "asset": args.asset,
        "created_at": datetime.now().isoformat(),
        "method": "geometric_head_crop",
        "note": (
            "Os recortes não usam detector facial. "
            "Validar enquadramento visualmente."
        ),
        "results": results,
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
    print("Pasta:", output_dir)
    print("Relatório:", report_path)


if __name__ == "__main__":
    main()
