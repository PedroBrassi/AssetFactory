
from PySide6.QtCore import QThread, Signal

from agents.mesh_agent import MeshAgent


class MeshGenerationWorker(QThread):
    """Executa a reconstrução 3D sem bloquear a interface."""

    generation_started = Signal()
    generation_finished = Signal(dict)
    generation_failed = Signal(str)
    status_changed = Signal(str)

    def __init__(
        self,
        image_path,
        name="personagem",
        front_path=None,
        back_path=None,
        left_path=None,
        right_path=None,
        steps=20,
        octree_resolution=256,
        guidance_scale=5.0,
        parent=None,
    ):
        super().__init__(parent)

        self.image_path = image_path
        self.name = name

        self.front_path = front_path
        self.back_path = back_path
        self.left_path = left_path
        self.right_path = right_path

        self.steps = steps
        self.octree_resolution = octree_resolution
        self.guidance_scale = guidance_scale

    def run(self):
        self.generation_started.emit()

        try:
            self.status_changed.emit(
                "Conectando ao Hunyuan3D..."
            )

            agent = MeshAgent()

            self.status_changed.emit(
                f"Gerando modelo: {self.steps} passos, "
                f"resolução {self.octree_resolution}..."
            )

            report = agent.generate(
                image_path=self.image_path,
                name=self.name,
                front_path=self.front_path,
                back_path=self.back_path,
                left_path=self.left_path,
                right_path=self.right_path,
                steps=self.steps,
                octree_resolution=self.octree_resolution,
                guidance_scale=self.guidance_scale,
            )

            self.generation_finished.emit(report)

        except Exception as error:
            self.generation_failed.emit(str(error))
