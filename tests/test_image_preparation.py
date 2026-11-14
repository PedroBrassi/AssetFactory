"""Deterministic preparation/review regressions; no servers or model downloads."""
import ast
from copy import deepcopy
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PIL import Image, ImageDraw
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from services.image_preparation import ImagePreparationService, BackgroundRemover, file_hash, write_json
from services.pipeline_manager import PipelineManager
from services.preparation_review import approve_candidate, read_report, report_files
from services.settings import DEFAULTS, ConfigurationError, load_settings
from ui.pages.normalization import NormalizationPage
from ui.workers.preparation_worker import PreparationWorker

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]


def pump_until(condition, timeout=12):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        APP.processEvents()
        if condition():
            return True
        time.sleep(.01)
    return False


def remove_black(image):
    result = image.copy()
    alpha = np.where(np.max(np.asarray(image)[:, :, :3], axis=2) > 30, 255, 0).astype("uint8")
    result.putalpha(Image.fromarray(alpha))
    return result


class PreparationFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "output"
        self.manager = PipelineManager(self.output)
        self.manager.create_asset("hero")
        self.sources = {key: self.image(key) for key in ("front", "back", "left")}

    def image(self, name, box=(25, 10, 74, 129), size=(100, 140), transparent=False):
        image = Image.new("RGBA", size, (0, 0, 0, 0 if transparent else 255))
        ImageDraw.Draw(image).rectangle(box, fill=(180, 100, 230, 255))
        path = self.root / (name + ".png")
        image.save(path)
        return path

    def prepare(self, sources=None, **kwargs):
        return ImagePreparationService(canvas_size=(160, 160), background_remover=remove_black, **kwargs).prepare_batch("hero", sources or self.sources, self.output)


class PreparationTests(PreparationFixture):
    def test_shared_scale_baseline_transparency_and_unchanged_sources(self):
        hashes = {k: file_hash(v) for k, v in self.sources.items()}
        self.sources["left"] = self.image("left", box=(35, 10, 64, 129))
        hashes["left"] = file_hash(self.sources["left"])
        result = self.prepare()
        report = read_report(result.report_path)
        self.assertEqual("ok", report["quality"])
        images = report["images"]
        self.assertEqual(1, len({v["metrics"]["scale"] for v in images.values()}))
        self.assertEqual(1, len({v["metrics"]["placement"][3] for v in images.values()}))
        for label, item in result.images.items():
            with Image.open(item.output) as image:
                self.assertEqual((160, 160), image.size)
                self.assertEqual(0, image.getpixel((0, 0))[3])
                self.assertIsNotNone(image.getbbox())
            self.assertEqual(hashes[label], file_hash(item.source))

    def test_wide_silhouette_fits_and_does_not_distort(self):
        self.sources["front"] = self.image("wide", box=(10, 10, 289, 129), size=(300, 140))
        report = read_report(self.prepare().report_path)
        for item in report["images"].values():
            x0, y0, x1, y1 = item["metrics"]["placement"]
            self.assertTrue(0 < x0 < x1 < 160)
            self.assertTrue(0 < y0 < y1 < 160)
        self.assertIn("proportion_mismatch", {c["code"] for c in report["checks"]})

    def test_uniform_guard_preserves_details_missing_from_rembg(self):
        original = Image.open(self.sources["front"]).convert("RGBA")
        service = ImagePreparationService(background_remover=lambda image: Image.new("RGBA", image.size))
        guarded, metrics = service._mask(original)
        self.assertEqual((180, 100, 230, 255), guarded.getpixel((25, 10)))
        self.assertEqual(0, guarded.getpixel((0, 0))[3])
        self.assertEqual(0, metrics["detail_loss"])

    def test_uniform_guard_removes_background_halo_retained_by_model(self):
        original = Image.open(self.sources["front"]).convert("RGBA")
        service = ImagePreparationService(background_remover=lambda image: image)
        masked, _ = service._mask(original)
        self.assertEqual(0, masked.getpixel((0, 0))[3])
        self.assertEqual(255, masked.getpixel((40, 40))[3])

    def test_existing_alpha_does_not_load_or_call_model(self):
        source = self.image("alpha", transparent=True)
        with patch("services.image_preparation.BackgroundRemover", side_effect=AssertionError("model loaded")):
            result = self.prepare({"front": source})
        self.assertEqual("existing_alpha", read_report(result.report_path)["images"]["front"]["metrics"]["method"])

    def test_empty_and_opaque_masks_block_approval(self):
        for mode in ("empty", "opaque"):
            remover = (lambda image: Image.new("RGBA", image.size)) if mode == "empty" else (lambda image: image)
            service = ImagePreparationService(canvas_size=(160, 160), background_remover=remover, preserve_uniform_details=False)
            report = service.prepare_batch("hero", self.sources, self.output).report_path
            self.assertEqual("blocked", read_report(report)["quality"])
            with self.assertRaises(ValueError):
                approve_candidate("hero", report, True, self.output)

    def test_no_automatic_model_download_if_model_is_missing(self):
        with patch("services.image_preparation.BaseSession.u2net_home", return_value=str(self.root)), patch("services.image_preparation.new_session") as session:
            with self.assertRaisesRegex(FileNotFoundError, "nenhum download"):
                BackgroundRemover()
            session.assert_not_called()

    def test_versions_and_failed_preparation_preserve_prior_candidate(self):
        first, second = self.prepare(), self.prepare()
        self.assertNotEqual(first.output_dir, second.output_dir)
        digest = file_hash(first.report_path)
        pointer = second.output_dir.parent / "review_candidate.json"
        before = pointer.read_bytes()
        with self.assertRaises(FileNotFoundError):
            self.prepare({"front": self.root / "missing.png"})
        self.assertEqual(before, pointer.read_bytes())
        self.assertEqual(digest, file_hash(first.report_path))

    def test_cancel_preserves_candidate(self):
        result = self.prepare()
        pointer = result.output_dir.parent / "review_candidate.json"
        before = pointer.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "cancelada"):
            ImagePreparationService().prepare_batch("hero", self.sources, self.output, cancelled=lambda: True)
        self.assertEqual(before, pointer.read_bytes())

    def test_warnings_need_acknowledgement_and_outputs_need_integrity(self):
        result = self.prepare({"front": self.sources["front"]})
        with self.assertRaisesRegex(ValueError, "avisos"):
            approve_candidate("hero", result.report_path, False, self.output)
        result.images["front"].output.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "mudou"):
            approve_candidate("hero", result.report_path, True, self.output)

    def test_changed_source_cannot_be_approved(self):
        result = self.prepare()
        self.sources["front"].write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "mudou"):
            approve_candidate("hero", result.report_path, True, self.output)
        self.assertEqual("pending", self.manager.load_asset("hero")["stages"]["preparation"]["status"])

    def test_accessory_is_separate_from_reconstruction_inputs(self):
        sources = dict(self.sources, accessory_01=self.image("accessory"))
        result = self.prepare(sources)
        files = report_files(result.report_path)
        self.assertNotIn("accessory_01", files)
        self.assertEqual("accessory", read_report(result.report_path)["images"]["accessory_01"]["kind"])
        name, approved = approve_candidate("hero", result.report_path, True, self.output)
        self.assertEqual("hero", name)
        self.assertNotIn("accessory_01", approved)

    def test_approval_forks_completed_asset_and_is_idempotent(self):
        model = self.root / "model.glb"
        model.write_bytes(b"model result")
        self.manager.update_stage("hero", "reconstruction", "completed", {"model": model})
        original = self.manager.manifest_path("hero").read_bytes()
        model_digest = file_hash(model)
        result = self.prepare()
        name, files = approve_candidate("hero", result.report_path, True, self.output)
        self.assertEqual("hero_prep_02", name)
        self.assertEqual(original, self.manager.manifest_path("hero").read_bytes())
        self.assertEqual(model_digest, file_hash(model))
        state = self.manager.load_asset(name)
        self.assertEqual("completed", state["stages"]["preparation"]["status"])
        self.assertEqual("pending", state["stages"]["reconstruction"]["status"])
        self.assertEqual(name, approve_candidate("hero", result.report_path, True, self.output)[0])
        page = NormalizationPage(output_root=self.output)
        self.addCleanup(page.deleteLater)
        page.set_asset(name)
        self.assertEqual(set(self.sources), set(page._collect_sources()))
        self.assertEqual(files["report"], page.prepared_files["report"])

    def test_invalid_settings_fail_early(self):
        for change in ({"height_ratio": .95}, {"canvas_width": 0}, {"baseline_ratio": 1.2}, {"width_ratio": 0}, {"auto_after_import": "yes"}):
            folder = self.root / "config"
            folder.mkdir(exist_ok=True)
            write_json(folder / "application.json", {"preparation": change})
            with self.assertRaises(ConfigurationError):
                load_settings(self.root, environ={})


class PreparationUiTests(PreparationFixture):
    def setUp(self):
        super().setUp()
        self.manager.update_stage("hero", "perspectives", "completed", self.sources)
        self.page = NormalizationPage(output_root=self.output)
        self.page.set_asset("hero")

    def tearDown(self):
        if self.page.worker:
            self.page.worker.wait(10000)
            pump_until(lambda: not self.page.is_busy())
        self.page.deleteLater()
        APP.processEvents()

    def test_worker_keeps_timer_running_and_prevents_switch_and_duplicate(self):
        class SlowService(ImagePreparationService):
            def __init__(self, **kwargs):
                super().__init__(canvas_size=(160,160), background_remover=remove_black)
            def prepare_batch(self, *args, **kwargs):
                time.sleep(.25)
                return super().prepare_batch(*args, **kwargs)
        original = PreparationWorker
        events, ticks = [], []
        self.page.stage_event.connect(lambda *args: events.append(args))
        timer = QTimer()
        timer.timeout.connect(lambda: ticks.append(1))
        timer.start(10)
        with patch("ui.pages.normalization.PreparationWorker", side_effect=lambda *a, **k: original(*a, **k, service_factory=SlowService)) as factory:
            self.page.start_preparation()
            self.assertFalse(self.page.set_asset("other"))
            self.page.start_preparation()
            self.assertTrue(pump_until(lambda: not self.page.is_busy()))
            factory.assert_called_once()
        timer.stop()
        self.assertGreater(len(ticks), 5)
        self.assertEqual(["running", "awaiting_approval"], [e[1] for e in events])
        self.assertFalse(self.page.preview_pixmap.isNull())
        self.assertTrue(self.page.approve_button.isEnabled())

    def test_ack_gate_and_async_approval_only_emits_images_after_finish(self):
        result = self.prepare({"front": self.sources["front"]})
        self.page.set_asset("hero")
        self.assertFalse(self.page.approve_button.isEnabled())
        self.page.acknowledge.setChecked(True)
        self.assertTrue(self.page.approve_button.isEnabled())
        ready = []
        self.page.images_ready.connect(lambda name, files: ready.append((name, self.page.is_busy(), files)))
        self.page.approve_preparation()
        self.page.approve_preparation()
        self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        self.assertEqual(1, len(ready))
        self.assertFalse(ready[0][1])
        self.assertEqual({"front"}, set(ready[0][2]))

    def test_reopening_does_not_start_processing_and_versions_can_be_selected(self):
        first, second = self.prepare(), self.prepare()
        with patch("ui.pages.normalization.PreparationWorker") as worker:
            self.page.set_asset("hero")
            worker.assert_not_called()
        self.assertEqual(2, self.page.versions.count())
        self.page.versions.setCurrentIndex(self.page.versions.findData(str(first.report_path)))
        self.assertEqual(str(first.report_path), self.page.prepared_files["report"])

    def test_automatic_preparation_can_be_disabled(self):
        settings = SimpleNamespace(data=deepcopy(DEFAULTS))
        with patch("ui.pages.normalization.get_settings", return_value=settings), patch.object(self.page, "start_preparation") as start:
            settings.data["preparation"]["auto_after_import"] = False
            self.page.start_automatic_preparation()
            start.assert_not_called()
            settings.data["preparation"]["auto_after_import"] = True
            self.page.start_automatic_preparation()
            start.assert_called_once()

    def test_failed_retry_keeps_previous_version_and_marks_failure(self):
        result = self.prepare()
        self.page.set_asset("hero")
        events = []
        self.page.stage_event.connect(lambda *args: events.append(args))
        class FailingService:
            def __init__(self, **kwargs):
                pass
            def prepare_batch(self, *args, **kwargs):
                raise RuntimeError("falha simulada")
        original = PreparationWorker
        with patch("ui.pages.normalization.PreparationWorker", side_effect=lambda *a, **k: original(*a, **k, service_factory=FailingService)):
            self.page.start_preparation()
            self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        self.assertEqual(str(result.report_path), self.page.prepared_files["report"])
        self.assertIn("falha simulada", self.page.status.text())
        self.assertEqual(["running", "failed"], [e[1] for e in events])

    def test_retry_does_not_emit_pipeline_changes_for_completed_asset(self):
        model = self.root / "result.glb"
        model.write_bytes(b"existing")
        self.manager.update_stage("hero", "reconstruction", "completed", {"model": model})
        before = self.manager.manifest_path("hero").read_bytes()
        events = []
        self.page.stage_event.connect(lambda *args: events.append(args))
        class LocalService(ImagePreparationService):
            def __init__(self, **kwargs):
                super().__init__(canvas_size=(160, 160), background_remover=remove_black)
        original = PreparationWorker
        with patch("ui.pages.normalization.PreparationWorker", side_effect=lambda *a, **k: original(*a, **k, service_factory=LocalService)):
            self.page.start_preparation()
            self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        self.assertEqual([], events)
        self.assertEqual(before, self.manager.manifest_path("hero").read_bytes())


class MainWindowWiringTests(unittest.TestCase):
    def method(self, name):
        tree = ast.parse((ROOT / "ui/main_window.py").read_text(encoding="utf-8-sig"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
        method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
        namespace = {"QMessageBox": SimpleNamespace(warning=Mock()), "Path": Path}
        exec(compile(ast.Module(body=[method], type_ignores=[]), name, "exec"), namespace)
        return namespace[name]

    def test_import_approval_opens_preparation_and_starts_only_preparation(self):
        page = SimpleNamespace(asset_name="hero", start_automatic_preparation=Mock())
        fake = SimpleNamespace(refresh_assets=Mock(), normalization_page=page, pages=SimpleNamespace(indexOf=lambda p: 0), navigation=SimpleNamespace(setCurrentRow=Mock()))
        self.method("_on_imported_references")(fake, "hero")
        fake.refresh_assets.assert_called_once_with(select_name="hero")
        page.start_automatic_preparation.assert_called_once()

    def test_busy_preparation_blocks_asset_change_before_mutation(self):
        fake = SimpleNamespace(asset_selector=SimpleNamespace(currentData=lambda: "new", findData=lambda name: 0, blockSignals=Mock(), setCurrentIndex=Mock()),
            active_asset_name="hero", reconstruction_page=SimpleNamespace(_generation_running=lambda: False),
            optimization_page=SimpleNamespace(_is_running=lambda: False), reference_import_page=SimpleNamespace(is_busy=lambda: False),
            normalization_page=SimpleNamespace(is_busy=lambda: True), pipeline_manager=SimpleNamespace(load_asset=Mock()))
        self.method("_on_asset_changed")(fake)
        self.assertEqual("hero", fake.active_asset_name)
        fake.pipeline_manager.load_asset.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
