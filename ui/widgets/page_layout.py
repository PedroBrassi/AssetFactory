"""Scrolling pages and action rows that adapt to available space."""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QBoxLayout, QFrame, QScrollArea, QVBoxLayout, QWidget


def scrollable_layout(page):
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    scroll = QScrollArea(page)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    content = QWidget()
    content.setObjectName("scrollContent")
    layout = QVBoxLayout(content)
    layout.setContentsMargins(0, 0, 10, 0)
    layout.setSpacing(16)
    scroll.setWidget(content)
    outer.addWidget(scroll)
    return layout, content


class AdaptiveRow(QBoxLayout):
    def __init__(self, host, breakpoint=680):
        super().__init__(QBoxLayout.LeftToRight)
        self.host = host
        self.breakpoint = breakpoint
        self.setSpacing(12)
        host.installEventFilter(self)
        self._update_direction()

    def _update_direction(self):
        direction = QBoxLayout.TopToBottom if self.host.width() < self.breakpoint else QBoxLayout.LeftToRight
        if self.direction() != direction:
            self.setDirection(direction)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Resize, QEvent.Show):
            self._update_direction()
        return super().eventFilter(watched, event)
