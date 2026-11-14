import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageEnhance, ImageOps
from rembg import remove, new_session


ROOT = Path(__file__).resolve().parent.parent


@dataclass
class PreparedImageResult:
    label: str
    source: Path
    output: Path
    original_size: tuple[int, int]
    final_size: tuple[int, int]
    kind: str


@dataclass
class PreparedBatchResult:
    object_name: str
    output_dir: Path
    images: dict[str, PreparedImageResult]
    report_path: Path
    sheet_path: Path | None


class BackgroundRemover:
    def __init__(self, providers=None):
        if providers is None:
            providers = ["CPUExecutionProvider"]

        self.session = new_session(
            "u2net",
            providers=providers,
        )

    def __call__(self, image: Image.Image) -> Image.Image:
        output = remove(
            image,
            session=self.session,
            bgcolor=[255, 255, 255, 0],
        )
        return output.convert("RGBA")


class ImagePreparationService:
    CHARACTER_KEYS = {"front", "back", "left", "right", "side"}
    WEAPON_HINTS = {"weapon", "arma", "sword", "spear", "bow"}

    def __init__(
        self,
        canvas_size=(1536, 1536),
        character_height_ratio=0.86,
        character_baseline_ratio=0.92,
        weapon_fill_ratio=0.82,
        remove_background=True,
        apply_enhancement=True,
    ):
        self.canvas_size = canvas_size
        self.character_height_ratio = character_height_ratio
        self.character_baseline_ratio = character_baseline_ratio
        self.weapon_fill_ratio = weapon_fill_ratio
        self.remove_background = remove_background
        self.apply_enhancement = apply_enhancement

        self.background_remover = None
        if self.remove_background:
            self.background_remover = BackgroundRemover(
                providers=["CPUExecutionProvider"]
            )

    def prepare_batch(
        self,
        object_name: str,
        sources: dict[str, str | Path],
        output_root: Path | str | None = None,
    ) -> PreparedBatchResult:
        if not object_name:
            raise ValueError("object_name obrigatorio.")

        if not sources:
            raise ValueError("Nenhuma imagem informada.")

        output_root = (
            Path(output_root).resolve()
            if output_root
            else ROOT / "output"
        )

        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        output_dir = (
            output_root
            / object_name
            / "image_prepared"
            / f"prep_{timestamp}"
        )
        output_dir.mkdir(parents=True, exist_ok=True)

        processed: dict[str, PreparedImageResult] = {}

        for label, source in sources.items():
            source_path = self._validate_image(source, label)
            kind = self._infer_kind(label, source_path)

            prepared = self._prepare_single(
                label=label,
                source=source_path,
                output_dir=output_dir,
                kind=kind,
            )

            processed[label] = prepared

        sheet_path = self._build_sheet(output_dir, processed)
        report_path = self._write_report(
            object_name=object_name,
            output_dir=output_dir,
            processed=processed,
            sheet_path=sheet_path,
        )

        return PreparedBatchResult(
            object_name=object_name,
            output_dir=output_dir,
            images=processed,
            report_path=report_path,
            sheet_path=sheet_path,
        )

    def _prepare_single(
        self,
        label: str,
        source: Path,
        output_dir: Path,
        kind: str,
    ) -> PreparedImageResult:
        with Image.open(source) as original:
            image = original.convert("RGBA")
            original_size = image.size

        if self.background_remover is not None:
            image = self.background_remover(image)

        image = self._crop_to_alpha(image)

        if self.apply_enhancement:
            image = self._enhance_image(image)

        if kind == "weapon":
            image = self._place_weapon_on_canvas(image)
        else:
            image = self._place_character_on_canvas(image)

        output_name = f"{label}_prepared.png"
        output_path = output_dir / output_name
        image.save(output_path)

        return PreparedImageResult(
            label=label,
            source=source,
            output=output_path,
            original_size=original_size,
            final_size=image.size,
            kind=kind,
        )

    def _validate_image(
        self,
        source: str | Path,
        label: str,
    ) -> Path:
        path = Path(source).resolve()

        if not path.is_file():
            raise FileNotFoundError(
                f"Imagem '{label}' nao encontrada: {path}"
            )

        if path.suffix.lower() not in {
            ".png", ".jpg", ".jpeg", ".webp"
        }:
            raise ValueError(
                f"Formato nao suportado em '{label}': {path}"
            )

        return path

    def _infer_kind(self, label: str, source: Path) -> str:
        text = f"{label} {source.stem}".lower()

        if any(token in text for token in self.WEAPON_HINTS):
            return "weapon"

        return "character"

    def _crop_to_alpha(self, image: Image.Image) -> Image.Image:
        alpha = image.getchannel("A")
        bbox = alpha.getbbox()

        if bbox is None:
            return image

        return image.crop(bbox)

    def _enhance_image(self, image: Image.Image) -> Image.Image:
        alpha = image.getchannel("A")
        rgb = image.convert("RGB")

        rgb = ImageOps.autocontrast(rgb, cutoff=1)

        rgb = ImageEnhance.Sharpness(rgb).enhance(1.18)
        rgb = ImageEnhance.Contrast(rgb).enhance(1.05)
        rgb = ImageEnhance.Color(rgb).enhance(1.02)

        enhanced = rgb.convert("RGBA")
        enhanced.putalpha(alpha)
        return enhanced

    def _place_character_on_canvas(
        self,
        cropped: Image.Image,
    ) -> Image.Image:
        canvas_w, canvas_h = self.canvas_size
        target_h = int(canvas_h * self.character_height_ratio)
        baseline_y = int(canvas_h * self.character_baseline_ratio)

        src_w, src_h = cropped.size

        if src_w <= 0 or src_h <= 0:
            raise ValueError("Imagem do personagem invalida.")

        scale = target_h / src_h
        new_w = max(1, int(src_w * scale))
        new_h = max(1, int(src_h * scale))

        resized = cropped.resize(
            (new_w, new_h),
            Image.Resampling.LANCZOS,
        )

        canvas = Image.new(
            "RGBA",
            (canvas_w, canvas_h),
            (255, 255, 255, 0),
        )

        x = (canvas_w - new_w) // 2
        y = baseline_y - new_h

        if y < 0:
            y = 0

        canvas.alpha_composite(resized, (x, y))
        return canvas

    def _place_weapon_on_canvas(
        self,
        cropped: Image.Image,
    ) -> Image.Image:
        canvas_w, canvas_h = self.canvas_size

        max_w = int(canvas_w * self.weapon_fill_ratio)
        max_h = int(canvas_h * self.weapon_fill_ratio)

        src_w, src_h = cropped.size

        if src_w <= 0 or src_h <= 0:
            raise ValueError("Imagem da arma invalida.")

        scale = min(max_w / src_w, max_h / src_h)
        new_w = max(1, int(src_w * scale))
        new_h = max(1, int(src_h * scale))

        resized = cropped.resize(
            (new_w, new_h),
            Image.Resampling.LANCZOS,
        )

        canvas = Image.new(
            "RGBA",
            (canvas_w, canvas_h),
            (255, 255, 255, 0),
        )

        x = (canvas_w - new_w) // 2
        y = (canvas_h - new_h) // 2

        canvas.alpha_composite(resized, (x, y))
        return canvas

    def _build_sheet(
        self,
        output_dir: Path,
        processed: dict[str, PreparedImageResult],
    ) -> Path | None:
        if not processed:
            return None

        labels = list(processed.keys())
        count = len(labels)

        columns = 2 if count > 1 else 1
        rows = (count + columns - 1) // columns

        cell_w = 420
        cell_h = 460
        padding = 24
        header_h = 36

        width = padding + columns * cell_w + (columns - 1) * padding + padding
        height = padding + rows * cell_h + (rows - 1) * padding + padding

        sheet = Image.new(
            "RGB",
            (width, height),
            (22, 28, 36),
        )

        for index, label in enumerate(labels):
            row = index // columns
            col = index % columns

            x0 = padding + col * (cell_w + padding)
            y0 = padding + row * (cell_h + padding)

            with Image.open(processed[label].output) as img:
                img = img.convert("RGBA")
                preview = Image.new(
                    "RGBA",
                    (cell_w, cell_h),
                    (32, 39, 49, 255),
                )

                fit = img.copy()
                fit.thumbnail(
                    (cell_w - 40, cell_h - header_h - 30),
                    Image.Resampling.LANCZOS,
                )

                px = (cell_w - fit.width) // 2
                py = header_h + (
                    (cell_h - header_h - fit.height) // 2
                )

                preview.alpha_composite(fit, (px, py))
                sheet.paste(
                    preview.convert("RGB"),
                    (x0, y0),
                )

        sheet_path = output_dir / "all_prepared.png"
        sheet.save(sheet_path)
        return sheet_path

    def _write_report(
        self,
        object_name: str,
        output_dir: Path,
        processed: dict[str, PreparedImageResult],
        sheet_path: Path | None,
    ) -> Path:
        report = {
            "schema_version": 1,
            "object_name": object_name,
            "created_at": datetime.now().isoformat(),
            "canvas_size": list(self.canvas_size),
            "character_height_ratio": self.character_height_ratio,
            "character_baseline_ratio": self.character_baseline_ratio,
            "weapon_fill_ratio": self.weapon_fill_ratio,
            "background_removed": self.remove_background,
            "enhancement_applied": self.apply_enhancement,
            "images": {},
            "sheet": str(sheet_path) if sheet_path else None,
            "status": "READY_FOR_REVIEW",
        }

        for label, item in processed.items():
            report["images"][label] = {
                "kind": item.kind,
                "source": str(item.source),
                "output": str(item.output),
                "original_size": list(item.original_size),
                "final_size": list(item.final_size),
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

        return report_path