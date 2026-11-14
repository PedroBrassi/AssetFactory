
import argparse
import json
from datetime import datetime
from pathlib import Path

from PIL import (
    Image,
    ImageDraw,
    ImageFilter,
    ImageChops,
)
from PIL.ImageQt import ImageQt

from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import (
    QColor,
    QPen,
    QBrush,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsView,
    QGraphicsScene,
    QGraphicsPolygonItem,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
    QPushButton,
    QLabel,
    QMessageBox,
)


ROOT = Path(__file__).resolve().parents[1]


def create_checker(image):
    width, height = image.size

    checker = Image.new(
        "RGBA",
        (width, height),
        (210, 210, 210, 255),
    )

    draw = ImageDraw.Draw(checker)
    tile = 40

    for y in range(0, height, tile):
        for x in range(0, width, tile):
            if (x // tile + y // tile) % 2:
                draw.rectangle(
                    (
                        x,
                        y,
                        min(x + tile - 1, width - 1),
                        min(y + tile - 1, height - 1),
                    ),
                    fill=(115, 115, 115, 255),
                )

    checker.alpha_composite(image)

    return checker.convert("RGB")


class MaskView(QGraphicsView):
    def __init__(self, parent_editor):
        super().__init__()

        self.editor = parent_editor
        self.scene_obj = QGraphicsScene(self)
        self.setScene(self.scene_obj)

        self.setRenderHints(
            self.renderHints()
        )

        self.setDragMode(
            QGraphicsView.DragMode.NoDrag
        )

        self.setTransformationAnchor(
            QGraphicsView.ViewportAnchor.AnchorUnderMouse
        )

        self.setResizeAnchor(
            QGraphicsView.ViewportAnchor.AnchorViewCenter
        )

        self.first_display = True

    def refresh(self):
        self.scene_obj.clear()

        preview = create_checker(
            self.editor.working
        )

        qt_image = ImageQt(preview)

        pixmap = QPixmap.fromImage(qt_image)

        self.scene_obj.addPixmap(pixmap)
        self.scene_obj.setSceneRect(
            0,
            0,
            preview.width,
            preview.height,
        )

        points = self.editor.points

        if points:
            polygon = QPolygonF(
                [
                    QPointF(x, y)
                    for x, y in points
                ]
            )

            item = QGraphicsPolygonItem(
                polygon
            )

            pen = QPen(
                QColor(255, 60, 60),
                3,
            )

            pen.setCosmetic(True)

            item.setPen(pen)
            item.setBrush(
                QBrush(QColor(255, 60, 60, 45))
            )

            self.scene_obj.addItem(item)

            for x, y in points:
                dot = self.scene_obj.addEllipse(
                    x - 4,
                    y - 4,
                    8,
                    8,
                    QPen(QColor(255, 255, 255)),
                    QBrush(QColor(255, 30, 30)),
                )

                dot.setZValue(10)

        if self.first_display:
            self.fitInView(
                self.scene_obj.sceneRect(),
                Qt.AspectRatioMode.KeepAspectRatio,
            )

            self.first_display = False

    def mousePressEvent(self, event):
        if (
            event.button()
            == Qt.MouseButton.LeftButton
        ):
            point = self.mapToScene(
                event.position().toPoint()
            )

            x = round(point.x())
            y = round(point.y())

            if (
                0 <= x < self.editor.working.width
                and 0 <= y < self.editor.working.height
            ):
                self.editor.points.append(
                    (x, y)
                )

                self.refresh()
                self.editor.update_status()

            return

        super().mousePressEvent(event)

    def wheelEvent(self, event):
        factor = (
            1.15
            if event.angleDelta().y() > 0
            else 1 / 1.15
        )

        current_scale = self.transform().m11()
        proposed = current_scale * factor

        if 0.1 <= proposed <= 8:
            self.scale(factor, factor)


class MaskEditor(QWidget):
    def __init__(self, source, asset):
        super().__init__()

        self.source = Path(source).resolve()
        self.asset = asset

        if not self.source.is_file():
            raise FileNotFoundError(self.source)

        with Image.open(self.source) as image:
            self.original = image.convert("RGBA")
            self.original.load()

        self.working = self.original.copy()

        alpha_min, alpha_max = (
            self.working.getchannel("A").getextrema()
        )

        if alpha_min == alpha_max == 255:
            raise ValueError(
                "Imagem totalmente opaca. "
                "Utilize primeiro o módulo de remoção de fundo."
            )

        self.points = []
        self.history = []

        self.setWindowTitle(
            "AssetFactory | Refinamento de máscara"
        )

        self.resize(1100, 850)

        self.view = MaskView(self)

        self.status = QLabel()
        self.status.setWordWrap(True)

        instructions = QLabel(
            "Clique ao redor da área que deseja tornar "
            "transparente. Use o scroll para aplicar zoom. "
            "Selecione pelo menos 3 pontos e clique em "
            "'Remover região'."
        )

        instructions.setWordWrap(True)

        self.apply_button = QPushButton(
            "Remover região"
        )

        self.apply_button.clicked.connect(
            self.apply_polygon
        )

        self.cancel_button = QPushButton(
            "Limpar seleção"
        )

        self.cancel_button.clicked.connect(
            self.clear_selection
        )

        self.undo_button = QPushButton(
            "Desfazer última remoção"
        )

        self.undo_button.clicked.connect(
            self.undo
        )

        self.save_button = QPushButton(
            "Salvar resultado"
        )

        self.save_button.clicked.connect(
            self.save
        )

        buttons = QHBoxLayout()

        buttons.addWidget(self.apply_button)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.undo_button)
        buttons.addWidget(self.save_button)

        layout = QVBoxLayout(self)

        layout.addWidget(instructions)
        layout.addWidget(self.view)
        layout.addWidget(self.status)
        layout.addLayout(buttons)

        self.view.refresh()
        self.update_status()

    def update_status(self):
        self.status.setText(
            f"Arquivo: {self.source.name} | "
            f"Pontos selecionados: {len(self.points)} | "
            f"Remoções aplicadas: {len(self.history)}"
        )

    def clear_selection(self):
        self.points.clear()
        self.view.refresh()
        self.update_status()

    def apply_polygon(self):
        if len(self.points) < 3:
            QMessageBox.warning(
                self,
                "Seleção insuficiente",
                "Selecione pelo menos três pontos.",
            )
            return

        self.history.append(
            self.working.copy()
        )

        mask = Image.new(
            "L",
            self.working.size,
            0,
        )

        draw = ImageDraw.Draw(mask)

        draw.polygon(
            self.points,
            fill=255,
        )

        # Suavização leve na borda do recorte.
        mask = mask.filter(
            ImageFilter.GaussianBlur(1.0)
        )

        alpha = self.working.getchannel("A")

        new_alpha = ImageChops.multiply(
            alpha,
            ImageChops.invert(mask),
        )

        self.working.putalpha(new_alpha)

        self.points.clear()
        self.view.refresh()
        self.update_status()

    def undo(self):
        if self.history:
            self.working = self.history.pop()
            self.points.clear()
            self.view.refresh()
            self.update_status()

    def save(self):
        if self.points:
            QMessageBox.warning(
                self,
                "Seleção pendente",
                "Aplique ou limpe a seleção antes de salvar.",
            )
            return

        if not self.history:
            QMessageBox.warning(
                self,
                "Nenhuma edição",
                "Remova ao menos uma região antes de salvar.",
            )
            return

        run_id = datetime.now().strftime(
            "refine_%Y%m%d_%H%M%S_%f"
        )

        output_dir = (
            ROOT
            / "output"
            / self.asset
            / "image_refined"
            / run_id
        )

        output_dir.mkdir(
            parents=True,
            exist_ok=False,
        )

        label = (
            self.source.stem
            .removesuffix("_clean")
            .removesuffix("_refined")
        )

        refined_path = (
            output_dir / f"{label}_refined.png"
        )

        preview_path = (
            output_dir / f"{label}_preview.png"
        )

        report_path = (
            output_dir / "report.json"
        )

        self.working.save(refined_path)

        create_checker(
            self.working
        ).save(preview_path)

        report = {
            "asset": self.asset,
            "source": str(self.source),
            "output": str(refined_path),
            "preview": str(preview_path),
            "operations": len(self.history),
            "resolution": list(self.working.size),
            "status": "PENDING_VISUAL_APPROVAL",
        }

        report_path.write_text(
            json.dumps(
                report,
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        QMessageBox.information(
            self,
            "Resultado salvo",
            f"Imagem:\n{refined_path}\n\n"
            f"Prévia:\n{preview_path}",
        )

        print("[OK]", refined_path)
        print("[OK]", preview_path)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--source",
        required=True,
    )

    parser.add_argument(
        "--asset",
        default="afrodite",
    )

    args = parser.parse_args()

    app = QApplication([])

    editor = MaskEditor(
        source=args.source,
        asset=args.asset,
    )

    editor.show()

    app.exec()


if __name__ == "__main__":
    main()
