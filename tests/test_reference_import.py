import ast
from copy import deepcopy
from io import BytesIO
import json
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw
from PySide6.QtCore import QThread, QTimer, QPointF, Qt
from PySide6.QtWidgets import QApplication

from services.reference_import import ReferenceImportService, imported_sources, sha256, validate_regions
from services.pipeline_manager import PipelineManager
from ui.pages.reference_import import ReferenceImportPage
from ui.pages.normalization import NormalizationPage
from ui.widgets.reference_canvas import ReferenceCanvas

ROOT = Path(__file__).resolve().parents[1]
APP = QApplication.instance() or QApplication([])


def pump_until(condition, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        APP.processEvents()
        if condition():
            return True
        time.sleep(.005)
    return False


def fixture_sheet(path):
    image = Image.new("RGB", (800, 300), "black")
    draw = ImageDraw.Draw(image)
    for box, color in (([25, 20, 175, 280], "red"), ([225, 20, 305, 280], "green"),
                       ([355, 20, 505, 280], "blue"), ([600, 80, 750, 240], "gold")):
        draw.rectangle(box, fill=color)
    image.save(path)


class ReferenceImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "sheet.png"
        fixture_sheet(self.source)
        self.service = ReferenceImportService(self.root / "output")
        self.analysis = self.service.analyze(self.source)

    def save(self):
        return self.service.save("test_asset", self.source, self.analysis["regions"], self.analysis["sha256"])

    def test_single_row_proposals_are_separate_and_reviewable(self):
        self.assertEqual(4, len(self.analysis["regions"]))
        self.assertEqual(["front", "left", "back", "accessory"], [r["role"] for r in self.analysis["regions"]])
        self.assertEqual((800, 300), tuple(self.analysis["size"]))
        self.assertTrue(self.analysis["thumbnail"].startswith(b"\x89PNG"))

    def test_multiline_sheets_do_not_assign_unverified_semantic_roles(self):
        image = Image.new("RGB", (500, 400), "black")
        draw = ImageDraw.Draw(image)
        for y in (20, 220):
            for x in (20, 200):
                draw.rectangle([x, y, x + 100, y + 150], fill="white")
        image.save(self.source)
        analysis = self.service.analyze(self.source)
        self.assertEqual(4, len(analysis["regions"]))
        self.assertEqual({"unassigned"}, {r["role"] for r in analysis["regions"]})

    def test_blank_sheet_can_be_cropped_manually(self):
        Image.new("RGB", (200, 200), "white").save(self.source)
        result = self.service.analyze(self.source)
        self.assertEqual([0, 0, 200, 200], result["regions"][0]["box"])
        self.assertEqual("unassigned", result["regions"][0]["role"])

    def test_original_is_copied_exactly_and_draft_is_not_approved(self):
        before = self.source.read_bytes()
        self.save()
        data, copy = self.service.load("test_asset")
        self.assertEqual(before, copy.read_bytes())
        self.assertEqual(before, self.source.read_bytes())
        self.assertEqual("pending_review", data["status"])
        state = PipelineManager(self.service.output_root).load_asset("test_asset")
        self.assertEqual("awaiting_approval", state["stages"]["image"]["status"])
        with self.assertRaises(ValueError):
            imported_sources("test_asset", self.service.output_root)

    def test_existing_assets_and_outputs_are_never_overwritten(self):
        asset = self.service.output_root / "test_asset"
        asset.mkdir(parents=True)
        marker = asset / "raw.glb"
        marker.write_bytes(b"existing model")
        with self.assertRaises(FileExistsError):
            self.save()
        self.assertEqual(b"existing model", marker.read_bytes())

    def test_changed_source_is_rejected_before_saving(self):
        self.source.write_bytes(b"changed")
        with self.assertRaises(Exception):
            self.save()
        self.assertFalse((self.service.output_root / "test_asset").exists())

    def test_pixel_bounds_and_duplicate_character_views_are_validated(self):
        regions = deepcopy(self.analysis["regions"])
        for bad_box in ([-1, 0, 100, 100], [0, 0, 900, 100], [0, 0, 2, 2]):
            regions[0]["box"] = bad_box
            with self.assertRaises(ValueError):
                validate_regions(regions, (800, 300))
        regions = deepcopy(self.analysis["regions"])
        regions[1]["role"] = "front"
        with self.assertRaises(ValueError):
            validate_regions(regions, (800, 300), approving=True)

    def test_approval_exports_exact_character_crops_and_separates_accessory(self):
        self.save()
        files = self.service.approve("test_asset", self.analysis["regions"])
        self.assertEqual({"front", "left", "back"}, set(files))
        data, source = self.service.load("test_asset")
        self.assertEqual("approved", data["status"])
        self.assertEqual(1, len(data["accessories"]))
        with Image.open(source) as original, Image.open(files["front"]) as front:
            self.assertEqual(original.crop(self.analysis["regions"][0]["box"]).convert("RGBA").tobytes(), front.tobytes())
        self.assertEqual(set(files), set(imported_sources("test_asset", self.service.output_root)))
        state = PipelineManager(self.service.output_root).load_asset("test_asset")
        self.assertEqual("completed", state["stages"]["perspectives"]["status"])
        self.assertEqual("pending", state["stages"]["reconstruction"]["status"])

    def test_missing_or_unassigned_views_cannot_be_approved(self):
        self.save()
        regions = deepcopy(self.analysis["regions"])
        regions[1]["role"] = "unassigned"
        with self.assertRaises(ValueError):
            self.service.approve("test_asset", regions)
        self.assertFalse((self.service.manifest_path("test_asset").parent / "approved").exists())

    def test_draft_can_be_edited_and_reopened_but_approved_import_is_protected(self):
        self.save()
        regions = deepcopy(self.analysis["regions"])
        regions[0]["box"][0] += 3
        self.service.update_draft("test_asset", regions)
        data, _ = self.service.load("test_asset")
        self.assertEqual(regions, data["regions"])
        self.service.approve("test_asset", regions)
        with self.assertRaises(ValueError):
            self.service.update_draft("test_asset", regions)

    def test_tampered_source_copy_blocks_approval(self):
        self.save()
        _, source = self.service.load("test_asset")
        source.write_bytes(b"altered")
        with self.assertRaises(ValueError):
            self.service.approve("test_asset", self.analysis["regions"])

    def test_manifest_path_escape_is_rejected(self):
        self.save()
        path = self.service.manifest_path("test_asset")
        data = json.loads(path.read_text(encoding="utf-8"))
        data["source_file"] = "../../sheet.png"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.service.load("test_asset")

    def test_pipeline_preparation_gets_only_approved_character_views(self):
        self.save()
        self.service.approve("test_asset", self.analysis["regions"])
        fake = SimpleNamespace(asset_name="test_asset")
        reader = lambda name: imported_sources(name, self.service.output_root)
        with patch("ui.pages.normalization.imported_sources", side_effect=reader):
            files = NormalizationPage._collect_sources(fake)
        self.assertEqual({"front", "left", "back"}, set(files))
        self.assertNotIn("accessory_01", files)

    def test_no_servers_or_models_are_started(self):
        with patch("subprocess.Popen", side_effect=AssertionError("must not launch processes")):
            self.save()
            self.service.approve("test_asset", self.analysis["regions"])


class SlowImportService(ReferenceImportService):
    def analyze(self, source):
        QThread.msleep(150)
        return super().analyze(source)


class ReferenceImportUiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "sheet.png"
        fixture_sheet(self.source)
        self.service = SlowImportService(self.root / "output")
        self.page = ReferenceImportPage(service=self.service)

    def tearDown(self):
        self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        self.page.close()
        self.page.deleteLater()
        APP.processEvents()
        self.temp.cleanup()

    def test_async_analysis_keeps_timer_running_and_blocks_duplicate_requests(self):
        ticks = []
        timer = QTimer()
        timer.timeout.connect(lambda: ticks.append(1))
        timer.start(5)
        self.page.analyze_source(self.source)
        worker = self.page.worker
        self.page.analyze_source(self.source)
        self.assertIs(worker, self.page.worker)
        self.assertFalse(self.page.browse_button.isEnabled())
        self.assertTrue(pump_until(lambda: len(ticks) >= 3))
        self.assertTrue(self.page.is_busy())
        self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        timer.stop()
        self.assertEqual(4, self.page.table.rowCount())
        self.assertFalse(self.page.approve_button.isEnabled())

    def test_save_reopen_edit_and_approve_flow(self):
        self.page.analyze_source(self.source)
        self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        self.page.name_input.setText("test_asset")
        self.page.save_draft()
        self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        self.assertTrue(self.page.approve_button.isEnabled())
        self.page.coordinates[0].setValue(self.page.coordinates[0].value() + 1)
        self.page.save_draft()
        self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        approved = []
        self.page.references_approved.connect(approved.append)
        self.page.approve()
        self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        self.assertEqual(["test_asset"], approved)
        self.assertFalse(self.page.approve_button.isEnabled())
        self.assertFalse(self.page.table.isEnabled())

    def test_crop_coordinates_transform_correctly_when_canvas_is_resized(self):
        canvas = ReferenceCanvas()
        image = Image.new("RGB", (800, 400))
        buffer = BytesIO()
        image.save(buffer, "PNG")
        canvas.set_image(buffer.getvalue(), (800, 400))
        for width, height in ((1000, 500), (600, 350)):
            canvas.resize(width, height)
            rect = canvas.image_rect()
            self.assertEqual((400, 200), canvas.image_point(rect.center()))
            self.assertEqual((0, 0), canvas.image_point(rect.topLeft()))
        canvas.deleteLater()

    def test_invalid_role_assignment_blocks_approval(self):
        self.page.analyze_source(self.source)
        self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        self.page.name_input.setText("test_asset")
        self.page.save_draft()
        self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        combo = self.page.table.cellWidget(1, 1)
        combo.setCurrentIndex(combo.findData("front"))
        self.assertFalse(self.page.approve_button.isEnabled())

    def test_main_window_blocks_close_during_import_before_touching_servers(self):
        tree = ast.parse((ROOT / "ui/main_window.py").read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
        node = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "closeEvent")
        namespace = {"QMessageBox": SimpleNamespace(warning=Mock())}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "closeEvent", "exec"), namespace)
        fake = SimpleNamespace(pages=SimpleNamespace(count=lambda: 0),
                               perspectives_page=SimpleNamespace(is_busy=lambda: False),
                               normalization_page=SimpleNamespace(is_busy=lambda: False),
                               image_generation_page=SimpleNamespace(worker=None), reference_import_page=self.page)
        self.page.analyze_source(self.source)
        event = SimpleNamespace(ignore=Mock())
        namespace["closeEvent"](fake, event)
        event.ignore.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
