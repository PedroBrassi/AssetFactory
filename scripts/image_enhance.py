
import argparse
import json
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps


SUPPORTED = {
    ".png", ".jpg", ".jpeg", ".webp",
    ".tif", ".tiff"
}


def enhance_image(
    source: Path,
    destination: Path,
    target_size: int = 1536,
    sharpen: bool = False,
):
    if not source.is_file():
        raise FileNotFoundError(source)

    if source.suffix.lower() not in SUPPORTED:
        raise ValueError(
            f"Formato não suportado: {source.suffix}"
        )

    if source.resolve() == destination.resolve():
        raise ValueError(
            "A saída não pode sobrescrever a origem."
        )

    with Image.open(source) as original:
        image = ImageOps.exif_transpose(original)
        image.load()

        if image.mode not in ("RGB", "RGBA"):
            if (
                "A" in image.getbands()
                or "transparency" in image.info
            ):
                image = image.convert("RGBA")
            else:
                image = image.convert("RGB")

        original_width, original_height = image.size

        # Evita diminuir a resolução original.
        largest = max(original_width, original_height)

        scale = max(1.0, target_size / largest)

        new_width = round(original_width * scale)
        new_height = round(original_height * scale)

        if scale > 1.0:
            image = image.resize(
                (new_width, new_height),
                Image.Resampling.LANCZOS,
            )

        # Realce opcional e moderado.
        # Evita modificar o canal alfa.
        if sharpen:
            if image.mode == "RGBA":
                alpha = image.getchannel("A")
                rgb = image.convert("RGB")

                rgb = rgb.filter(
                    ImageFilter.UnsharpMask(
                        radius=1.0,
                        percent=110,
                        threshold=3,
                    )
                )

                rgb.putalpha(alpha)
                image = rgb
            else:
                image = image.filter(
                    ImageFilter.UnsharpMask(
                        radius=1.0,
                        percent=110,
                        threshold=3,
                    )
                )

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        image.save(
            destination,
            format="PNG",
            optimize=True,
        )

        return {
            "source": str(source),
            "output": str(destination),
            "original_resolution": [
                original_width,
                original_height,
            ],
            "output_resolution": [
                new_width,
                new_height,
            ],
            "scale_factor": round(scale, 4),
            "sharpen": sharpen,
            "method": "LANCZOS",
            "alpha_preserved": image.mode == "RGBA",
            "created_at": datetime.now().isoformat(),
        }


def main():
    parser = argparse.ArgumentParser(
        description="AssetFactory - Image Enhancement"
    )

    parser.add_argument(
        "input_dir",
        help="Pasta com imagens originais ou recortadas",
    )

    parser.add_argument(
        "output_dir",
        help="Pasta de destino",
    )

    parser.add_argument(
        "--size",
        type=int,
        default=1536,
        help="Tamanho mínimo do maior lado",
    )

    parser.add_argument(
        "--sharpen",
        action="store_true",
        help="Aplicar nitidez moderada",
    )

    args = parser.parse_args()

    if not 512 <= args.size <= 4096:
        parser.error(
            "--size deve estar entre 512 e 4096."
        )

    source_dir = Path(args.input_dir).resolve()
    output_dir = Path(args.output_dir).resolve()

    if not source_dir.is_dir():
        parser.error(
            f"Pasta não encontrada: {source_dir}"
        )

    if (
        output_dir == source_dir
        or source_dir in output_dir.parents
    ):
        parser.error(
            "A pasta de saída deve ficar fora "
            "da pasta de entrada."
        )

    images = sorted(
        path for path in source_dir.iterdir()
        if path.is_file()
        and path.suffix.lower() in SUPPORTED
    )

    if not images:
        print("[AVISO] Nenhuma imagem encontrada.")
        return

    reports = []

    for source in images:
        destination = (
            output_dir
            / f"{source.stem}_enhanced.png"
        )

        if destination.exists():
            print(
                f"[IGNORADO] Saída já existe: "
                f"{destination.name}"
            )
            continue

        try:
            report = enhance_image(
                source,
                destination,
                target_size=args.size,
                sharpen=args.sharpen,
            )

            reports.append(report)

            print(
                f"[OK] {source.name}: "
                f"{report['original_resolution']} "
                f"-> {report['output_resolution']}"
            )

        except Exception as error:
            print(
                f"[ERRO] {source.name}: {error}"
            )

    if reports:
        report_path = output_dir / (
            "enhancement_"
            + datetime.now().strftime(
                "%Y%m%d_%H%M%S_%f"
            )
            + ".json"
        )

        report_path.write_text(
            json.dumps(
                reports,
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        print(
            f"\n[OK] Relatório: {report_path}"
        )

    print(
        f"[FINALIZADO] {len(reports)} "
        "imagem(ns) processada(s)."
    )


if __name__ == "__main__":
    main()
