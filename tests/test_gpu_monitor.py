"""GPU monitoring tests run without a GPU, AI servers or model imports."""
import ast
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.gpu_telemetry import (
    GpuDevice, GpuProcess, GpuSnapshot, GpuTelemetry, assess_gpu, identify_service,
    metric, parse_nvidia_xml,
)
from PySide6.QtCore import QThread, QTimer
from PySide6.QtWidgets import QApplication, QPushButton
from ui.pages.gpu import GpuPage, memory_text
from ui.workers.gpu_monitor import GpuMonitor

APP = QApplication.instance() or QApplication([])


def gpu_xml(uuid="GPU-a", used="2048 MiB", free="6144 MiB", process=""):
    return f'''<gpu id="pci-a"><uuid>{uuid}</uuid><product_name>Test NVIDIA</product_name>
        <fb_memory_usage><total>8192 MiB</total><used>{used}</used><free>{free}</free></fb_memory_usage>
        <utilization><gpu_util>42 %</gpu_util></utilization><processes>{process}</processes></gpu>'''


PROCESS = '''<process_info><pid>123</pid><type>C+G</type><process_name>C:\\AI\\ComfyUI\\python.exe</process_name><used_memory>N/A</used_memory></process_info>'''
XML = "<nvidia_smi_log>" + gpu_xml(process=PROCESS) + "</nvidia_smi_log>"


def snapshot(used=2048, free=6144, processes=()):
    return GpuSnapshot("ok", (GpuDevice(0, "GPU-a", "Test NVIDIA", 8192, used, free, 42),),
                       processes, captured_at=time.time())


def pump_until(condition, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        APP.processEvents()
        if condition():
            return True
        time.sleep(0.005)
    return False


class GpuTelemetryTests(unittest.TestCase):
    def service(self, metadata=None):
        runner = Mock(return_value=SimpleNamespace(returncode=0, stdout=XML, stderr=""))
        return GpuTelemetry("nvidia-smi", runner, metadata_provider=metadata or (lambda pids: [])), runner

    def test_multi_gpu_and_unknown_process_memory(self):
        devices, processes = parse_nvidia_xml("<nvidia_smi_log>" + gpu_xml(process=PROCESS) + gpu_xml("GPU-b") + "</nvidia_smi_log>")
        self.assertEqual(["GPU-a", "GPU-b"], [d.uuid for d in devices])
        self.assertEqual(25, devices[0].memory_percent)
        self.assertEqual(42, devices[1].utilization)
        self.assertIsNone(processes[0].memory_mib)
        self.assertEqual("ComfyUI", processes[0].service)

    def test_unknown_values_are_not_zero(self):
        self.assertIsNone(metric("N/A"))
        self.assertIsNone(metric("[Not Supported]"))
        self.assertEqual(1024, metric("1 GiB"))
        self.assertEqual(0, metric("0 MiB"))
        device = GpuDevice(0, "a", "GPU", None, None, None, None)
        self.assertIsNone(device.memory_percent)

    def test_invalid_xml_or_invalid_driver_response_is_rejected(self):
        for xml in ("not xml", "<other/>"):
            with self.assertRaises(Exception):
                parse_nvidia_xml(xml)

    def test_invalid_pids_are_ignored(self):
        invalid = PROCESS.replace("123", "-1")
        _, processes = parse_nvidia_xml("<nvidia_smi_log>" + gpu_xml(process=invalid) + "</nvidia_smi_log>")
        self.assertEqual((), processes)

    def test_only_known_paths_identify_servers(self):
        self.assertIsNone(identify_service(r"C:\Python\python.exe", "python train.py"))
        self.assertEqual("ComfyUI", identify_service(r"D:\AI\ComfyUI\.venv\python.exe"))
        self.assertEqual("Hunyuan3D", identify_service(r"D:\tools\Hunyuan3D\python.exe"))

    def test_gpu_processes_are_enriched_and_local_servers_are_not_assigned_a_gpu(self):
        metadata = lambda pids: [
            {"ProcessId": 123, "ExecutablePath": r"D:\ComfyUI\python.exe", "Name": "python.exe"},
            {"ProcessId": 456, "ExecutablePath": r"D:\Hunyuan3D\python.exe", "Name": "python.exe"},
            {"ProcessId": 999, "ExecutablePath": r"D:\Python\python.exe", "Name": "python.exe"},
        ]
        service, runner = self.service(metadata)
        result = service.collect()
        self.assertEqual("ok", result.status)
        self.assertEqual(2, len(result.processes))
        self.assertEqual("GPU-a", result.processes[0].gpu_uuid)
        self.assertIsNone(result.processes[1].gpu_uuid)
        self.assertEqual("Hunyuan3D", result.processes[1].service)
        args, kwargs = runner.call_args
        self.assertEqual(["nvidia-smi", "-q", "-x"], args[0])
        self.assertFalse(kwargs["shell"])
        self.assertEqual(3, kwargs["timeout"])

    def test_driver_failure_does_not_hide_active_servers(self):
        service, runner = self.service(lambda pids: [{"ProcessId": 456, "ExecutablePath": r"D:\Hunyuan3D\python.exe"}])
        runner.side_effect = subprocess.TimeoutExpired("nvidia-smi", 3)
        result = service.collect()
        self.assertEqual("unavailable", result.status)
        self.assertEqual("Hunyuan3D", result.processes[0].service)
        self.assertTrue(result.notices)

    def test_missing_driver_and_missing_gpu_are_handled(self):
        service = GpuTelemetry("", metadata_provider=lambda pids: [])
        self.assertEqual("unavailable", service.collect().status)
        service, runner = self.service()
        runner.return_value.stdout = "<nvidia_smi_log/>"
        self.assertEqual("unavailable", service.collect().status)

    def test_process_details_failure_preserves_gpu_metrics_and_driver_processes(self):
        service, _ = self.service(Mock(side_effect=PermissionError("denied")))
        result = service.collect()
        self.assertEqual("ok", result.status)
        self.assertEqual(2048, result.devices[0].used_mib)
        self.assertEqual(123, result.processes[0].pid)
        self.assertTrue(result.notices)

    def test_cancel_skips_process_metadata(self):
        metadata = Mock(return_value=[])
        service, _ = self.service(metadata)
        service.collect(cancelled=lambda: True)
        metadata.assert_not_called()

    def test_windows_metadata_query_is_read_only_and_bounded(self):
        service, runner = self.service()
        runner.return_value.stdout = '{"ProcessId":123,"Name":"python.exe"}'
        with patch("services.gpu_telemetry.os.name", "nt"), patch("services.gpu_telemetry.shutil.which", return_value="powershell.exe"):
            rows = service._process_metadata({123})
        self.assertEqual(123, rows[0]["ProcessId"])
        command = runner.call_args.args[0]
        self.assertIn("Get-CimInstance Win32_Process", command[-1])
        self.assertNotIn("Stop-Process", command[-1])
        self.assertEqual(3, runner.call_args.kwargs["timeout"])
        self.assertFalse(runner.call_args.kwargs["shell"])

    def test_same_gpu_conflict_and_server_status_fallback(self):
        processes = (GpuProcess(1, "python", "ComfyUI", "GPU-a", None, "C"),
                     GpuProcess(2, "python", "Hunyuan3D", "GPU-a", None, "C"))
        advice = assess_gpu(snapshot(processes=processes))
        self.assertEqual("warning", advice.level)
        self.assertIn("mesma GPU 0", advice.text)
        fallback = assess_gpu(snapshot(), True, True)
        self.assertEqual("warning", fallback.level)
        self.assertNotIn("mesma", fallback.text)

    def test_vram_pressure_and_normal_reading(self):
        self.assertEqual("warning", assess_gpu(snapshot(used=7500, free=692)).level)
        self.assertEqual("warning", assess_gpu(snapshot(used=6000, free=900)).level)
        self.assertEqual("ok", assess_gpu(snapshot()).level)
        self.assertEqual("unavailable", assess_gpu(GpuSnapshot("unavailable")).level)


class SlowTelemetry:
    def __init__(self):
        self.calls = 0

    def collect(self, cancelled):
        self.calls += 1
        for _ in range(40):
            if cancelled():
                break
            QThread.msleep(5)
        return snapshot()


class GpuMonitorUiTests(unittest.TestCase):
    def setUp(self):
        self.service = SlowTelemetry()
        self.monitor = GpuMonitor(service=self.service, interval_ms=5000)
        self.page = GpuPage()
        self.monitor.snapshot_ready.connect(self.page.set_snapshot)

    def tearDown(self):
        self.monitor.shutdown()
        self.assertTrue(pump_until(lambda: self.monitor.worker is None))
        self.monitor.deleteLater()
        self.page.close()
        self.page.deleteLater()
        APP.processEvents()

    def test_refresh_does_not_overlap_or_block_ui(self):
        ticks = []
        timer = QTimer()
        timer.timeout.connect(lambda: ticks.append(1))
        timer.start(5)
        self.monitor.start()
        worker = self.monitor.worker
        self.monitor.refresh()
        self.assertIs(worker, self.monitor.worker)
        self.assertTrue(pump_until(lambda: len(ticks) >= 4))
        self.assertIsNotNone(self.monitor.worker)
        self.assertTrue(pump_until(lambda: self.monitor.worker is None))
        self.assertEqual(1, self.service.calls)
        self.assertEqual("2,0 GiB / 8,0 GiB", self.page.memory_value.text())
        timer.stop()

    def test_shutdown_cancels_and_stops_future_refreshes(self):
        received = []
        self.monitor.snapshot_ready.connect(received.append)
        self.monitor.start()
        self.assertFalse(self.monitor.shutdown())
        self.assertTrue(pump_until(lambda: self.monitor.worker is None))
        self.monitor.refresh()
        self.assertIsNone(self.monitor.worker)
        self.assertFalse(self.monitor.timer.isActive())
        self.assertEqual([], received)
        self.assertTrue(self.monitor.shutdown())

    def test_failed_reading_clears_stale_metrics(self):
        self.page.set_snapshot(snapshot())
        self.assertEqual("42%", self.page.utilization_value.text())
        self.page.set_snapshot(GpuSnapshot("unavailable", notices=("Driver indisponível",)))
        self.assertEqual("—", self.page.memory_value.text())
        self.assertEqual("—", self.page.utilization_value.text())
        self.assertFalse(self.page.memory_bar.isEnabled())

    def test_gpu_selection_is_preserved_when_driver_reorders_devices(self):
        first = snapshot().devices[0]
        second = GpuDevice(1, "GPU-b", "Second GPU", 4096, 1024, 3072, None)
        self.page.set_snapshot(GpuSnapshot("ok", (first, second)))
        self.page.gpu_selector.setCurrentIndex(1)
        self.page.set_snapshot(GpuSnapshot("ok", (second, first)))
        self.assertEqual("GPU-b", self.page.gpu_selector.currentData())
        self.assertEqual("1,0 GiB / 4,0 GiB", self.page.memory_value.text())
        self.assertEqual("—", self.page.utilization_value.text())

    def test_unreported_process_memory_is_explicit(self):
        process = GpuProcess(1, "python.exe", "ComfyUI", None, None, "Servidor local")
        self.page.set_snapshot(snapshot(processes=(process,)))
        self.assertEqual("Não informada", self.page.table.item(0, 2).text())
        self.assertEqual("Não informado", self.page.table.item(0, 3).text())
        self.assertEqual("24 MiB", memory_text(24))

    def test_main_window_close_requests_monitor_shutdown_before_servers(self):
        tree = ast.parse((ROOT / "ui/main_window.py").read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
        method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "closeEvent")
        namespace = {}
        exec(compile(ast.Module(body=[method], type_ignores=[]), "closeEvent", "exec"), namespace)
        self.monitor.start()
        fake = SimpleNamespace(pages=SimpleNamespace(count=lambda: 0),
                               perspectives_page=SimpleNamespace(is_busy=lambda: False),
                               normalization_page=SimpleNamespace(is_busy=lambda: False),
                               image_generation_page=SimpleNamespace(worker=None),
                               gpu_monitor=self.monitor, statusBar=lambda: SimpleNamespace(showMessage=Mock()))
        event = SimpleNamespace(ignore=Mock())
        namespace["closeEvent"](fake, event)
        event.ignore.assert_called_once()
        self.assertTrue(self.monitor.stopping)

    def test_compact_status_uses_same_reading_and_warning(self):
        tree = ast.parse((ROOT / "ui/main_window.py").read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
        method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "_on_gpu_snapshot")
        namespace = {"memory_text": memory_text}
        exec(compile(ast.Module(body=[method], type_ignores=[]), "gpuStatus", "exec"), namespace)
        control = SimpleNamespace(available=True, starting=False)
        fake = SimpleNamespace(image_generation_page=SimpleNamespace(comfy_control=control),
                               reconstruction_page=SimpleNamespace(hunyuan_control=control),
                               gpu_page=self.page, gpu_status_button=QPushButton())
        namespace["_on_gpu_snapshot"](fake, snapshot())
        self.assertIn("Atenção", fake.gpu_status_button.text())
        self.assertIn("2,0 GiB", fake.gpu_status_button.text())
        self.assertIn("ao mesmo tempo", fake.gpu_status_button.toolTip())
        fake.gpu_status_button.deleteLater()


if __name__ == "__main__":
    unittest.main(verbosity=2)
