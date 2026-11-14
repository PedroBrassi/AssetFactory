"""Dependency diagnostics with temporary files and simulated HTTP responses."""
import ast
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.dependency_diagnostics import (
    CheckResult, DependencyDiagnostics, SDXL_CHECKPOINT, fetch_json, validate_workflow,
)
from PySide6.QtCore import QThread, QTimer
from PySide6.QtWidgets import QApplication
from ui.pages.diagnostics import DiagnosticsPage
from ui.workers.diagnostics_worker import DiagnosticsWorker

APP = QApplication.instance() or QApplication([])


def pump_until(condition, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        APP.processEvents()
        if condition():
            return True
        time.sleep(0.005)
    return False


class DiagnosticsServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.comfy = self.root / "tools/ComfyUI/ComfyUI"
        self.hunyuan = self.root / "tools/Hunyuan3D/Hunyuan3D2_WinPortable"
        for relative in (".venv/Scripts/python.exe", "tools/ComfyUI/.venv/Scripts/python.exe",
                         "tools/ComfyUI/ComfyUI/main.py",
                         "tools/Hunyuan3D/Hunyuan3D2_WinPortable/python_standalone/python.exe",
                         "tools/Hunyuan3D/Hunyuan3D2_WinPortable/Hunyuan3D-2/gradio_app.py",
                         "tools/Hunyuan3D/Hunyuan3D2_WinPortable/Hunyuan3D-2/hy3dgen/texgen/custom_rasterizer/custom_rasterizer/__init__.py",
                         "blender.exe"):
            self.write(relative, b"fixture")
        self.write("config/image_generation.json", json.dumps({"server_url": "http://127.0.0.1:8188"}).encode())
        for filename in ("preview_api.json", "turnaround_edit_api.json"):
            self.write("workflows/" + filename, (ROOT / "workflows" / filename).read_bytes())
        self.nodes = {}
        for filename in ("preview_api.json", "turnaround_edit_api.json"):
            for node in json.loads((self.root / "workflows" / filename).read_text(encoding="utf-8-sig")).values():
                info = self.nodes.setdefault(node["class_type"], {"input": {"required": {}}})
                for key in ("ckpt_name", "unet_name", "clip_name", "vae_name"):
                    value = node["inputs"].get(key)
                    if isinstance(value, str):
                        options = info["input"]["required"].setdefault(key, [[], {}])[0]
                        options.append(value)
        params = ("image", "mv_image_front", "mv_image_back", "mv_image_left", "mv_image_right",
                  "caption", "steps", "guidance_scale", "seed", "octree_resolution", "check_box_rembg",
                  "num_chunks", "randomize_seed")
        self.api = {"named_endpoints": {"/generation_all": {
            "parameters": [{"parameter_name": name} for name in params], "returns": [{}] * 5,
        }}}
        self.fetch = Mock(side_effect=lambda url: self.nodes if url.endswith("/object_info")
                          else self.api if url.endswith("/info") else {"devices": []})
        self.service = DependencyDiagnostics(self.root, fetch=self.fetch, blender_finder=lambda: self.root / "blender.exe")

    def write(self, relative, data):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def results(self):
        return {r.name: r for r in self.service.checks()}

    def test_available_apis_and_real_workflows(self):
        results = self.results()
        for name in ("Blender", "ComfyUI — API", "Hunyuan3D-2mv — API", "Modelo SDXL da prévia",
                     "Workflow turnaround_edit_api.json", "Workflow turnaround_edit_api.json — nós"):
            self.assertEqual("ok", results[name].status, results[name])
        self.assertEqual(3, self.fetch.call_count)

    def test_offline_service_is_warning_and_local_models_are_checked(self):
        self.fetch.side_effect = TimeoutError("offline")
        self.write("tools/ComfyUI/ComfyUI/models/checkpoints/" + SDXL_CHECKPOINT, b"weights")
        results = self.results()
        self.assertEqual("warning", results["ComfyUI — API"].status)
        self.assertEqual("ok", results["Modelo SDXL da prévia"].status)
        self.assertEqual("warning", results["Workflow turnaround_edit_api.json — nós"].status)
        flux = next(r for name, r in results.items() if name.endswith("flux3-image-klein-int8-convrot.safetensors"))
        self.assertEqual("error", flux.status)
        optional = next(r for name, r in results.items() if "prompt_upsampler" in name)
        self.assertEqual("warning", optional.status)

    def test_empty_weights_are_not_accepted(self):
        self.fetch.side_effect = OSError("offline")
        self.write("tools/ComfyUI/ComfyUI/models/checkpoints/" + SDXL_CHECKPOINT, b"")
        self.assertEqual("error", self.results()["Modelo SDXL da prévia"].status)

    def test_extra_model_paths_resolve_relative_base_and_multiple_directories(self):
        self.fetch.side_effect = OSError("offline")
        self.write("tools/ComfyUI/ComfyUI/extra_model_paths.yaml",
                   b"local:\n  base_path: ../../../models\n  checkpoints: |\n    missing\n    shared\n")
        self.write("models/shared/" + SDXL_CHECKPOINT, b"weights")
        results = self.results()
        self.assertEqual("ok", results["ComfyUI — caminhos de modelos"].status)
        self.assertEqual("ok", results["Modelo SDXL da prévia"].status)

    def test_invalid_extra_paths_are_warning_instead_of_false_missing_model_error(self):
        self.fetch.side_effect = OSError("offline")
        self.write("tools/ComfyUI/ComfyUI/extra_model_paths.yaml", b"wrong: [1, 2]")
        results = self.results()
        self.assertEqual("warning", results["ComfyUI — caminhos de modelos"].status)
        self.assertEqual("warning", results["Modelo SDXL da prévia"].status)

    def test_server_model_options_override_local_files(self):
        self.write("tools/ComfyUI/ComfyUI/models/checkpoints/" + SDXL_CHECKPOINT, b"weights")
        self.nodes["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0].clear()
        self.assertEqual("error", self.results()["Modelo SDXL da prévia"].status)

    def test_missing_installations_and_blender(self):
        (self.comfy / "main.py").unlink()
        self.service.blender_finder = Mock(side_effect=FileNotFoundError("Blender ausente"))
        results = self.results()
        self.assertEqual("error", results["ComfyUI — instalação"].status)
        self.assertEqual("error", results["Blender"].status)
        self.assertEqual("ok", results["Hunyuan3D-2mv — API"].status)

    def test_missing_package_is_actionable(self):
        with patch("services.dependency_diagnostics.util.find_spec", return_value=None):
            results = self.results()
        self.assertEqual("error", results["PySide6"].status)
        self.assertEqual("error", results["gradio_client"].status)

    def test_invalid_config_skips_comfy_requests_but_keeps_other_checks(self):
        self.write("config/image_generation.json", b"not json")
        results = self.results()
        self.assertEqual("error", results["Configuração ComfyUI"].status)
        self.assertEqual("ok", results["Hunyuan3D-2mv — API"].status)
        self.assertEqual(1, self.fetch.call_count)

    def test_wrong_api_and_missing_workflow_nodes(self):
        self.api = {"named_endpoints": {}}
        del self.nodes["ReferenceMultiLatent"]
        results = self.results()
        self.assertEqual("error", results["Hunyuan3D-2mv — API"].status)
        self.assertIn("ReferenceMultiLatent", results["Workflow turnaround_edit_api.json — nós"].detail)
        self.assertEqual("error", results["Workflow turnaround_edit_api.json — nós"].status)

    def test_hunyuan_checks_five_returns_and_multiview_parameters(self):
        endpoint = self.api["named_endpoints"]["/generation_all"]
        endpoint["returns"] = []
        self.assertEqual("error", self.results()["Hunyuan3D-2mv — API"].status)
        endpoint["returns"] = [{}] * 5
        endpoint["parameters"] = []
        self.assertEqual("error", self.results()["Hunyuan3D-2mv — API"].status)

    def test_invalid_workflow_does_not_skip_other_workflow(self):
        self.write("workflows/preview_api.json", b"[]")
        results = self.results()
        self.assertEqual("error", results["Workflow preview_api.json"].status)
        self.assertEqual("ok", results["Workflow turnaround_edit_api.json"].status)

    def test_flux_service_contract_is_checked(self):
        path = self.root / "workflows/turnaround_edit_api.json"
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        data["28"]["class_type"] = "WrongNode"
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual("error", self.results()["Workflow turnaround_edit_api.json"].status)

    def test_read_only_and_never_starts_processes(self):
        self.write("output/existing.glb", b"do not change")
        self.write("models/existing.safetensors", b"do not change")
        before = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        with patch("subprocess.Popen", side_effect=AssertionError("must not launch")):
            self.results()
        after = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_cancellation_prevents_network_checks(self):
        results = []
        self.service.run(results.append, cancelled=lambda: True)
        self.fetch.assert_not_called()
        self.assertEqual([], results)

    def test_broken_graph_and_bom(self):
        with self.assertRaises(ValueError):
            validate_workflow({"1": {"class_type": "Test", "inputs": {"image": ["missing", 0]}}})
        self.write("workflows/preview_api.json", b"\xef\xbb\xbf" + (self.root / "workflows/preview_api.json").read_bytes().lstrip(b"\xef\xbb\xbf"))
        self.assertEqual("ok", self.results()["Workflow preview_api.json"].status)

    def test_http_uses_only_get_with_timeout_and_rejects_oversized_response(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b'{"devices": []}'
        with patch("services.dependency_diagnostics.urlopen", return_value=response) as opening:
            self.assertEqual({"devices": []}, fetch_json("http://127.0.0.1:8188/system_stats"))
            opening.assert_called_once_with("http://127.0.0.1:8188/system_stats", timeout=1.5)
        response.read.return_value = b"x" * (4 * 1024 * 1024 + 1)
        with patch("services.dependency_diagnostics.urlopen", return_value=response):
            with self.assertRaises(ValueError):
                fetch_json("http://127.0.0.1:8188/system_stats")


class SlowService:
    def run(self, emit, cancelled):
        for _ in range(80):
            if cancelled():
                return
            QThread.msleep(5)
        emit(CheckResult("Simulado", "ok", "Concluído"))


class DiagnosticsUiTests(unittest.TestCase):
    def setUp(self):
        self.factory = Mock(side_effect=lambda parent: DiagnosticsWorker(parent, SlowService()))
        self.page = DiagnosticsPage(worker_factory=self.factory)

    def tearDown(self):
        if self.page.is_busy():
            self.page.cancel_checks()
            self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        self.page.close()
        self.page.deleteLater()
        APP.processEvents()

    def test_timer_keeps_running_and_duplicate_runs_are_blocked(self):
        ticks = []
        timer = QTimer()
        timer.timeout.connect(lambda: ticks.append(1))
        timer.start(5)
        self.page.start_checks()
        self.page.start_checks()
        self.assertEqual(1, self.factory.call_count)
        self.assertFalse(self.page.refresh_button.isEnabled())
        self.assertTrue(pump_until(lambda: len(ticks) >= 5))
        self.assertTrue(self.page.is_busy())
        self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        timer.stop()
        self.assertEqual(1, self.page.table.rowCount())
        self.assertTrue(self.page.refresh_button.isEnabled())
        self.assertIn("concluída", self.page.status_label.text())

    def test_first_show_starts_once_and_refresh_clears_previous_results(self):
        self.page.show()
        self.assertTrue(pump_until(lambda: self.factory.called))
        self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        self.page.hide()
        self.page.show()
        APP.processEvents()
        self.assertEqual(1, self.factory.call_count)
        self.page.start_checks()
        self.assertEqual(0, self.page.table.rowCount())
        self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        self.assertEqual(1, self.page.table.rowCount())

    def test_close_requests_cancellation_without_destroying_running_thread(self):
        self.page.start_checks()
        event = SimpleNamespace(ignore=Mock())
        self.page.closeEvent(event)
        event.ignore.assert_called_once()
        self.assertTrue(pump_until(lambda: not self.page.is_busy()))
        self.assertIn("cancelada", self.page.status_label.text())

    def test_main_window_close_waits_for_diagnostics_before_stopping_servers(self):
        tree = ast.parse((ROOT / "ui/main_window.py").read_text(encoding="utf-8"))
        window = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
        method = next(n for n in window.body if isinstance(n, ast.FunctionDef) and n.name == "closeEvent")
        namespace = {"ReconstructionPage": type("ReconstructionPage", (), {}),
                     "OptimizationPage": type("OptimizationPage", (), {})}
        exec(compile(ast.Module(body=[method], type_ignores=[]), "closeEvent", "exec"), namespace)
        fake = SimpleNamespace(pages=SimpleNamespace(count=lambda: 0),
                               perspectives_page=SimpleNamespace(is_busy=lambda: False),
                               normalization_page=SimpleNamespace(is_busy=lambda: False),
                               image_generation_page=SimpleNamespace(worker=None), diagnostics_page=self.page)
        self.page.start_checks()
        event = SimpleNamespace(ignore=Mock())
        namespace["closeEvent"](fake, event)
        event.ignore.assert_called_once()
        self.assertTrue(self.page.worker.isInterruptionRequested())


if __name__ == "__main__":
    unittest.main(verbosity=2)
