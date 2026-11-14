"""Explicit approval of immutable preparation candidates."""
import json
from pathlib import Path
from services.image_preparation import VIEWS, file_hash, write_json
from services.pipeline_manager import PipelineManager


def read_report(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def report_files(path):
    report = read_report(path)
    files = {k: v["output"] for k, v in report["images"].items() if k in VIEWS}
    files["report"] = str(Path(path).resolve())
    for key in ("sheet", "comparison"):
        if report.get(key):
            files[key] = report[key]
    return files


def protected_asset(manager, name):
    state = manager.load_asset(name)
    return any(state["stages"][stage]["status"] != "pending" or state["stages"][stage].get("files")
               for stage in ("reconstruction", "optimization", "export"))


def approve_candidate(name, report_path, acknowledge_warnings=False, output_root=None):
    manager = PipelineManager(output_root)
    manager._validate_name(name)
    path = Path(report_path).resolve()
    path.relative_to(manager.asset_dir(name) / "image_prepared")
    report = read_report(path)
    if report.get("schema_version") != 2 or report.get("object_name") != name:
        raise ValueError("Prepare novamente as imagens para usar a revisão de qualidade.")
    if report.get("quality") not in ("ok", "warning") or report.get("status") != "READY_FOR_REVIEW":
        raise ValueError("A preparação tem erros que impedem a aprovação.")
    if report["quality"] == "warning" and not acknowledge_warnings:
        raise ValueError("Revise e reconheça os avisos antes de aprovar.")
    if "front" not in report["images"]:
        raise ValueError("É necessária uma vista frontal.")
    for item in report["images"].values():
        for key in ("source", "output"):
            if file_hash(item[key]) != item[key + "_sha256"]:
                raise ValueError("Uma imagem mudou após a preparação. Prepare novamente.")
    files = report_files(path)
    if not all(Path(value).is_file() for value in files.values()):
        raise ValueError("Arquivos da preparação ausentes.")
    digest = file_hash(path)
    receipt_path = path.parent / "approval.json"
    if receipt_path.exists():
        receipt = read_report(receipt_path)
        target = receipt.get("applied_to")
        if receipt.get("report_sha256") == digest and target:
            state = manager.load_asset(target)
            if state["stages"]["preparation"]["status"] == "completed" and state["stages"]["preparation"]["files"].get("report") == str(path):
                return target, files
    manager.get_or_create(name)
    target = name
    if protected_asset(manager, name):
        index = 2
        while True:
            target = f"{name}_prep_{index:02d}"
            try:
                manager.asset_dir(target).mkdir(exist_ok=False)
                break
            except FileExistsError:
                index += 1
        manager.create_asset(target)
        sources = {key: item["source"] for key, item in report["images"].items() if key in VIEWS}
        manager.update_stage(target, "image", "completed", {"front": sources["front"]})
        manager.update_stage(target, "perspectives", "completed", sources)
    write_json(receipt_path, {"schema_version": 1, "source_asset": name, "applied_to": target,
                             "report_sha256": digest, "warnings_acknowledged": bool(acknowledge_warnings)})
    manager.update_stage(target, "preparation", "completed", files)
    return target, files
