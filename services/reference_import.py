"""Import reference sheets without changing originals or invoking AI servers."""
from copy import deepcopy
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import tempfile
import uuid

import numpy as np
from PIL import Image, ImageOps

from services.pipeline_manager import PipelineManager

ROOT = Path(__file__).resolve().parents[1]
ROLES = {"unassigned": "Não definido", "front": "Frente", "left": "Lateral esquerda",
         "right": "Lateral direita", "back": "Costas", "accessory": "Acessório / arma", "ignore": "Ignorar"}


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def open_sheet(path):
    with Image.open(path) as original:
        if original.width * original.height > 40_000_000:
            raise ValueError("A prancha deve ter no máximo 40 milhões de pixels.")
        if original.format not in ("PNG", "JPEG", "WEBP"):
            raise ValueError("Use uma imagem PNG, JPEG ou WebP.")
        return ImageOps.exif_transpose(original).convert("RGBA")


def thumbnail_bytes(image):
    image = image.copy()
    image.thumbnail((1600, 1000))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _runs(values, gap):
    indices = np.flatnonzero(values)
    if not len(indices):
        return []
    groups, start, last = [], int(indices[0]), int(indices[0])
    for value in indices[1:]:
        value = int(value)
        if value - last > gap + 1:
            groups.append((start, last + 1))
            start = value
        last = value
    groups.append((start, last + 1))
    return groups


def suggest_regions(image):
    """Geometric proposals from gaps/background, never semantic pose detection."""
    small = image.copy()
    small.thumbnail((1600, 1600))
    data = np.asarray(small)
    rgb = data[:, :, :3].astype(np.int16)
    border = np.concatenate((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]))
    background = np.median(border, axis=0)
    mask = (np.max(np.abs(rgb - background), axis=2) > 28) & (data[:, :, 3] > 32)
    h, w = mask.shape
    boxes = []
    rows = _runs(mask.sum(axis=1) >= max(3, int(w * .005)), max(6, int(h * .018)))
    for top, bottom in rows:
        if bottom - top < max(24, h * .06):
            continue
        columns = _runs(mask[top:bottom].sum(axis=0) >= 3, max(8, int(w * .015)))
        for left, right in columns:
            ys, xs = np.where(mask[top:bottom, left:right])
            if len(xs) < 120 or right - left < 18:
                continue
            y1, y2 = top + int(ys.min()), top + int(ys.max()) + 1
            if y2 - y1 < max(24, h * .06):
                continue
            sx, sy = image.width / w, image.height / h
            boxes.append([max(0, int((left - 6) * sx)), max(0, int((y1 - 6) * sy)),
                          min(image.width, int((right + 6) * sx)), min(image.height, int((y2 + 6) * sy))])
    if not boxes or len(boxes) > 24:
        boxes = [[0, 0, image.width, image.height]]
    regions = [{"id": i + 1, "box": box, "role": "unassigned"} for i, box in enumerate(boxes)]
    # Explicit, reviewable template for a single row with 3 views + 1 object.
    if len(rows) == 1 and len(regions) == 4:
        for region, role in zip(regions, ("front", "left", "back", "accessory")):
            region["role"] = role
    return regions


def validate_regions(regions, size, approving=False):
    if not regions or len(regions) > 24:
        raise ValueError("Defina entre 1 e 24 recortes.")
    ids, roles = set(), []
    for region in regions:
        if type(region.get("id")) is not int or region["id"] in ids:
            raise ValueError("Os identificadores dos recortes devem ser únicos.")
        ids.add(region["id"])
        box, role = region.get("box"), region.get("role")
        if role not in ROLES or not isinstance(box, (list, tuple)) or len(box) != 4 or any(type(n) is not int for n in box):
            raise ValueError("Recorte ou função inválida.")
        x1, y1, x2, y2 = box
        if not (0 <= x1 < x2 <= size[0] and 0 <= y1 < y2 <= size[1]) or min(x2 - x1, y2 - y1) < 16:
            raise ValueError("Cada recorte deve ficar dentro da imagem e ter ao menos 16 × 16 pixels.")
        roles.append(role)
    if approving:
        if "unassigned" in roles:
            raise ValueError("Defina a função de cada recorte ou marque Ignorar.")
        for role in ("front", "back", "left", "right"):
            if roles.count(role) > 1:
                raise ValueError(f"Há mais de uma vista marcada como {ROLES[role]}.")
        if "front" not in roles or "back" not in roles or not ({"left", "right"} & set(roles)):
            raise ValueError("Para continuar, confirme frente, costas e pelo menos uma lateral.")


class ReferenceImportService:
    def __init__(self, output_root=None):
        self.output_root = Path(output_root or ROOT / "output").resolve()

    def analyze(self, source):
        source = Path(source).resolve()
        image = open_sheet(source)
        return {"source": str(source), "sha256": sha256(source), "size": list(image.size),
                "regions": suggest_regions(image), "thumbnail": thumbnail_bytes(image)}

    def manifest_path(self, name):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name or ""):
            raise ValueError("Use letras sem acentos, números, hífen e sublinhado no nome.")
        return self.output_root / name / "reference_import/import.json"

    def load(self, name):
        path = self.manifest_path(name)
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema_version") != 1 or data.get("name") != name or data.get("status") not in ("pending_review", "approved"):
            raise ValueError("Manifesto de importação inválido.")
        source = (path.parent / data["source_file"]).resolve()
        if source.parent != path.parent or not source.is_file():
            raise ValueError("Cópia original da prancha ausente ou inválida.")
        return data, source

    def save(self, name, source, regions, expected_hash=None):
        destination = self.manifest_path(name).parent.parent
        if destination.exists():
            raise FileExistsError("Esse ativo já existe. Escolha outro nome para preservar seus arquivos.")
        image = open_sheet(source)
        validate_regions(regions, image.size)
        source_hash = sha256(source)
        if expected_hash and source_hash != expected_hash:
            raise ValueError("A imagem mudou desde a análise. Importe novamente.")
        self.output_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".reference_import_", dir=self.output_root) as temporary:
            stage = Path(temporary) / name
            folder = stage / "reference_import"
            folder.mkdir(parents=True)
            filename = "source" + Path(source).suffix.lower()
            shutil.copy2(source, folder / filename)
            if sha256(folder / filename) != source_hash:
                raise RuntimeError("Falha na cópia da referência.")
            manifest = {"schema_version": 1, "name": name, "status": "pending_review", "source_file": filename,
                        "source_sha256": source_hash, "size": list(image.size), "regions": deepcopy(regions),
                        "notes": "Sugestões geométricas; ângulos e recortes exigem confirmação visual."}
            for region in regions:
                image.crop(region["box"]).save(folder / f"region_{region['id']:03d}.png")
            (folder / "import.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
            # Windows rename refuses an existing destination; never merge assets.
            if destination.exists():
                raise FileExistsError("O ativo foi criado por outra operação. Escolha outro nome.")
            stage.rename(destination)
        manager = PipelineManager(self.output_root)
        manager.update_stage(name, "image", "awaiting_approval", files={"reference_sheet": destination / "reference_import" / filename,
                                                                        "import_manifest": self.manifest_path(name)})
        return str(self.manifest_path(name))

    def approve(self, name, regions):
        data, source = self.load(name)
        if data["status"] == "approved":
            raise ValueError("Esta importação já foi aprovada.")
        if sha256(source) != data["source_sha256"]:
            raise ValueError("A cópia da referência foi alterada. A aprovação foi interrompida.")
        image = open_sheet(source)
        validate_regions(regions, image.size, approving=True)
        approved = source.parent / "approved"
        if approved.exists():
            raise FileExistsError("Já há recortes de uma aprovação anterior. Os arquivos foram preservados.")
        approved.mkdir()
        characters, accessories = {}, {}
        for region in regions:
            role = region["role"]
            if role == "ignore":
                continue
            key = f"accessory_{len(accessories) + 1:02d}" if role == "accessory" else role
            path = approved / f"{key}.png"
            image.crop(region["box"]).save(path)
            (accessories if role == "accessory" else characters)[key] = path.name
        data.update(status="approved", regions=deepcopy(regions), characters=characters, accessories=accessories)
        manifest = self.manifest_path(name)
        temporary = manifest.with_name("import." + uuid.uuid4().hex + ".tmp")
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        temporary.replace(manifest)
        files = {key: str(approved / value) for key, value in characters.items()}
        manager = PipelineManager(self.output_root)
        manager.update_stage(name, "image", "completed", files={"reference": files["front"], "import_manifest": str(manifest)})
        manager.update_stage(name, "perspectives", "completed", files=files)
        return files

    def update_draft(self, name, regions):
        data, source = self.load(name)
        if data["status"] != "pending_review":
            raise ValueError("Uma importação aprovada não pode ser alterada.")
        if sha256(source) != data["source_sha256"]:
            raise ValueError("A cópia original foi alterada.")
        image = open_sheet(source)
        validate_regions(regions, image.size)
        for region in regions:
            image.crop(region["box"]).save(source.parent / f"region_{region['id']:03d}.png")
        data["regions"] = deepcopy(regions)
        manifest = self.manifest_path(name)
        temporary = manifest.with_name("import." + uuid.uuid4().hex + ".tmp")
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        temporary.replace(manifest)
        return str(manifest)


def imported_sources(name, output_root=None):
    service = ReferenceImportService(output_root)
    manifest = service.manifest_path(name)
    if not manifest.is_file():
        return None
    data, source = service.load(name)
    if data["status"] != "approved":
        raise ValueError("Revise e aprove os recortes na página Importar referência.")
    validate_regions(data["regions"], data["size"], approving=True)
    files = {}
    for key, filename in data["characters"].items():
        if key not in ("front", "back", "left", "right"):
            raise ValueError("Vista importada inválida.")
        path = (source.parent / "approved" / filename).resolve()
        if path.parent != source.parent / "approved" or not path.is_file():
            raise ValueError("Recorte aprovado ausente ou inválido.")
        files[key] = path
    if not {"front", "back"}.issubset(files) or not ({"left", "right"} & set(files)):
        raise ValueError("As vistas importadas obrigatórias estão incompletas.")
    return files
