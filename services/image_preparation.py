"""Versioned preparation of reference views; never starts external servers."""
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import uuid

import numpy as np
from PIL import Image, ImageDraw, ImageOps, ImageEnhance
from scipy import ndimage
from rembg import remove, new_session
from rembg.sessions.base import BaseSession

ROOT = Path(__file__).resolve().parents[1]
VIEWS = {"front", "back", "left", "right", "side"}


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path, data):
    path = Path(path)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


@dataclass
class PreparedImageResult:
    label: str
    source: Path
    output: Path
    original_size: tuple
    final_size: tuple
    kind: str
    metrics: dict = field(default_factory=dict)


@dataclass
class PreparedBatchResult:
    object_name: str
    output_dir: Path
    images: dict
    report_path: Path
    sheet_path: Path | None
    comparison_path: Path | None = None


class BackgroundRemover:
    def __init__(self, providers=None):
        model = Path(BaseSession.u2net_home()) / "u2net.onnx"
        if not model.is_file():
            raise FileNotFoundError(f"Modelo local U2-Net ausente: {model}. Instale o modelo antes de preparar imagens; nenhum download foi iniciado.")
        # The custom session loads the same U2-Net locally without pooch downloads.
        self.session = new_session("u2net_custom", model_path=str(model), providers=providers or ["CPUExecutionProvider"])

    def __call__(self, image):
        return remove(image, session=self.session).convert("RGBA")


def visible_box(image):
    return image.getchannel("A").point(lambda value: 255 if value >= 16 else 0).getbbox()


def preview(image, size=(460, 460)):
    yy, xx = np.indices((size[1], size[0]))
    gray = np.where((xx // 16 + yy // 16) % 2, 60, 78).astype("uint8")
    board = Image.fromarray(np.dstack((gray, gray, gray, np.full_like(gray, 255))), "RGBA")
    fit = ImageOps.contain(image, size, Image.Resampling.LANCZOS)
    board.alpha_composite(fit, ((size[0] - fit.width) // 2, (size[1] - fit.height) // 2))
    return board.convert("RGB")


class ImagePreparationService:
    CHARACTER_KEYS = VIEWS

    def __init__(self, canvas_size=(1536, 1536), character_height_ratio=.86,
                 character_baseline_ratio=.92, weapon_fill_ratio=.82,
                 remove_background=True, apply_enhancement=False,
                 character_width_ratio=.88, preserve_uniform_details=True,
                 background_remover=None):
        if len(canvas_size) != 2 or any(type(n) is not int or not 64 <= n <= 8192 for n in canvas_size):
            raise ValueError("Dimensões de preparação inválidas.")
        if not 0 < character_height_ratio < character_baseline_ratio < 1:
            raise ValueError("Altura e linha dos pés inválidas.")
        if not 0 < character_width_ratio < 1 or not 0 < weapon_fill_ratio < 1:
            raise ValueError("Margens de preparação inválidas.")
        self.canvas_size = tuple(canvas_size)
        self.character_height_ratio = character_height_ratio
        self.character_baseline_ratio = character_baseline_ratio
        self.character_width_ratio = character_width_ratio
        self.weapon_fill_ratio = weapon_fill_ratio
        self.remove_background = remove_background
        self.apply_enhancement = apply_enhancement
        self.preserve_uniform_details = preserve_uniform_details
        self.background_remover = background_remover

    def _mask(self, original):
        rgba = np.asarray(original)
        rgb = rgba[:, :, :3].astype(float)
        border = np.concatenate((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]))
        background = np.median(border, axis=0)
        uniform = float(np.percentile(np.linalg.norm(border - background, axis=1), 90)) <= 24
        distance = np.linalg.norm(rgb - background, axis=2)
        confident = (distance > 48) & (rgba[:, :, 3] > 128)
        if np.any(rgba[:, :, 3] < 250):
            alpha, method = rgba[:, :, 3].copy(), "existing_alpha"
        elif self.remove_background:
            if self.background_remover is None:
                self.background_remover = BackgroundRemover()
            removed = self.background_remover(original)
            if removed.size != original.size:
                raise ValueError("A remoção de fundo retornou dimensões diferentes.")
            alpha = np.asarray(removed.convert("RGBA"))[:, :, 3].copy()
            method = "rembg"
            if uniform and self.preserve_uniform_details:
                # Preserve contrasting flames, chains and thin edges on uniform backgrounds.
                tonal = (np.clip((distance - 12) / 24, 0, 1) * 255).astype("uint8")
                # Suppress retained background-colored halos while keeping dark edges
                # supported by the segmentation and contrasting thin details.
                supported = (alpha * np.clip(distance / 12, 0, 1)).astype("uint8")
                alpha = np.maximum(supported, tonal)
                method = "rembg_with_uniform_detail_guard"
        else:
            alpha, method = rgba[:, :, 3].copy(), "unchanged"
        alpha = np.minimum(alpha, rgba[:, :, 3])
        alpha[alpha < 8] = 0
        result = rgba.copy()
        result[:, :, 3] = alpha
        loss = float(np.mean(alpha[confident] < 128)) if confident.any() else 0
        return Image.fromarray(result, "RGBA"), {"method": method, "uniform_background": bool(uniform), "detail_loss": loss}

    def _place(self, image, scale, character):
        size = tuple(max(1, round(n * scale)) for n in image.size)
        x = (self.canvas_size[0] - size[0]) // 2
        y = round(self.canvas_size[1] * self.character_baseline_ratio) - size[1] if character else (self.canvas_size[1] - size[1]) // 2
        if x < 0 or y < 0 or x + size[0] > self.canvas_size[0] or y + size[1] > self.canvas_size[1]:
            raise ValueError("A silhueta ultrapassou a área de preparação.")
        canvas = Image.new("RGBA", self.canvas_size)
        canvas.alpha_composite(image.resize(size, Image.Resampling.LANCZOS), (x, y))
        return canvas, [x, y, x + size[0], y + size[1]]

    def prepare_batch(self, object_name, sources, output_root=None, progress=None, cancelled=None):
        if not isinstance(object_name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", object_name) or not sources:
            raise ValueError("Nome de ativo ou imagens inválidos.")
        def notify(value, message):
            if cancelled and cancelled():
                raise RuntimeError("Preparação cancelada.")
            if progress:
                progress(value, message)
        loaded, checks = {}, []
        def check(level, code, label, message):
            checks.append(dict(level=level, code=code, view=label, message=message))
        for index, (label, source) in enumerate(sources.items()):
            if not re.fullmatch(r"[A-Za-z0-9_-]+", label):
                raise ValueError("Nome de vista inválido.")
            notify(round(index / len(sources) * 65), f"Removendo fundo: {label}")
            source = Path(source).resolve()
            digest = file_hash(source)
            with Image.open(source) as image:
                if image.width * image.height > 40_000_000:
                    raise ValueError("Imagem grande demais para preparação.")
                original = ImageOps.exif_transpose(image).convert("RGBA")
            masked, metrics = self._mask(original)
            loaded[label] = (source, digest, original, masked, visible_box(masked), metrics)
        boxes = [v[4] for k, v in loaded.items() if k in VIEWS and v[4]]
        scale = min(self.canvas_size[1] * self.character_height_ratio / max(b[3] - b[1] for b in boxes),
                    self.canvas_size[0] * self.character_width_ratio / max(b[2] - b[0] for b in boxes)) if boxes else 1
        if len(boxes) < 3:
            check("warning", "few_views", None, "Menos de três vistas: confira se há informação suficiente para reconstruir.")
        if boxes and max(b[3]-b[1] for b in boxes) / min(b[3]-b[1] for b in boxes) > 1.12:
            check("warning", "height_mismatch", None, "As alturas das vistas diferem; confira a escala da referência.")
        if all(key in loaded and loaded[key][4] for key in ("front", "back")):
            aspects = [(loaded[key][4][2]-loaded[key][4][0]) / (loaded[key][4][3]-loaded[key][4][1]) for key in ("front", "back")]
            if max(aspects) / min(aspects) > 1.25:
                check("warning", "proportion_mismatch", None, "Frente e costas têm proporções diferentes; confira os recortes e as poses.")
        output_root = Path(output_root or ROOT / "output").resolve()
        output_dir = output_root / object_name / "image_prepared" / ("prep_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f_") + uuid.uuid4().hex[:6])
        output_dir.mkdir(parents=True, exist_ok=False)
        processed, records = {}, {}
        comparison = Image.new("RGB", (960, 510 * len(loaded)), (22, 28, 36))
        draw = ImageDraw.Draw(comparison)
        for index, (label, (source, digest, original, masked, box, metrics)) in enumerate(loaded.items()):
            notify(65 + round(index / len(loaded) * 30), f"Alinhando e verificando: {label}")
            character = label in VIEWS
            if box is None:
                check("error", "empty_foreground", label, "Nenhuma silhueta visível após remover o fundo.")
                after = Image.new("RGBA", self.canvas_size)
                before, placement, local_scale = original, None, 0
            else:
                width, height = box[2]-box[0], box[3]-box[1]
                local_scale = scale if character else min(self.canvas_size[0]/width, self.canvas_size[1]/height) * self.weapon_fill_ratio
                crop = masked.crop(box)
                if self.apply_enhancement:
                    crop = ImageEnhance.Sharpness(crop).enhance(1.1)
                after, placement = self._place(crop, local_scale, character)
                before, _ = self._place(original.crop(box), local_scale, character)
                if box[0] <= 2 or box[1] <= 2 or box[2] >= original.width-2 or box[3] >= original.height-2:
                    check("warning", "source_edge", label, "A silhueta chega à borda do recorte; confira cabeça, mãos e pés.")
                if local_scale > 3:
                    check("warning", "upscale", label, "Ampliação superior a 3x; a referência pode ter poucos detalhes.")
                if np.mean(np.asarray(masked)[:, :, 3] >= 250) > .98:
                    check("error", "opaque_background", label, "O fundo permanece opaco; prepare novamente com remoção de fundo.")
                if metrics["detail_loss"] > .01:
                    check("warning", "detail_loss", label, "Possível perda de detalhes em relação à imagem original.")
                if not metrics["uniform_background"] and metrics["method"] == "rembg":
                    check("warning", "complex_background", label, "Fundo complexo: confira se a remoção preservou todos os detalhes.")
                components, count = ndimage.label(np.asarray(masked)[:, :, 3] >= 128)
                areas = np.bincount(components.ravel())[1:]
                if count > 1 and areas.max() / areas.sum() < .95:
                    check("warning", "separate_parts", label, "Há partes separadas; confira se pertencem à mesma vista.")
            output = output_dir / f"{label}.png"
            after.save(output)
            before_path, after_path = output_dir / f"{label}_before.jpg", output_dir / f"{label}_after.jpg"
            before_preview, after_preview = preview(before), preview(after)
            before_preview.save(before_path, quality=92)
            after_preview.save(after_path, quality=92)
            comparison.paste(before_preview, (10, index*510+35))
            comparison.paste(after_preview, (490, index*510+35))
            draw.text((10, index*510+10), label + " / ORIGINAL ALINHADO", fill="white")
            draw.text((490, index*510+10), "PREPARADO / TRANSPARENCIA", fill="white")
            metrics.update(scale=local_scale, placement=placement, visible_output_box=visible_box(after))
            processed[label] = PreparedImageResult(label, source, output, original.size, self.canvas_size, "character" if character else "accessory", metrics)
            records[label] = dict(kind=processed[label].kind, source=str(source), source_sha256=digest, output=str(output), output_sha256=file_hash(output),
                                  original_size=list(original.size), final_size=list(self.canvas_size), before_preview=str(before_path), after_preview=str(after_path), metrics=metrics)
        for source, digest, *_ in loaded.values():
            if file_hash(source) != digest:
                raise ValueError("Uma imagem de origem foi alterada durante a preparação.")
        comparison_path = output_dir / "comparison.jpg"
        comparison.save(comparison_path, quality=92)
        sheet = Image.new("RGB", (480 * min(2, len(records)), 500 * ((len(records)+1)//2)), (22,28,36))
        sheet_draw = ImageDraw.Draw(sheet)
        for index, (label, record) in enumerate(records.items()):
            with Image.open(record["after_preview"]) as image:
                sheet.paste(image, ((index%2)*480+10, (index//2)*500+30))
            sheet_draw.text(((index%2)*480+10, (index//2)*500+10), label, fill="white")
        sheet_path = output_dir / "all_prepared.jpg"
        sheet.save(sheet_path, quality=92)
        quality = "blocked" if any(c["level"] == "error" for c in checks) else "warning" if checks else "ok"
        report_path = output_dir / "report.json"
        write_json(report_path, dict(schema_version=2, object_name=object_name, created_at=datetime.now().isoformat(), canvas_size=self.canvas_size,
                   status="BLOCKED" if quality == "blocked" else "READY_FOR_REVIEW", quality=quality, checks=checks,
                   shared_scale=scale, baseline=round(self.canvas_size[1]*self.character_baseline_ratio), images=records,
                   sheet=str(sheet_path), comparison=str(comparison_path), enhancement_applied=self.apply_enhancement,
                   limitations="Verificações geométricas não garantem fidelidade visual. Revise cabelo, roupas, armas, efeitos e identidade antes de aprovar."))
        notify(99, "Salvando candidata para revisão")
        write_json(output_dir.parent / "review_candidate.json", {"report": str(report_path)})
        notify(100, "Preparação concluída; aguardando revisão")
        return PreparedBatchResult(object_name, output_dir, processed, report_path, sheet_path, comparison_path)
