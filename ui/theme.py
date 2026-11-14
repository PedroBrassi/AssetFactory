"""Shared visual language for the desktop studio."""
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont


STYLESHEET = """
QWidget { color: #D5DFED; font-family: "Segoe UI"; font-size: 13px; }
QMainWindow, QFrame#content, QWidget#scrollContent { background-color: #10141B; }
QFrame#sidebar { background-color: #151C26; border-right: 1px solid #283445; }
QFrame#assetToolbar { background-color: #171F2B; border: 1px solid #2A3749; border-radius: 12px; }
QFrame#panelCard { background-color: #171F2B; border: 1px solid #2A3749; border-radius: 12px; }
QLabel { background: transparent; }
QLabel#logo { color: #F4F6FA; font-size: 21px; font-weight: 800; letter-spacing: 1px; }
QLabel#brandMark { background-color: #61D6C5; color: #102725; border-radius: 10px; font-size: 18px; font-weight: 800; }
QLabel#subtitle, QLabel#eyebrow { color: #8799B2; font-size: 11px; font-weight: 600; letter-spacing: 1px; }
QLabel#sidebarHint { color: #8799B2; font-size: 12px; }
QLabel#pageTitle { color: #F4F6FA; font-size: 28px; font-weight: 700; }
QLabel#pageDescription { color: #A2B1C6; font-size: 13px; }
QLabel#sectionTitle { color: #A2B1C6; font-size: 11px; font-weight: 700; letter-spacing: 1px; }
QLabel#imagePreview { background-color: #131C28; border: 1px dashed #3A4C63; border-radius: 12px; color: #A2B1C6; padding: 12px; }
QListWidget#navigation { background: transparent; border: none; outline: none; padding: 0; }
QListWidget#navigation::item { color: #AAB9CF; padding: 13px 10px; margin: 3px 0; border: 1px solid transparent; border-radius: 8px; }
QListWidget#navigation::item:hover { background-color: #202D3D; color: #F4F6FA; }
QListWidget#navigation::item:selected { color: #A5F0E4; background-color: #193A3D; border: 1px solid #2C6666; }
QPushButton { background-color: #253449; color: #E5EDF7; border: 1px solid #3A4D66; border-radius: 7px; padding: 8px 12px; min-height: 18px; font-weight: 600; }
QPushButton:hover { background-color: #31465F; border-color: #6B89AB; }
QPushButton:pressed { background-color: #1B293A; }
QPushButton:focus { border: 1px solid #82E6D7; }
QPushButton:checked { color: #A5F0E4; background-color: #193A3D; border-color: #61D6C5; }
QPushButton[role="primary"] { background-color: #61D6C5; border-color: #61D6C5; color: #102725; }
QPushButton[role="primary"]:hover { background-color: #8CE8DB; border-color: #8CE8DB; }
QPushButton[role="approve"] { background-color: #244B40; color: #ADEDD0; border-color: #44866E; }
QPushButton[role="approve"]:hover { background-color: #316450; }
QPushButton[role="danger"] { background-color: #39242E; color: #F5B2BF; border-color: #724354; }
QPushButton[role="danger"]:hover { background-color: #54303D; }
QPushButton:disabled, QPushButton[role]:disabled { background-color: #1C2532; color: #75849A; border-color: #2C3A4D; }
QPushButton#workflowStep { text-align: left; background-color: #171F2B; border-color: #2A3749; border-radius: 10px; padding: 16px; font-weight: 500; }
QPushButton#workflowStep:hover { background-color: #20363E; border-color: #4D9A97; }
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox { color: #E5EDF7; background-color: #111A26; border: 1px solid #3A4C63; border-radius: 7px; padding: 8px 10px; selection-background-color: #306B6A; selection-color: #FFFFFF; }
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border-color: #61D6C5; }
QLineEdit:disabled, QTextEdit:disabled, QComboBox:disabled { color: #75849A; border-color: #293648; }
QLineEdit:read-only { background-color: #182231; color: #AAB9CF; }
QComboBox { padding-right: 26px; min-height: 18px; }
QComboBox::drop-down { width: 24px; border: none; }
QComboBox::down-arrow { image: url("@CHEVRON@"); width: 12px; height: 8px; }
QComboBox QAbstractItemView { background-color: #1B293A; color: #E5EDF7; selection-background-color: #306B6A; border: 1px solid #3A4C63; padding: 4px; outline: none; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 9px; margin: 2px; }
QScrollBar::handle:vertical { background: #40546D; border-radius: 3px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #65839F; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 9px; }
QScrollBar::handle:horizontal { background: #40546D; border-radius: 3px; min-width: 30px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
QProgressBar { background-color: #243448; border: none; border-radius: 5px; min-height: 10px; color: #D5DFED; text-align: center; }
QProgressBar::chunk { background-color: #61D6C5; border-radius: 5px; }
QTableWidget { background-color: #171F2B; alternate-background-color: #1C2837; color: #D5DFED; gridline-color: #2A3749; border: 1px solid #2A3749; border-radius: 8px; selection-background-color: #264D53; }
QHeaderView::section { background-color: #222F40; color: #C4D3E6; padding: 10px; border: none; border-bottom: 1px solid #3A4C63; font-weight: 600; }
QToolTip { background-color: #243448; color: #F4F6FA; border: 1px solid #536C88; padding: 6px; }
QMessageBox, QFileDialog { background-color: #171F2B; }
"""


def apply_theme(window):
    window.setFont(QFont("Segoe UI", 10))
    chevron = Path(__file__).resolve().parent / "widgets/chevron-down.svg"
    window.setStyleSheet(STYLESHEET.replace("@CHEVRON@", chevron.as_posix()))


def action(button, role="primary", tooltip=None):
    button.setProperty("role", role)
    button.setCursor(Qt.PointingHandCursor)
    if tooltip:
        button.setToolTip(tooltip)
    button.style().unpolish(button)
    button.style().polish(button)
