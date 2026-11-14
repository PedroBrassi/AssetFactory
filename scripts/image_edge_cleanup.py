
import argparse
import json
from datetime import datetime
from pathlib import Path

import numpy as np

from PIL import Image, ImageDraw
from scipy.ndimage import distance_transform_edt


ROOT = Path(__file__).resolve().parents[1]


def make_checker(image):
    """Cria uma prévia sem modificar a transparência."""
    width, height = image.size

    checker = Image.new(
        "RGBA",
        (width, height),
        (205, 205, 205, 255),
    )

    draw = ImageDraw.Draw(checker)

    tile = 32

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


def refine_edges(
    image,
    max_distance=6,
    darkness_ratio=0.78,
    strength=0.80,
):
    """
    Corrige cores escuras em pixels semitransparentes.

    A máscara alfa não é alterada.
    Os pixels totalmente opacos permanecem intactos.
    """
    rgba = np.asarray(
        image.convert("RGBA"),
        dtype=np.uint8,
    ).copy()

    alpha = rgba[:, :, 3]
    rgb = rgba[:, :, :3]

    # Pixels suficientemente opacos são referências
    # para recuperar a cor próxima da borda.
    interior = alpha >= 245

    if not interior.any():
        raise ValueError(
            "Não há pixels opacos suficientes "
            "para recuperar as cores das bordas."
        )

    # Para cada pixel, localiza o pixel de referência
    # opaco mais próximo.
    distances, indices = distance_transform_edt(
        ~interior,
        return_indices=True,
    )

    # Corrigir apenas bordas parcialmente transparentes.
    candidates = (
        (alpha >= 8)
        & (alpha < 245)
        & (distances <= max_distance)
    )

    ys, xs = np.where(candidates)

    changed = 0

    if len(ys):
        original = rgb[ys, xs].astype(
            np.float32
        )

        nearest_y = indices[0, ys, xs]
        nearest_x = indices[1, ys, xs]

        reference = rgb[
            nearest_y,
            nearest_x,
        ].astype(np.float32)

        # Luminosidade aproximada das cores RGB.
        weights = np.array(
            [0.2126, 0.7152, 0.0722],
            dtype=np.float32,
        )

        original_luma = original @ weights
        reference_luma = reference @ weights

        # Somente cores significativamente mais escuras
        # que o interior próximo são consideradas suspeitas.
        contaminated = (
            (reference_luma >= 35)
            & (
                original_luma
                < reference_luma * darkness_ratio
            )
        )

        target_y = ys[contaminated]
        target_x = xs[contaminated]

        if len(target_y):
            old_colors = original[contaminated]
            ref_colors = reference[contaminated]

            new_colors = (
                old_colors * (1 - strength)
                + ref_colors * strength
            )

            rgb[target_y, target_x] = np.clip(
                new_colors,
                0,
                255,
            ).astype(np.uint8)

            changed = len(target_y)

    result = Image.fromarray(
        rgba,
        mode="RGBA",
    )

    report = {
        "semi_transparent_candidates": int(
            len(ys)
        ),
        "corrected_pixels": int(changed),
        "alpha_preserved": True,
        "max_distance": max_distance,
        "darkness_ratio": darkness_ratio,
        "strength": strength,
    }

    return result, report


def comparison_image(original, refined):
    """Cria comparativo lado a lado."""
    previews = [
        make_checker(original),
        make_checker(refined),
    ]

    target_width = 550
    thumbnails = []

    for preview in previews:
        ratio = target_width / preview.width

        target_height = round(
            preview.height * ratio
        )

        thumbnails.append(
            preview.resize(
                (target_width, target_height),
                Image.Resampling.LANCZOS,
            )
        )

    height = max(
        thumb.height for thumb in thumbnails
    )

    canvas = Image.new(
        "RGB",
        (target_width * 2, height + 42),
        (35, 35, 40),
    )

    draw = ImageDraw.Draw(canvas)

    draw.text(
        (15, 14),
        "ANTES",
        fill=(255, 255, 255),
    )

    draw.text(
        (target_width + 15, 14),
        "DEPOIS",
        fill=(255, 255, 255),
    )

    for index, thumb in enumerate(thumbnails):
        canvas.paste(
            thumb,
            (index * target_width, 42),
        )

    return canvas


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

    parser.add_argument(
        "--distance",
        type=int,
        default=6,
    )

    parser.add_argument(
        "--strength",
        type=float,
        default=0.80,
    )

    args = parser.parse_args()

    if not 1 <= args.distance <= 20:
        parser.error(
            "--distance deve estar entre 1 e 20"
        )

    if not 0 <= args.strength <= 1:
        parser.error(
            "--strength deve estar entre 0 e 1"
        )

    source = Path(args.source).resolve()

    if not source.is_file():
        parser.error(
            f"Arquivo não encontrado: {source}"
        )

    with Image.open(source) as image:
        original = image.convert("RGBA")
        original.load()

    alpha_min, alpha_max = (
        original.getchannel("A").getextrema()
    )

    if alpha_min == alpha_max == 255:
        parser.error(
            "A imagem não possui transparência efetiva."
        )

    print("=== ASSETFACTORY EDGE CLEANUP ===")
    print("[1/3] Analisando bordas...")

    refined, metrics = refine_edges(
        original,
        max_distance=args.distance,
        strength=args.strength,
    )

    run_id = datetime.now().strftime(
        "edges_%Y%m%d_%H%M%S_%f"
    )

    output_dir = (
        ROOT
        / "output"
        / args.asset
        / "image_edge_cleanup"
        / run_id
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=False,
    )

    label = source.stem

    for suffix in (
        "_refined",
        "_clean",
        "_edge_clean",
    ):
        if label.endswith(suffix):
            label = label.removesuffix(suffix)
            break

    result_path = (
        output_dir / f"{label}_edge_clean.png"
    )

    comparison_path = (
        output_dir / f"{label}_comparison.png"
    )

    report_path = (
        output_dir / "report.json"
    )

    print("[2/3] Salvando resultado...")

    refined.save(result_path)

    comparison_image(
        original,
        refined,
    ).save(comparison_path)

    report = {
        "asset": args.asset,
        "source": str(source),
        "result": str(result_path),
        "comparison": str(comparison_path),
        "resolution": list(original.size),
        "metrics": metrics,
        "status": "PENDING_VISUAL_APPROVAL",
        "created_at": datetime.now().isoformat(),
    }

    report_path.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("[3/3] Concluído.")
    print()
    print("Pixels corrigidos:", metrics["corrected_pixels"])
    print("Imagem:", result_path)
    print("Comparação:", comparison_path)
    print("Relatório:", report_path)


if __name__ == "__main__":
    main()
