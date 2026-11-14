
from PySide6.QtCore import QThread, Signal

from services.turnaround_session import TurnaroundSession


class TurnaroundWorker(QThread):
    completed = Signal(str, str)
    failed = Signal(str)

    def __init__(self, name, view, prompt, parent=None):
        super().__init__(parent)
        self.name = name
        self.view = view
        self.prompt = prompt

    def run(self):
        try:
            session = TurnaroundSession(self.name)

            result = session.generate_candidate(
                view=self.view,
                prompt=self.prompt,
            )

            self.completed.emit(
                self.view,
                str(result["image_path"]),
            )

        except Exception as error:
            self.failed.emit(str(error))
