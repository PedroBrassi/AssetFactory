"""Regression tests using real Qt timers/processes, without loading AI models."""
import ast
import ctypes
import os
from pathlib import Path
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(os.environ.get("ASSETFACTORY_ROOT", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT))
# Allow validation of a staged patch before installing it into the repository.
STAGE = os.environ.get("ASSETFACTORY_STAGE")
if STAGE:
    import ui
    ui.__path__.insert(0, str(Path(STAGE) / "ui"))
    import ui.widgets
    import ui.pages
    ui.widgets.__path__.insert(0, str(Path(STAGE) / "ui/widgets"))
    ui.pages.__path__.insert(0, str(Path(STAGE) / "ui/pages"))

from PySide6.QtCore import QProcess, QThread, qInstallMessageHandler
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QProgressBar, QLineEdit, QComboBox
from ui.pages.reconstruction import ReconstructionPage
from ui.widgets.comfy_control import ComfyControl
from ui.widgets.hunyuan_control import HunyuanControl

APP = QApplication.instance() or QApplication([])
WARNINGS = []
qInstallMessageHandler(lambda kind, context, text: WARNINGS.append(text))


def pump_until(condition, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        APP.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return False


def thin_ui(page):
    page.hunyuan_control = SimpleNamespace(available=True, comfy_active=False, starting=False, stopping=False)
    page.generate_button = QPushButton()
    page.elapsed_label = QLabel("Tempo: 00:00")
    page.progress_percent = QLabel()
    page.progress_status = QLabel()
    page.generation_info = QLabel()
    page.generation_progress = QProgressBar()
    page.name_input = QLineEdit("regression")
    page.quality_combo = QComboBox()
    page.quality_combo.addItem("default", (20, 256))


class SlowWorker(QThread):
    def run(self):
        self.msleep(2400)


class TimerTests(unittest.TestCase):
    def setUp(self):
        with patch.object(ReconstructionPage, "_build_ui", thin_ui):
            self.page = ReconstructionPage()

    def tearDown(self):
        if self.page.worker:
            self.page.worker.wait()
            self.page.worker = None
        self.page.ui_timer.stop()
        self.page.deleteLater()
        APP.processEvents()

    def test_timer_updates_while_worker_runs_and_freezes_on_success(self):
        self.page.worker = SlowWorker(self.page)
        self.page.begin_generation()
        self.page.worker.start()
        self.assertTrue(pump_until(lambda: self.page.elapsed_label.text() != "Tempo: 00:00", 2.2))
        self.assertTrue(self.page.worker.isRunning())
        self.assertFalse(self.page.generate_button.isEnabled())
        self.page.finish_generation()
        final = self.page.elapsed_label.text()
        self.assertTrue(pump_until(lambda: not self.page.worker.isRunning()))
        self.page._update_generate_button()
        self.assertEqual(final, self.page.elapsed_label.text())
        self.page.begin_generation()
        self.assertEqual("Tempo: 00:00", self.page.elapsed_label.text())

    def test_failure_freezes_and_hour_format(self):
        self.page.generation_active = True
        self.page.generation_clock = SimpleNamespace(isValid=lambda: True, elapsed=lambda: 3661000)
        self.page._update_elapsed_time()
        self.assertEqual("Tempo: 01:01:01", self.page.elapsed_label.text())
        with patch("ui.pages.reconstruction.QMessageBox.critical"):
            self.page.fail_generation("test failure")
        self.page.generation_clock = SimpleNamespace(isValid=lambda: True, elapsed=lambda: 9999000)
        self.page._update_elapsed_time()
        self.assertEqual("Tempo: 01:01:01", self.page.elapsed_label.text())


@unittest.skipUnless(sys.platform == "win32", "Windows process tree tests")
class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.controls = []

    def tearDown(self):
        for control in self.controls:
            control.generation_busy = False
            self.assertTrue(control.shutdown())
            self.assertEqual(QProcess.NotRunning, control.process.state())
            self.assertEqual(QProcess.NotRunning, control.stop_process.state())
            control.deleteLater()
        APP.processEvents()
        self.assertFalse(any("Destroyed while" in text for text in WARNINGS), WARNINGS)

    def make_control(self, cls):
        with patch.object(cls, "check_status"):
            control = cls()
        control.timer.stop()
        self.controls.append(control)
        return control

    def start_tree(self, control):
        # The printed child PID is the only descendant inspected by this test.
        code = "import subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); print(p.pid,flush=True); time.sleep(60)"
        control.process.start(sys.executable, ["-u", "-c", code])
        self.assertTrue(control.process.waitForStarted(3000))
        self.assertTrue(pump_until(lambda: control.last_output.strip().isdigit()))
        child_pid = int(control.last_output.strip())
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x00100000, False, child_pid)
        self.assertTrue(handle)
        return kernel, handle

    def assert_child_exited(self, kernel, handle):
        try:
            kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            self.assertEqual(0, kernel.WaitForSingleObject(handle, 3000))
        finally:
            kernel.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel.CloseHandle(handle)

    def test_shutdown_kills_owned_tree_for_both_controls(self):
        for cls in (ComfyControl, HunyuanControl):
            with self.subTest(control=cls.__name__):
                control = self.make_control(cls)
                kernel, handle = self.start_tree(control)
                control.restart_pending = True
                self.assertTrue(control.shutdown())
                self.assertFalse(control.restart_pending)
                self.assert_child_exited(kernel, handle)
                self.assertTrue(control.shutdown())

    def test_close_during_existing_stop(self):
        for cls, method in ((ComfyControl, "stop_comfyui"), (HunyuanControl, "stop_hunyuan")):
            control = self.make_control(cls)
            kernel, handle = self.start_tree(control)
            getattr(control, method)()
            self.assertTrue(control.shutdown())
            self.assert_child_exited(kernel, handle)

    def test_external_server_is_not_targeted(self):
        for cls in (ComfyControl, HunyuanControl):
            control = self.make_control(cls)
            control.available = True
            with patch.object(control.stop_process, "start") as start:
                self.assertTrue(control.shutdown())
                start.assert_not_called()

    def test_failed_stop_keeps_process_owned_and_can_retry(self):
        control = self.make_control(ComfyControl)
        control.process.start(sys.executable, ["-c", "import time; time.sleep(60)"])
        self.assertTrue(control.process.waitForStarted(3000))
        with patch("ui.widgets.server_lifecycle._wait_finished", return_value=False):
            self.assertFalse(control.shutdown())
        with patch.object(control, "check_status"):
            control.resume_status_monitor()
        self.assertFalse(control._closing)
        self.assertTrue(control.timer.isActive())
        self.assertTrue(control._owned_process_running())
        self.assertTrue(control.shutdown())

    def test_busy_generation_prevents_shutdown(self):
        control = self.make_control(HunyuanControl)
        control.generation_busy = True
        self.assertFalse(control.shutdown())
        self.assertFalse(control._closing)

    def test_restart_completes_after_both_processes(self):
        for cls, restart, start in ((ComfyControl, "restart_comfyui", "start_comfyui"), (HunyuanControl, "restart_hunyuan", "start_hunyuan")):
            control = self.make_control(cls)
            kernel, handle = self.start_tree(control)
            with patch.object(control, start) as start_mock:
                getattr(control, restart)()
                self.assertTrue(pump_until(lambda: not control.stopping and not control._owned_process_running() and control.stop_process.state() == QProcess.NotRunning))
                if cls is ComfyControl:
                    control._status_result(False)
                else:
                    control._status_result(False, False)
                self.assertTrue(pump_until(lambda: start_mock.called))
                self.assert_child_exited(kernel, handle)


class CloseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Exercise the real closeEvent body without constructing viewers or services.
        source = Path(STAGE or ROOT) / "ui/main_window.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        window = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "MainWindow")
        method = next(node for node in window.body if isinstance(node, ast.FunctionDef) and node.name == "closeEvent")
        method.decorator_list = []
        namespace = {"ReconstructionPage": ReconstructionPage, "OptimizationPage": type("OptimizationPage", (), {}), "QMessageBox": SimpleNamespace(warning=lambda *args: None)}
        exec(compile(ast.Module(body=[method], type_ignores=[]), str(source), "exec"), namespace)
        cls.close_method = staticmethod(namespace["closeEvent"])

    def test_busy_page_does_not_stop_monitors(self):
        control = SimpleNamespace(shutdown=lambda: self.fail("shutdown must not start"))
        for busy_page in ("perspectives_page", "normalization_page", "image_generation_page"):
            fake = SimpleNamespace(pages=SimpleNamespace(count=lambda: 0), perspectives_page=SimpleNamespace(is_busy=lambda: False), normalization_page=SimpleNamespace(is_busy=lambda: False), image_generation_page=SimpleNamespace(worker=None, comfy_control=control))
            if busy_page == "image_generation_page":
                fake.image_generation_page.worker = SimpleNamespace(isRunning=lambda: True)
            else:
                setattr(fake, busy_page, SimpleNamespace(is_busy=lambda: True))
            event = SimpleNamespace(ignore=unittest.mock.Mock())
            self.close_method(fake, event)
            event.ignore.assert_called_once()

    def test_failed_shutdown_resumes_monitors_and_rejects_close(self):
        control = SimpleNamespace(shutdown=lambda: False, resume_status_monitor=unittest.mock.Mock())
        fake = SimpleNamespace(pages=SimpleNamespace(count=lambda: 0), perspectives_page=SimpleNamespace(is_busy=lambda: False), normalization_page=SimpleNamespace(is_busy=lambda: False), image_generation_page=SimpleNamespace(worker=None, comfy_control=control))
        event = SimpleNamespace(ignore=unittest.mock.Mock())
        self.close_method(fake, event)
        event.ignore.assert_called_once()
        control.resume_status_monitor.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
