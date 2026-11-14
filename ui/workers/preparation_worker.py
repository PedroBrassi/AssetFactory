
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from services.image_preparation import ImagePreparationService


class PreparationWorker(QThread):
    completed = Signal(dict)
    failed = Signal(str)

    def __init__(self, name, sources, parent=None):
        super().__init__(parent)
        self.name = name
        self.sources = dict(sources)

    def run(self):
        try:
            service = ImagePreparationService(
                canvas_size=(1536, 1536),
                remove_background=True,
                apply_enhancement=True,
            )

            result = service.prepare_batch(
                object_name=self.name,
                sources=self.sources,
            )

            files = {
                label: str(item.output)
                for label, item in result.images.items()
            }

            files["report"] = str(result.report_path)

            if result.sheet_path:
                files["sheet"] = str(result.sheet_path)

            self.completed.emit(files)

        except Exception as error:
            self.failed.emit(str(error))
