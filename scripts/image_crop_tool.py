
import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt, QRect, QPoint
from PySide6.QtGui import QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QWidget, QMainWindow,
    QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QComboBox, QScrollArea, QMessageBox
)


class ImageCanvas(QWidget):
    def __init__(self, image_path):
        super().__init__()

        self.image_path = Path(image_path).resolve()
        self.pixmap = QPixmap(str(self.image_path))

        if self.pixmap.isNull():
            raise ValueError("Não foi possível abrir a imagem.")

        self.setFixedSize(self.pixmap.size())

        self.start = None
        self.end = None
        self.selection = None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.start = event.position().toPoint()
            self.end = self.start
            self.selection = None
            self.update()

    def mouseMoveEvent(self, event):
        if self.start is not None:
            self.end = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event):
        if (
            event.button() == Qt.LeftButton
            and self.start is not None
        ):
            self.end = event.position().toPoint()

            rect = QRect(
                self.start, self.end
            ).normalized()

            image_rect = QRect(
                QPoint(0, 0),
                self.pixmap.size()
            )

            self.selection = rect.intersected(image_rect)
            self.start = None
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.pixmap)

        rect = self.selection

        if self.start is not None:
            rect = QRect(
                self.start, self.end
            ).normalized()

        if rect is not None:
            painter.setPen(
                QPen(Qt.green, 3)
            )
            painter.drawRect(rect)

        painter.end()

    def crop(self):
        if (
            self.selection is None
            or self.selection.width() < 10
            or self.selection.height() < 10
        ):
            raise ValueError(
                "Selecione uma região válida na imagem."
            )

        rect = self.selection

        with Image.open(self.image_path) as image:
            image.load()
            return image.crop((
                rect.left(),
                rect.top(),
                rect.right() + 1,
                rect.bottom() + 1,
            ))


class CropTool(QMainWindow):
    LABELS = {
        "Vista frontal": "front",
        "Vista lateral": "side",
        "Vista traseira": "back",
        "Vista adicional": "additional",
        "Arma": "weapon",
    }

    def __init__(self, source, output):
        super().__init__()

        self.output = Path(output).resolve()
        self.canvas = ImageCanvas(source)

        self.setWindowTitle(
            "AssetFactory - Preparação de imagens"
        )
        self.resize(1200, 800)

        container = QWidget()
        layout = QVBoxLayout(container)

        instructions = QLabel(
            "Arraste o mouse sobre a imagem para "
            "selecionar uma vista ou acessório."
        )
        layout.addWidget(instructions)

        scroll = QScrollArea()
        scroll.setWidget(self.canvas)
        scroll.setWidgetResizable(False)
        layout.addWidget(scroll)

        controls = QHBoxLayout()

        self.choice = QComboBox()

        for label, name in self.LABELS.items():
            self.choice.addItem(label, name)

        save_button = QPushButton(
            "Salvar região selecionada"
        )
        save_button.clicked.connect(self.save_crop)

        controls.addWidget(self.choice)
        controls.addWidget(save_button)

        layout.addLayout(controls)
        self.setCentralWidget(container)

    def save_crop(self):
        try:
            crop = self.canvas.crop()
            name = self.choice.currentData()

            self.output.mkdir(
                parents=True,
                exist_ok=True,
            )

            # Evita sobrescrever resultados anteriores.
            counter = 1

            while True:
                suffix = "" if counter == 1 else f"_{counter:03d}"
                destination = (
                    self.output / f"{name}{suffix}.png"
                )

                if not destination.exists():
                    break

                counter += 1

            crop.save(destination, "PNG")

            QMessageBox.information(
                self,
                "Recorte salvo",
                f"Arquivo:\n{destination}\n\n"
                f"Dimensões: {crop.width} × {crop.height}",
            )

        except Exception as error:
            QMessageBox.warning(
                self,
                "Não foi possível recortar",
                str(error),
            )


def main():
    if len(sys.argv) != 3:
        print(
            "Uso: python -m scripts.image_crop_tool "
            "<imagem> <pasta_destino>"
        )
        return 1

    app = QApplication(sys.argv)

    window = CropTool(
        sys.argv[1],
        sys.argv[2],
    )

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
