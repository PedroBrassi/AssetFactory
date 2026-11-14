
import argparse
from pathlib import Path
from PIL import Image, ImageDraw


SIZE = 1024


def on_background(image):
    image = image.convert("RGBA")

    canvas = Image.new(
        "RGBA",
        image.size,
        (235, 235, 235, 255),
    )

    canvas.alpha_composite(image)
    return canvas.convert("RGB")


def add_guides(image):
    result = image.copy()
    draw = ImageDraw.Draw(result)

    cx = result.width // 2
    cy = result.height // 2

    draw.line(
        (cx, 0, cx, result.height),
        fill=(40, 190, 210),
        width=2,
    )

    draw.line(
        (0, cy, result.width, cy),
        fill=(40, 190, 210),
        width=2,
    )

    return result


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--reference",
        required=True,
    )

    parser.add_argument(
        "--mesh",
        required=True,
    )

    parser.add_argument(
        "--output",
        required=True,
    )

    args = parser.parse_args()

    reference_path = Path(
        args.reference
    ).resolve()

    mesh_path = Path(
        args.mesh
    ).resolve()

    output_path = Path(
        args.output
    ).resolve()

    if not reference_path.is_file():
        raise FileNotFoundError(
            reference_path
        )

    if not mesh_path.is_file():
        raise FileNotFoundError(
            mesh_path
        )

    if output_path.exists():
        raise FileExistsError(
            output_path
        )

    with Image.open(reference_path) as image:
        reference = image.convert("RGBA")
        reference.load()

    with Image.open(mesh_path) as image:
        mesh = image.convert("RGBA")
        mesh.load()

    reference = reference.resize(
        (SIZE, SIZE),
        Image.Resampling.LANCZOS,
    )

    mesh = mesh.resize(
        (SIZE, SIZE),
        Image.Resampling.LANCZOS,
    )

    # Comparação preliminar:
    # os centros dos canvas coincidem,
    # mas os marcos anatômicos ainda
    # NÃO foram alinhados.
    reference_bg = on_background(reference)
    mesh_bg = on_background(mesh)

    overlay = Image.blend(
        reference_bg,
        mesh_bg,
        0.5,
    )

    panels = [
        add_guides(reference_bg),
        add_guides(mesh_bg),
        add_guides(overlay),
    ]

    labels = [
        "REFERENCIA 2D",
        "GEOMETRIA 3D",
        "SOBREPOSICAO 50%",
    ]

    header = 44

    comparison = Image.new(
        "RGB",
        (SIZE * 3, SIZE + header),
        (35, 39, 49),
    )

    draw = ImageDraw.Draw(comparison)

    for index, panel in enumerate(panels):
        x = index * SIZE

        comparison.paste(
            panel,
            (x, header),
        )

        draw.text(
            (x + 18, 14),
            labels[index],
            fill=(255, 255, 255),
        )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    comparison.save(output_path)

    print("[OK] Comparação:", output_path)
    print(
        "[INFO] Sobreposição preliminar. "
        "Ainda não há registro por olhos, nariz e boca."
    )


if __name__ == "__main__":
    main()
