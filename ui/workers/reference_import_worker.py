from PySide6.QtCore import QThread, Signal
from services.reference_import import ReferenceImportService, validate_regions


class ReferenceImportWorker(QThread):
    result_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, operation, payload, parent=None, service=None):
        super().__init__(parent)
        self.operation, self.payload = operation, payload
        self.service = service or ReferenceImportService()

    def run(self):
        try:
            if self.operation == "analyze":
                result = self.service.analyze(self.payload["source"])
            elif self.operation == "load":
                data, source = self.service.load(self.payload["name"])
                result = self.service.analyze(source)
                validate_regions(data["regions"], result["size"])
                result.update(regions=data["regions"], manifest=data, name=data["name"])
            elif self.operation == "save":
                result = {"manifest": self.service.save(**self.payload)}
            elif self.operation == "approve":
                result = {"files": self.service.approve(**self.payload)}
            elif self.operation == "update":
                result = {"manifest": self.service.update_draft(**self.payload)}
            else:
                raise ValueError("Operação de importação desconhecida.")
            self.result_ready.emit(result)
        except Exception as error:
            self.failed.emit(str(error))
