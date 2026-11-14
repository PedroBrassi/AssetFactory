from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget


class ReferenceCanvas(QWidget):
    region_selected = Signal(int)
    box_changed = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pixmap = QPixmap()
        self.image_size = (1, 1)
        self.regions = []
        self.selected = -1
        self.edit_mode = False
        self.drag_start = None
        self.drag_end = None
        self.setMinimumHeight(330)
        self.setAccessibleName("Prancha e recortes de referência")

    def set_image(self, thumbnail, size):
        self.pixmap.loadFromData(thumbnail)
        self.image_size = size
        self.update()

    def clear_image(self):
        self.pixmap = QPixmap()
        self.regions = []
        self.selected = -1
        self.drag_start = None
        self.drag_end = None
        self.update()

    def image_rect(self):
        if self.pixmap.isNull():
            return QRectF()
        w, h = self.image_size
        scale = min(max(1, self.width() - 20) / w, max(1, self.height() - 20) / h)
        return QRectF((self.width() - w * scale) / 2, (self.height() - h * scale) / 2, w * scale, h * scale)

    def image_point(self, point):
        rect = self.image_rect()
        return (round(max(0, min(self.image_size[0], (point.x() - rect.x()) * self.image_size[0] / rect.width()))),
                round(max(0, min(self.image_size[1], (point.y() - rect.y()) * self.image_size[1] / rect.height()))))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#111A26"))
        if self.pixmap.isNull():
            painter.setPen(QColor("#A2B1C6"))
            painter.drawText(self.rect(), Qt.AlignCenter, "Escolha uma prancha para começar.")
            return
        rect = self.image_rect()
        painter.drawPixmap(rect, self.pixmap, QRectF(self.pixmap.rect()))
        sx, sy = rect.width() / self.image_size[0], rect.height() / self.image_size[1]
        for index, region in enumerate(self.regions):
            x1, y1, x2, y2 = region["box"]
            box = QRectF(rect.x() + x1 * sx, rect.y() + y1 * sy, (x2 - x1) * sx, (y2 - y1) * sy)
            painter.setPen(QPen(QColor("#61D6C5" if index == self.selected else "#E6AC69"), 3 if index == self.selected else 1))
            painter.drawRect(box)
            painter.fillRect(QRectF(box.x(), box.y(), 26, 22), QColor("#102725"))
            painter.drawText(QRectF(box.x(), box.y(), 26, 22), Qt.AlignCenter, str(index + 1))
        if self.drag_start is not None and self.drag_end is not None:
            x1, y1 = self.drag_start
            x2, y2 = self.drag_end
            painter.setPen(QPen(QColor("#A5F0E4"), 2, Qt.DashLine))
            painter.drawRect(QRectF(rect.x() + min(x1, x2) * sx, rect.y() + min(y1, y2) * sy,
                                    abs(x2 - x1) * sx, abs(y2 - y1) * sy))

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or self.pixmap.isNull() or not self.image_rect().contains(event.position()):
            return
        point = self.image_point(event.position())
        if self.edit_mode and self.selected >= 0:
            self.drag_start = point
            self.drag_end = point
        else:
            for index, region in enumerate(self.regions):
                x1, y1, x2, y2 = region["box"]
                if x1 <= point[0] <= x2 and y1 <= point[1] <= y2:
                    self.region_selected.emit(index)
                    break

    def mouseMoveEvent(self, event):
        if self.drag_start is not None:
            self.drag_end = self.image_point(event.position())
            self.update()

    def mouseReleaseEvent(self, event):
        if self.drag_start is None:
            return
        x1, y1 = self.drag_start
        x2, y2 = self.image_point(event.position())
        self.drag_start = None
        self.drag_end = None
        self.update()
        box = [min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)]
        if box[2] - box[0] >= 16 and box[3] - box[1] >= 16:
            self.box_changed.emit(box)
