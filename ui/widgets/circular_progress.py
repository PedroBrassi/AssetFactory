
from PySide6.QtCore import Qt, QTimer, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QFont
from PySide6.QtWidgets import QWidget


class CircularProgress(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.setFixedSize(72, 72)

        self.state = "idle"
        self.angle = 0

        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._animate)

    def set_state(self, state):
        if state not in ("idle", "loading", "success", "error"):
            raise ValueError("Estado inválido")

        self.state = state

        if state == "loading":
            self.timer.start()
        else:
            self.timer.stop()

        self.update()

    def _animate(self):
        self.angle = (self.angle + 5) % 360
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        rect = QRectF(8, 8, 56, 56)

        # Circunferência de fundo
        painter.setPen(
            QPen(QColor("#344153"), 6, Qt.SolidLine, Qt.RoundCap)
        )
        painter.drawEllipse(rect)

        colors = {
            "idle": "#718197",
            "loading": "#E6AC69",
            "success": "#65D6A0",
            "error": "#E57373",
        }

        color = QColor(colors[self.state])

        painter.setPen(
            QPen(color, 6, Qt.SolidLine, Qt.RoundCap)
        )

        if self.state == "loading":
            # Arco giratório: progresso indeterminado
            painter.drawArc(
                rect,
                (90 - self.angle) * 16,
                -110 * 16,
            )

        elif self.state == "success":
            # Circunferência completa
            painter.drawArc(rect, 90 * 16, -360 * 16)

        elif self.state == "error":
            painter.drawArc(rect, 90 * 16, -360 * 16)

        font = QFont("Segoe UI", 10)
        font.setBold(True)

        painter.setFont(font)
        painter.setPen(color)

        labels = {
            "idle": "0%",
            "loading": "...",
            "success": "100%",
            "error": "ERRO",
        }

        painter.drawText(
            self.rect(),
            Qt.AlignCenter,
            labels[self.state],
        )

        painter.end()
