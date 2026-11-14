from PySide6.QtCore import QThread, Signal

from services.dependency_diagnostics import DependencyDiagnostics
from ui.workers.optimization_worker import find_blender


class DiagnosticsWorker(QThread):
    result_ready = Signal(object)

    def __init__(self, parent=None, service=None):
        super().__init__(parent)
        self.service = service if service is not None else DependencyDiagnostics(blender_finder=find_blender)

    def run(self):
        self.service.run(self.result_ready.emit, self.isInterruptionRequested)
