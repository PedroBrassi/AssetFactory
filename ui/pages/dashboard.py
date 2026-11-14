import socket
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

ROOT = Path(__file__).resolve().parents[2]

def port_available(port):
    """Verifica se existe um serviço aceitando conexões locais."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except OSError:
        return False


class DashboardPage(QWidget):
    def __init__(self):
        super().__init__()

        self.status_labels = {}
        self._setup_ui()
        self.refresh_status()

    def _create_card(self, title, description):
        card = QFrame()
        card.setObjectName("dashboardCard")

        card.setStyleSheet("""
            QFrame#dashboardCard {
                background-color: #171D27;
                border: 1px solid #2A3443;
                border-radius: 12px;
            }
        """)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        name = QLabel(title)
        name.setStyleSheet(
            "color: #F4F6FA; font-size: 17px; font-weight: 700;"
        )

        description_label = QLabel(description)
        description_label.setStyleSheet(
            "color: #91A0B3; font-size: 12px;"
        )

        status = QLabel("Verificando...")
        status.setStyleSheet(
            "color: #91A0B3; font-size: 13px; font-weight: 600;"
        )

        layout.addWidget(name)
        layout.addWidget(description_label)
        layout.addSpacing(8)
        layout.addWidget(status)

        self.status_labels[title] = status

        return card

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(22)

        header = QHBoxLayout()

        title_area = QVBoxLayout()

        title = QLabel("Visão geral")
        title.setStyleSheet(
            "color: #F4F6FA; font-size: 28px; font-weight: 700;"
        )

        subtitle = QLabel(
            "Acompanhe os serviços e o fluxo de produção de assets."
        )
        subtitle.setStyleSheet(
            "color: #91A0B3; font-size: 13px;"
        )

        title_area.addWidget(title)
        title_area.addWidget(subtitle)

        refresh_button = QPushButton("Atualizar status")
        refresh_button.setCursor(Qt.PointingHandCursor)
        refresh_button.setStyleSheet("""
            QPushButton {
                background-color: #26384B;
                color: #F4F6FA;
                border: 1px solid #38506A;
                border-radius: 7px;
                padding: 11px 17px;
            }
            QPushButton:hover {
                background-color: #344A62;
            }
        """)
        refresh_button.clicked.connect(self.refresh_status)

        header.addLayout(title_area)
        header.addStretch()
        header.addWidget(refresh_button)

        layout.addLayout(header)

        section = QLabel("AMBIENTE")
        section.setStyleSheet(
            "color: #91A0B3; font-size: 12px; font-weight: 700;"
        )
        layout.addWidget(section)

        cards = QGridLayout()
        cards.setSpacing(15)

        cards.addWidget(
            self._create_card("ComfyUI", "SDXL e FLUX.3"),
            0, 0,
        )
        cards.addWidget(
            self._create_card("Hunyuan3D", "Reconstrução 3D"),
            0, 1,
        )
        cards.addWidget(
            self._create_card("Blender", "Otimização de malhas"),
            1, 0,
        )
        cards.addWidget(
            self._create_card("Assets", "Projetos existentes"),
            1, 1,
        )

        layout.addLayout(cards)

        pipeline_title = QLabel("PIPELINE DE PRODUÇÃO")
        pipeline_title.setStyleSheet(
            "color: #91A0B3; font-size: 12px; font-weight: 700;"
        )

        layout.addWidget(pipeline_title)

        pipeline = QHBoxLayout()
        pipeline.setSpacing(10)

        stages = [
            "01  SDXL",
            "02  FLUX.3",
            "03  Normalização",
            "04  Hunyuan3D",
            "05  Blender",
        ]

        for stage in stages:
            label = QLabel(stage)
            label.setAlignment(Qt.AlignCenter)
            label.setMinimumHeight(58)
            label.setStyleSheet("""
                background-color: #1C2633;
                color: #D5DFED;
                border: 1px solid #304052;
                border-radius: 8px;
                font-size: 12px;
                font-weight: 600;
            """)
            pipeline.addWidget(label, stretch=1)

        layout.addLayout(pipeline)

        hint = QLabel(
            "O pipeline será conectado progressivamente aos serviços existentes."
        )
        hint.setStyleSheet(
            "color: #718197; font-size: 12px;"
        )
        layout.addWidget(hint)

        layout.addStretch()

    def _set_status(self, name, message, color):
        label = self.status_labels[name]
        label.setText(message)
        label.setStyleSheet(
            f"color: {color}; font-size: 13px; font-weight: 600;"
        )

    def refresh_status(self):
        if port_available(8188):
            self._set_status(
                "ComfyUI", "Porta 8188 acessível", "#65D6A0"
            )
        else:
            self._set_status(
                "ComfyUI", "Porta 8188 indisponível", "#E6AC69"
            )

        if port_available(8080):
            self._set_status(
                "Hunyuan3D", "Porta 8080 acessível", "#65D6A0"
            )
        else:
            self._set_status(
                "Hunyuan3D", "Porta 8080 indisponível", "#E6AC69"
            )

        blender_paths = [
            Path(
                "C:/Program Files/Blender Foundation/"
                "Blender 5.3/blender.exe"
            ),
            Path(
                "C:/Program Files/Blender Foundation/"
                "Blender 5.2/blender.exe"
            ),
        ]

        if any(path.is_file() for path in blender_paths):
            self._set_status(
                "Blender", "Instalado", "#65D6A0"
            )
        else:
            self._set_status(
                "Blender", "Instalação não localizada", "#E6AC69"
            )

        output_root = ROOT / "output"

        count = (
            sum(
                1
                for folder in output_root.iterdir()
                if folder.is_dir()
            )
            if output_root.exists()
            else 0
        )

        self._set_status(
            "Assets",
            f"{count} pasta(s) em output/",
            "#B9CAEA",
        )
