
import uuid

from PySide6.QtCore import QThread, Signal

from agents.image_agent import ImageAgent


class ImageGenerationWorker(QThread):
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, name, prompt, parent=None):
        super().__init__(parent)
        self.name = name
        self.prompt = prompt

    def run(self):
        try:
            agent = ImageAgent()

            seed = agent.settings.image["seed"]

            path = agent.generate(
                name=self.name,
                prompt=self.prompt,
                seed=seed,
            )

            self.completed.emit(str(path))

        except Exception as error:
            self.failed.emit(str(error))
