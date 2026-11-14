
import argparse
import json
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

from scripts.image_alignment import (
    normalize_image,
    get_metrics,
)


ROOT = Path(__file__).resolve().parents[1]

ALPHA_THRESHOLD = 16
MAX_SPECK_PIXELS = 16


def remove_isolated_specks(image):
    """
    Remove somente componentes isolados
    extremamente pequenos da máscara.

    Não remove regiões escuras grandes,
    pois podem ser partes legítimas do ativo.
    """
    rgba = np.array(
        image.convert("RGBA"),
        copy=True,
    )

    alpha = rgba[:, :, 3]

    visible = alpha >= ALPHA_THRESHOLD

    structure = np.ones(
        (3, 3),
        dtype=np.uint8,
    )

    labels, count = ndimage.label(
        visible,
        structure=structure,
    )

    sizes = np.bincount(
        labels.ravel(),
    )

    removed = 0
    components_removed = 0

    for index in range(1, count + 1):
        size = int(sizes[index])

        if size > MAX_SPECK_PIXELS:
            continue

        region = labels == index

        # Somente componentes isolados
        # muito pequenos são eliminados.
        rgba[region, 3] = 0

        removed += size
        components_removed += 1

    return Image.fromarray(
        rgba,
        "RGBA",
    ), {
        "components_detected": count,
        "components_removed": components_removed,
        "pixels_removed": removed,
    }


def detect_dark_edge_risk(image):
    """
    Conta pixels muito escuros e quase opacos
    próximos à transparência.

    É um diagnóstico, não uma remoção.
    """
    rgba = np.asarray(
        image.convert("RGBA")
    )

    rgb = rgba[:, :, :3]
    alpha = rgba[:, :, 3]

    visible = alpha >= ALPHA_THRESHOLD
    transparent = alpha < ALPHA_THRESHOLD

    near_background = ndimage.binary_dilation(
        transparent,
        iterations=3,
    )

    # Limite conservador para identificar
    # resíduos quase pretos.
    dark = np.max(rgb, axis=2) < 45

    candidates = (
        visible
        & near_background
        & dark
        & (alpha >= 220)
    )

    return int(np.count_nonzero(candidates))


def make_preview(image, background):
    width, height = image.size

    if background == "light":
        color = (235, 235, 235, 255)
    else:
        color = (35, 39, 49, 255)

    canvas = Image.new(
        "RGBA",
        (width, height),
        color,
    )

    canvas.alpha_composite(image)

    return canvas.convert("RGB")


def process(source, label, kind, output_dir):
    source = Path(source).resolve()

    if not source.is_file():
        raise FileNotFoundError(source)

    with Image.open(source) as original:
        if (
            "A" not in original.getbands()
            and "transparency" not in original.info
        ):
            raise ValueError(
                "Imagem sem transparência."
            )

        image = original.convert("RGBA")
        image.load()

    if image.getchannel("A").getextrema() == (
        255, 255
    ):
        raise ValueError(
            "Imagem totalmente opaca."
        )

    print(f"\n=== {label.upper()} ===")

    print("[1/4] Removendo resíduos isolados")

    cleaned, cleanup_metrics = (
        remove_isolated_specks(image)
    )

    print("[2/4] Normalizando geometria")

    normalized, scale = normalize_image(
        cleaned,
        kind,
    )

    metrics = get_metrics(normalized)

    print("[3/4] Verificando bordas")

    dark_pixels = detect_dark_edge_risk(
        normalized
    )

    warnings = []

    if dark_pixels > 0:
        warnings.append(
            f"{dark_pixels} pixels escuros próximos "
            "à transparência; revisar visualmente."
        )

    if abs(scale - 1.0) > 0.25:
        warnings.append(
            "Redimensionamento superior a 25%."
        )

    if kind == "character":
        expected_height = 0.86
        expected_baseline = 0.92

        if (
            abs(
                metrics["height_occupancy"]
                - expected_height
            ) > 0.02
        ):
            warnings.append(
                "Ocupação vertical fora da tolerância."
            )

        if (
            abs(
                metrics["baseline_ratio"]
                - expected_baseline
            ) > 0.02
        ):
            warnings.append(
                "Linha inferior fora da tolerância."
            )

    print("[4/4] Salvando resultados")

    final_path = (
        output_dir / f"{label}_final.png"
    )

    light_path = (
        output_dir / f"{label}_light.png"
    )

    dark_path = (
        output_dir / f"{label}_dark.png"
    )

    normalized.save(final_path)

    make_preview(
        normalized,
        "light",
    ).save(light_path)

    make_preview(
        normalized,
        "dark",
    ).save(dark_path)

    print(
        "[OK] Partículas removidas:",
        cleanup_metrics["pixels_removed"],
    )

    print(
        "[OK] Pixels escuros suspeitos:",
        dark_pixels,
    )

    print("[OK] Resultado:", final_path)

    return {
        "source": str(source),
        "output": str(final_path),
        "kind": kind,
        "scale": scale,
        "metrics": metrics,
        "cleanup": cleanup_metrics,
        "dark_edge_risk_pixels": dark_pixels,
        "warnings": warnings,
        "status": "PENDING_VISUAL_APPROVAL",
    }


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--asset",
        default="afrodite",
    )

    parser.add_argument(
        "--front",
        type=Path,
    )

    parser.add_argument(
        "--back",
        type=Path,
    )

    parser.add_argument(
        "--side",
        type=Path,
    )

    parser.add_argument(
        "--weapon",
        type=Path,
    )

    args = parser.parse_args()

    sources = {
        "front": args.front,
        "back": args.back,
        "side": args.side,
        "weapon": args.weapon,
    }

    selected = {
        label: source
        for label, source in sources.items()
        if source is not None
    }

    if not selected:
        parser.error(
            "Informe pelo menos uma imagem."
        )

    run_id = datetime.now().strftime(
        "final_%Y%m%d_%H%M%S_%f"
    )

    output_dir = (
        ROOT
        / "output"
        / args.asset
        / "image_final"
        / run_id
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=False,
    )

    results = {}

    print("=== ASSETFACTORY IMAGE FINALIZATION ===")

    for label, source in selected.items():
        kind = (
            "weapon"
            if label == "weapon"
            else "character"
        )

        try:
            results[label] = process(
                source,
                label,
                kind,
                output_dir,
            )

        except Exception as error:
            print(
                f"[ERRO] {label}: {error}"
            )

            results[label] = {
                "source": str(source),
                "status": "FAILED",
                "error": str(error),
            }

    report = {
        "asset": args.asset,
        "created_at": datetime.now().isoformat(),
        "canvas_size": [1536, 1536],
        "status": "PENDING_VISUAL_APPROVAL",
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

    print("\n=== FINALIZAÇÃO ===")
    print("Pasta:", output_dir)
    print("Relatório:", report_path)


if __name__ == "__main__":
    main()
