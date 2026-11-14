from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Tuple

from PIL import Image

from rembg import remove, new_session


@dataclass
class NormalizationResult:
    front: Path
    back: Path
    left: Path
    right: Path
    all_poses: Path


class BackgroundRemover:
    def __init__(self, providers=None):
        if providers is None:
            providers = ["CPUExecutionProvider"]
        self.session = new_session("u2net", providers=providers)

    def __call__(self, image: Image.Image) -> Image.Image:
        output = remove(
            image,
            session=self.session,
            bgcolor=[255, 255, 255, 0]
        )
        return output


class ImageNormalizer:
    VIEWS = ("front", "back", "left", "right")

    def __init__(
        self,
        canvas_size: Tuple[int, int] = (1024, 1024),
        object_height_ratio: float = 0.86,
        baseline_ratio: float = 0.92,
    ):
        self.canvas_size = canvas_size
        self.object_height_ratio = object_height_ratio
        self.baseline_ratio = baseline_ratio
        self.background_remover = BackgroundRemover(
            providers=["CPUExecutionProvider"]
        )

    def normalize_asset(
        self,
        object_name: str,
        export_root: Path | str,
    ) -> NormalizationResult:
        export_root = Path(export_root)
        multiview_dir = export_root / object_name / "multiview"
        normalizada_dir = export_root / object_name / "normalizada"
        normalizada_dir.mkdir(parents=True, exist_ok=True)

        originals = {
            "front": multiview_dir / f"{object_name}_front.png",
            "back": multiview_dir / f"{object_name}_back.png",
            "left": multiview_dir / f"{object_name}_left.png",
            "right": multiview_dir / f"{object_name}_right.png",
        }

        for view, path in originals.items():
            if not path.is_file():
                raise FileNotFoundError(
                    f"Imagem da vista '{view}' nao encontrada: {path}"
                )

        removed = {}
        cropped = {}

        for view, path in originals.items():
            image = Image.open(path).convert("RGBA")
            image = self.background_remover(image)
            image = image.convert("RGBA")
            crop = self._crop_to_alpha(image)
            removed[view] = image
            cropped[view] = crop

        normalized_paths = {}

        for view in self.VIEWS:
            normalized = self._place_on_canvas(cropped[view])
            output_path = (
                normalizada_dir /
                f"{object_name}_{view}_normalizada.png"
            )

            if output_path.exists():
                print(f"[INFO] Imagem existente preservada: {output_path}")
            else:
                normalized.save(output_path)
                print(f"[OK] Imagem normalizada: {output_path}")

            normalized_paths[view] = output_path

        all_poses_path = (
            normalizada_dir /
            f"{object_name}_all_poses_normalizada.png"
        )
        if all_poses_path.exists():
            print(f"[INFO] Composicao existente preservada: {all_poses_path}")
        else:
            self._save_pose_sheet(
                front=normalized_paths["front"],
                back=normalized_paths["back"],
                left=normalized_paths["left"],
                right=normalized_paths["right"],
                output_path=all_poses_path,
            )

        return NormalizationResult(
            front=normalized_paths["front"],
            back=normalized_paths["back"],
            left=normalized_paths["left"],
            right=normalized_paths["right"],
            all_poses=all_poses_path,
        )

    def _crop_to_alpha(self, image: Image.Image) -> Image.Image:
        alpha = image.getchannel("A")
        bbox = alpha.getbbox()

        if bbox is None:
            return image

        return image.crop(bbox)

    def _place_on_canvas(self, cropped: Image.Image) -> Image.Image:
        canvas_w, canvas_h = self.canvas_size
        target_h = int(canvas_h * self.object_height_ratio)
        baseline_y = int(canvas_h * self.baseline_ratio)

        src_w, src_h = cropped.size
        if src_w <= 0 or src_h <= 0:
            raise ValueError("Imagem recortada invalida.")

        target_w = int(canvas_w * 0.90)

        scale = min(
            target_h / src_h,
            target_w / src_w,
        )

        new_w = max(1, round(src_w * scale))
        new_h = max(1, round(src_h * scale))

        resized = cropped.resize((new_w, new_h), Image.LANCZOS)

        canvas = Image.new("RGBA", (canvas_w, canvas_h), (255, 255, 255, 0))

        x = (canvas_w - new_w) // 2
        y = baseline_y - new_h

        if y < 0:
            y = 0

        canvas.alpha_composite(resized, (x, y))
        return canvas

    def _save_pose_sheet(
        self,
        front: Path,
        back: Path,
        left: Path,
        right: Path,
        output_path: Path,
    ) -> None:
        images = {
            "front": Image.open(front).convert("RGBA"),
            "back": Image.open(back).convert("RGBA"),
            "left": Image.open(left).convert("RGBA"),
            "right": Image.open(right).convert("RGBA"),
        }

        cell_w, cell_h = images["front"].size

        sheet = Image.new(
            "RGBA",
            (cell_w * 2, cell_h * 2),
            (255, 255, 255, 0)
        )

        positions = {
            "front": (0, 0),
            "back": (cell_w, 0),
            "left": (0, cell_h),
            "right": (cell_w, cell_h),
        }

        for name, img in images.items():
            sheet.alpha_composite(img, positions[name])

        sheet.save(output_path)