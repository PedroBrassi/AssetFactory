from services.settings import get_settings
from PySide6.QtCore import QObject, QThread, QTimer, Signal

from services.gpu_telemetry import GpuSnapshot, GpuTelemetry


class GpuWorker(QThread):
    snapshot_ready = Signal(object)

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service

    def run(self):
        try:
            snapshot = self.service.collect(self.isInterruptionRequested)
        except Exception:
            snapshot = GpuSnapshot("unavailable", notices=("Falha ao consultar a GPU.",))
        if not self.isInterruptionRequested():
            self.snapshot_ready.emit(snapshot)


class GpuMonitor(QObject):
    snapshot_ready = Signal(object)
    busy_changed = Signal(bool)

    def __init__(self, parent=None, service=None, interval_ms=None):
        super().__init__(parent)
        self.service = service if service is not None else GpuTelemetry()
        self.worker = None
        self.stopping = False
        self.timer = QTimer(self)
        self.timer.setInterval(interval_ms if interval_ms is not None else get_settings().data["gpu"]["poll_interval_ms"])
        self.timer.timeout.connect(self.refresh)

    def start(self):
        self.stopping = False
        self.timer.start()
        self.refresh()

    def refresh(self):
        if self.stopping or self.worker is not None:
            return
        self.worker = GpuWorker(self.service, self)
        self.worker.snapshot_ready.connect(self._receive_snapshot)
        self.worker.finished.connect(self._finished)
        self.busy_changed.emit(True)
        self.worker.start()

    def _receive_snapshot(self, snapshot):
        if not self.stopping:
            self.snapshot_ready.emit(snapshot)

    def _finished(self):
        self.worker.deleteLater()
        self.worker = None
        self.busy_changed.emit(False)

    def shutdown(self):
        self.stopping = True
        self.timer.stop()
        if self.worker is not None:
            self.worker.requestInterruption()
            return False
        return True
