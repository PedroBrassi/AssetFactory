import hashlib
import re
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parent.parent
VIEWS = ("front", "back", "left", "right")


class AssetExportService:
    def __init__(self, export_root=None):
        self.export_root = (
            Path(export_root).resolve()
            if export_root else ROOT / "export"
        )

    def paths(self, name):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("Nome de objeto invalido.")

        base = self.export_root / name
        return {
            "base": base,
            "referencia": base / "referencia",
            "multiview": base / "multiview",
            "normalizada": base / "normalizada",
            "3d": base / "3d",
        }

    def create_structure(self, name):
        paths = self.paths(name)

        for key, path in paths.items():
            if key != "base":
                path.mkdir(parents=True, exist_ok=True)

        return paths

    @staticmethod
    def _sha256(path):
        digest = hashlib.sha256()
        with Path(path).open("rb") as file:
            for chunk in iter(lambda: file.read(1048576), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _copy(self, source, destination):
        source = Path(source)
        destination = Path(destination)

        if not source.is_file():
            raise FileNotFoundError(source)

        destination.parent.mkdir(parents=True, exist_ok=True)

        if destination.exists():
            if self._sha256(source) != self._sha256(destination):
                raise FileExistsError(
                    f"Arquivo existente diferente: {destination}"
                )
            return destination

        shutil.copy2(source, destination)

        if self._sha256(source) != self._sha256(destination):
            destination.unlink()
            raise RuntimeError("Falha na verificacao SHA256.")

        return destination

    def export_reference(self, name, source):
        folders = self.create_structure(name)
        return self._copy(
            source,
            folders["referencia"] / f"{name}_base.png"
        )

    @staticmethod
    def _sheet(images, destination):
        cell = 600
        header = 50
        margin = 25
        gap = 20

        width = margin * 2 + cell * 2 + gap
        height = margin * 2 + (cell + header) * 2 + gap

        sheet = Image.new(
            "RGB", (width, height), (245, 245, 245)
        )
        draw = ImageDraw.Draw(sheet)

        try:
            font = ImageFont.truetype("arial.ttf", 26)
        except OSError:
            font = ImageFont.load_default()

        positions = {
            "front": (margin, margin),
            "back": (margin + cell + gap, margin),
            "left": (margin, margin + cell + header + gap),
            "right": (
                margin + cell + gap,
                margin + cell + header + gap
            ),
        }

        for view in VIEWS:
            x, y = positions[view]

            with Image.open(images[view]) as original:
                img = original.convert("RGBA")
                img.thumbnail(
                    (cell - 20, cell - 20),
                    Image.Resampling.LANCZOS
                )

            draw.text(
                (x + 10, y + 8),
                view.upper(),
                fill=(30, 30, 30),
                font=font
            )

            paste_x = x + (cell - img.width) // 2
            paste_y = y + header + (cell - img.height) // 2

            background = Image.new(
                "RGBA", img.size, (245, 245, 245, 255)
            )
            background.alpha_composite(img)

            sheet.paste(
                background.convert("RGB"),
                (paste_x, paste_y)
            )

        if not destination.exists():
            sheet.save(destination)

        return destination

    def _export_views(self, name, sources, normalized=False):
        if set(sources) != set(VIEWS):
            raise ValueError(
                "Informe front, back, left e right."
            )

        folders = self.create_structure(name)
        category = "normalizada" if normalized else "multiview"
        suffix = "_normalizada" if normalized else ""

        destinations = {
            view: folders[category] / f"{name}_{view}{suffix}.png"
            for view in VIEWS
        }

        # Verifica conflitos antes de copiar.
        for view in VIEWS:
            source = Path(sources[view])
            target = destinations[view]

            if not source.is_file():
                raise FileNotFoundError(source)

            if target.exists():
                if self._sha256(source) != self._sha256(target):
                    raise FileExistsError(
                        f"Destino diferente: {target}"
                    )

        for view in VIEWS:
            self._copy(sources[view], destinations[view])

        sheet_name = f"{name}_all_poses{suffix}.png"
        sheet = self._sheet(
            destinations,
            folders[category] / sheet_name
        )

        return {**destinations, "all_poses": sheet}

    def export_multiview(self, name, sources):
        return self._export_views(name, sources, normalized=False)

    def export_normalized(self, name, sources):
        return self._export_views(name, sources, normalized=True)

    def export_model(self, name, source):
        folders = self.create_structure(name)
        return self._copy(
            source,
            folders["3d"] / f"{name}.glb"
        )
