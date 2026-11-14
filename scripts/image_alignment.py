
import argparse
import json
from datetime import datetime
from pathlib import Path

from PIL import Image


CANVAS_SIZE = 1536

CHARACTER_HEIGHT = 0.86
CHARACTER_BASELINE = 0.92
CHARACTER_MAX_WIDTH = 0.88

WEAPON_MAX_FILL = 0.82

ALPHA_THRESHOLD = 16

SUPPORTED = {".png", ".webp"}


def get_visible_bounds(image):
    """Identifica a área ocupada por pixels visíveis."""
    alpha = image.getchannel("A")

    mask = alpha.point(
        lambda value: 255
        if value >= ALPHA_THRESHOLD
        else 0
    )

    return mask.getbbox()


def get_metrics(image):
    width, height = image.size
    bbox = get_visible_bounds(image)

    if bbox is None:
        raise ValueError(
            "Imagem sem pixels visíveis."
        )

    left, top, right, bottom = bbox

    object_width = right - left
    object_height = bottom - top

    center_x = (left + right) / 2

    return {
        "canvas": [width, height],
        "bounding_box": [left, top, right, bottom],
        "object_width": object_width,
        "object_height": object_height,
        "width_occupancy": round(
            object_width / width, 4
        ),
        "height_occupancy": round(
            object_height / height, 4
        ),
        "horizontal_center_offset": round(
            (center_x - width / 2) / width,
            4,
        ),
        "baseline_ratio": round(
            bottom / height, 4
        ),
    }


def normalize_image(image, kind):
    """
    Reposiciona a silhueta no canvas,
    sem alterar o arquivo de origem.
    """
    bbox = get_visible_bounds(image)

    if bbox is None:
        raise ValueError(
            "Não é possível normalizar imagem vazia."
        )

    cropped = image.crop(bbox)

    source_width, source_height = cropped.size

    if kind == "weapon":
        max_width = int(
            CANVAS_SIZE * WEAPON_MAX_FILL
        )
        max_height = int(
            CANVAS_SIZE * WEAPON_MAX_FILL
        )

    else:
        max_width = int(
            CANVAS_SIZE * CHARACTER_MAX_WIDTH
        )
        max_height = int(
            CANVAS_SIZE * CHARACTER_HEIGHT
        )

    scale = min(
        max_width / source_width,
        max_height / source_height,
    )

    new_width = max(
        1, round(source_width * scale)
    )
    new_height = max(
        1, round(source_height * scale)
    )

    # Evita uma interpolação desnecessária
    # quando a dimensão já está correta.
    if (
        new_width == source_width
        and new_height == source_height
    ):
        resized = cropped
    else:
        resized = cropped.resize(
            (new_width, new_height),
            Image.Resampling.LANCZOS,
        )

    canvas = Image.new(
        "RGBA",
        (CANVAS_SIZE, CANVAS_SIZE),
        (0, 0, 0, 0),
    )

    x = (CANVAS_SIZE - new_width) // 2

    if kind == "weapon":
        y = (CANVAS_SIZE - new_height) // 2
    else:
        baseline = int(
            CANVAS_SIZE * CHARACTER_BASELINE
        )
        y = baseline - new_height

    canvas.alpha_composite(
        resized,
        (x, y),
    )

    return canvas, round(scale, 4)


def process_image(source, destination, kind):
    with Image.open(source) as original:
        if (
            "A" not in original.getbands()
            and "transparency" not in original.info
        ):
            raise ValueError(
                "A imagem não contém canal alfa. "
                "Verifique a remoção de fundo."
            )

        image = original.convert("RGBA")
        image.load()

    before = get_metrics(image)

    normalized, scale = normalize_image(
        image, kind
    )

    after = get_metrics(normalized)

    # Cada execução grava uma pasta nova.
    # Nunca substitui a imagem preparada.
    normalized.save(destination, "PNG")

    warnings = []

    if abs(scale - 1.0) > 0.15:
        warnings.append(
            "Reescala superior a 15%. "
            "Conferir se não houve perda de nitidez."
        )

    if kind == "character":
        if after["height_occupancy"] < 0.80:
            warnings.append(
                "Personagem ocupa menos de 80% "
                "da altura do canvas."
            )

        if after["width_occupancy"] > 0.90:
            warnings.append(
                "Personagem muito próximo "
                "das bordas laterais."
            )

    return {
        "source": str(source),
        "output": str(destination),
        "kind": kind,
        "scale_applied": scale,
        "before": before,
        "after": after,
        "warnings": warnings,
        "status": "PENDING_VISUAL_APPROVAL",
    }


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "input_dir",
        help="Diretório das imagens preparadas",
    )

    parser.add_argument(
        "output_dir",
        help="Diretório das imagens normalizadas",
    )

    args = parser.parse_args()

    input_dir = Path(
        args.input_dir
    ).resolve()

    output_dir = Path(
        args.output_dir
    ).resolve()

    if not input_dir.is_dir():
        parser.error(
            f"Pasta não encontrada: {input_dir}"
        )

    if (
        output_dir == input_dir
        or input_dir in output_dir.parents
    ):
        parser.error(
            "A saída não pode estar dentro "
            "da pasta de entrada."
        )

    # Pasta única, sem sobrescrever execuções.
    run_name = datetime.now().strftime(
        "alignment_%Y%m%d_%H%M%S_%f"
    )

    run_dir = output_dir / run_name

    run_dir.mkdir(
        parents=True,
        exist_ok=False,
    )

    results = {}

    files = sorted(
        path
        for path in input_dir.iterdir()
        if (
            path.is_file()
            and path.suffix.lower() in SUPPORTED
            and path.stem.endswith("_prepared")
            and not path.stem.startswith("all_")
        )
    )

    for source in files:
        label = source.stem.removesuffix(
            "_prepared"
        )

        kind = (
            "weapon"
            if "weapon" in label.lower()
            else "character"
        )

        destination = (
            run_dir
            / f"{label}_normalized.png"
        )

        try:
            result = process_image(
                source,
                destination,
                kind,
            )

            results[label] = result

            print(
                f"[OK] {label}: "
                f"escala={result['scale_applied']} | "
                f"ocupação vertical="
                f"{result['after']['height_occupancy']:.1%}"
            )

        except Exception as error:
            results[label] = {
                "status": "FAILED",
                "source": str(source),
                "error": str(error),
            }

            print(
                f"[ERRO] {label}: {error}"
            )

    report = {
        "schema_version": 1,
        "created_at": datetime.now().isoformat(),
        "canvas_size": [
            CANVAS_SIZE,
            CANVAS_SIZE,
        ],
        "status": "PENDING_VISUAL_APPROVAL",
        "images": results,
    }

    report_path = run_dir / "report.json"

    report_path.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(
        f"\n[OK] Relatório: {report_path}"
    )
    print(
        f"[OK] Pasta: {run_dir}"
    )


if __name__ == "__main__":
    main()