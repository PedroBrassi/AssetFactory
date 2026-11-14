
import json
import math

from datetime import datetime
from pathlib import Path
from PIL import Image, ImageFilter, ImageOps, ImageStat


SUPPORTED_FORMATS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".tif",
    ".tiff",
}

# Valores iniciais, sujeitos a calibração.
MIN_DIMENSION = 512
RECOMMENDED_DIMENSION = 1024


class ImageValidationAgent:
    """
    Validação técnica de imagens para o AssetFactory.

    Não modifica arquivos originais.
    Não afirma reconhecer pose, objetos ou vistas
    sem um modelo de visão.
    """

    def __init__(self, output_root=None):
        if output_root is None:
            output_root = (
                Path(__file__).resolve().parents[1]
                / "output"
            )

        self.output_root = Path(output_root).resolve()

    def analyze(self, image_path):
        path = Path(image_path).resolve()

        errors = []
        warnings = []
        recommendations = []

        if not path.is_file():
            raise FileNotFoundError(
                f"Imagem não encontrada: {path}"
            )

        if path.suffix.lower() not in SUPPORTED_FORMATS:
            raise ValueError(
                f"Formato não suportado: {path.suffix}"
            )

        with Image.open(path) as original:
            image_format = original.format
            original_mode = original.mode
            frame_count = getattr(
                original, "n_frames", 1
            )

            # Corrige orientação EXIF somente
            # em memória, para análise.
            image = ImageOps.exif_transpose(
                original
            )

            image.load()

            width, height = image.size

            has_alpha = (
                "A" in image.getbands()
                or "transparency" in image.info
            )

            # RGB apenas para métricas técnicas.
            rgb = image.convert("RGB")

            # Reduz o custo de análise.
            preview = rgb.copy()
            preview.thumbnail((1024, 1024))

            grayscale = preview.convert("L")

            # Estimativa de variação de bordas.
            edges = grayscale.filter(
                ImageFilter.FIND_EDGES
            )

            edge_variance = (
                ImageStat.Stat(edges).var[0]
            )

            # Entropia do histograma em bits.
            histogram = grayscale.histogram()
            total = sum(histogram)

            entropy = 0.0

            if total:
                for count in histogram:
                    if count:
                        probability = count / total
                        entropy -= (
                            probability
                            * math.log2(probability)
                        )

            # Percentual de pixels muito escuros
            # ou muito claros na prévia.
            extreme_pixels = sum(
                histogram[:6]
            ) + sum(histogram[250:])

            extreme_ratio = (
                extreme_pixels / total
                if total
                else 0.0
            )

        shorter_side = min(width, height)
        longer_side = max(width, height)

        if shorter_side < MIN_DIMENSION:
            warnings.append(
                "A menor dimensão está abaixo "
                "da referência inicial de 512 px."
            )

            recommendations.append(
                "Obter uma imagem de origem "
                "com maior resolução."
            )

        if shorter_side < RECOMMENDED_DIMENSION:
            recommendations.append(
                "Avaliar se a resolução disponível "
                "é suficiente para os detalhes "
                "do personagem."
            )

        if width / max(1, height) > 2.0:
            warnings.append(
                "Imagem muito larga: pode conter "
                "múltiplas vistas ou uma composição."
            )

        if height / max(1, width) > 3.0:
            warnings.append(
                "Imagem muito alta: verificar "
                "o enquadramento do objeto."
            )

        if not has_alpha:
            recommendations.append(
                "A imagem não possui transparência. "
                "Avaliar isolamento do personagem."
            )

        if frame_count > 1:
            warnings.append(
                "Arquivo com múltiplos quadros. "
                "Selecionar uma imagem estática."
            )

        # São dados descritivos, não diagnósticos
        # definitivos de qualidade semântica.
        metrics = {
            "edge_variance": round(
                edge_variance, 3
            ),
            "grayscale_entropy": round(
                entropy, 3
            ),
            "extreme_luminance_ratio": round(
                extreme_ratio, 4
            ),
        }

        if errors:
            status = "FAIL"
        elif warnings:
            status = "REVIEW_REQUIRED"
        else:
            status = "TECHNICAL_CHECK_PASSED"

        report = {
            "schema_version": 1,
            "source": str(path),
            "created_at": datetime.now().isoformat(),
            "status": status,
            "technical": {
                "width": width,
                "height": height,
                "shorter_side": shorter_side,
                "longer_side": longer_side,
                "format": image_format,
                "mode": original_mode,
                "has_alpha": has_alpha,
                "frames": frame_count,
                "size_mb": round(
                    path.stat().st_size / (1024 ** 2),
                    3,
                ),
            },
            "metrics": metrics,
            "errors": errors,
            "warnings": warnings,
            "recommendations": recommendations,
            "semantic_validation": {
                "status": "NOT_RUN",
                "checks": [
                    "personagem_principal",
                    "pose",
                    "perspectiva",
                    "consistencia_visual",
                    "arma_e_acessorios",
                    "oclusoes",
                    "fundo",
                ],
            },
            "approved_for_3d": False,
            "original_preserved": True,
        }

        return report

    def analyze_and_save(
        self,
        image_path,
        asset_name,
    ):
        report = self.analyze(image_path)

        safe_name = "".join(
            char
            if char.isalnum() or char in "_-"
            else "_"
            for char in asset_name
        ).strip("_")

        if not safe_name:
            raise ValueError(
                "Nome do ativo inválido."
            )

        source_stem = Path(image_path).stem

        destination = (
            self.output_root
            / safe_name
            / "image_validation"
            / f"{source_stem}_report.json"
        )

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        destination.write_text(
            json.dumps(
                report,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return report, destination
