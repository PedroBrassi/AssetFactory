from PySide6.QtCore import QThread, Signal
from services.image_preparation import ImagePreparationService
from services.preparation_review import approve_candidate, report_files
from services.settings import get_settings


class PreparationWorker(QThread):
    completed = Signal(dict)
    failed = Signal(str)
    progress = Signal(int, str)

    def __init__(self, name, sources, parent=None, output_root=None, service_factory=None):
        super().__init__(parent)
        self.name, self.sources = name, dict(sources)
        self.output_root = output_root
        self.service_factory = service_factory or ImagePreparationService

    def run(self):
        try:
            config = get_settings().data["preparation"]
            service = self.service_factory(canvas_size=(config["canvas_width"], config["canvas_height"]),
                character_height_ratio=config["height_ratio"], character_baseline_ratio=config["baseline_ratio"],
                character_width_ratio=config["width_ratio"], weapon_fill_ratio=config["accessory_ratio"],
                preserve_uniform_details=config["preserve_uniform_details"], apply_enhancement=config["apply_enhancement"])
            result = service.prepare_batch(self.name, self.sources, output_root=self.output_root,
                progress=self.progress.emit, cancelled=self.isInterruptionRequested)
            self.completed.emit(report_files(result.report_path))
        except Exception as error:
            self.failed.emit(str(error))


class PreparationApprovalWorker(QThread):
    completed = Signal(str, dict)
    failed = Signal(str)

    def __init__(self, name, report, acknowledged, parent=None, output_root=None):
        super().__init__(parent)
        self.name, self.report, self.acknowledged, self.output_root = name, report, acknowledged, output_root

    def run(self):
        try:
            name, files = approve_candidate(self.name, self.report, self.acknowledged, self.output_root)
            self.completed.emit(name, files)
        except Exception as error:
            self.failed.emit(str(error))
