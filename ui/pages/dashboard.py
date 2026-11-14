from services.settings import get_settings, find_blender
from urllib.parse import urlsplit
import socket
from pathlib import Path

from PySide6.QtCore import Qt, Signal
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

def port_available(port, host="127.0.0.1"):
    """Verifica se existe um serviço aceitando conexões locais."""
    try:
        with socket.create_connection((host, port), timeout=0.3):
            return True
    except OSError:
        return False


from ui.theme import action
from ui.widgets.page_layout import scrollable_layout


class DashboardPage(QWidget):
    navigate_requested = Signal(int)

    def __init__(self):
        super().__init__()

        self.status_labels = {}
        self._setup_ui()
        self.refresh_status()

    def _create_card(self, title, description):
        card = QFrame()
        card.setObjectName("dashboardCard")
        card.setStyleSheet("QFrame#dashboardCard {background: #171F2B; border: 1px solid #2A3749; border-radius: 12px;}")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)
        name = QLabel(title)
        name.setStyleSheet("color: #F4F6FA; font-size: 15px; font-weight: 600;")
        subtitle = QLabel(description)
        subtitle.setObjectName("pageDescription")
        subtitle.setWordWrap(True)
        status = QLabel("Verificando…")
        status.setWordWrap(True)
        self.status_labels[title] = status
        layout.addWidget(name)
        layout.addWidget(subtitle)
        layout.addWidget(status)
        return card

    def _setup_ui(self):
        layout, content = scrollable_layout(self)
        title = QLabel("Seu estúdio de assets")
        title.setObjectName("pageTitle")
        description = QLabel("Da primeira imagem ao modelo aprovado para Godot 4.")
        description.setObjectName("pageDescription")
        description.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(description)

        welcome = QFrame()
        welcome.setObjectName("welcomeCard")
        welcome.setStyleSheet("QFrame#welcomeCard {background: #193236; border: 1px solid #315C5C; border-radius: 12px;}")
        welcome_layout = QVBoxLayout(welcome)
        welcome_layout.setContentsMargins(22, 20, 22, 20)
        eyebrow = QLabel("SEU PRÓXIMO ASSET COMEÇA AQUI")
        eyebrow.setObjectName("eyebrow")
        heading = QLabel("Uma ideia. Um pipeline completo.")
        heading.setWordWrap(True)
        heading.setStyleSheet("color: #DFFBF3; font-size: 21px; font-weight: 600;")
        hint = QLabel("Importe sua prancha, crie uma referência ou selecione um projeto no topo para retomar o trabalho.")
        hint.setWordWrap(True)
        new_button = QPushButton("Criar referência  →")
        action(new_button, tooltip="Abrir a etapa de geração de imagem.")
        new_button.clicked.connect(lambda: self.navigate_requested.emit(1))
        import_button = QPushButton("Importar prancha  →")
        action(import_button, tooltip="Separar e revisar vistas de uma referência existente.")
        import_button.clicked.connect(lambda: self.navigate_requested.emit(8))
        new_button.setProperty("role", "secondary")
        welcome_layout.addWidget(eyebrow)
        welcome_layout.addWidget(heading)
        welcome_layout.addWidget(hint)
        welcome_layout.addSpacing(8)
        entry_actions = QHBoxLayout()
        entry_actions.addWidget(import_button)
        entry_actions.addWidget(new_button)
        entry_actions.addStretch()
        welcome_layout.addLayout(entry_actions)
        layout.addWidget(welcome)

        header = QHBoxLayout()
        section = QLabel("AMBIENTE LOCAL")
        section.setObjectName("sectionTitle")
        refresh = QPushButton("Atualizar status")
        refresh.clicked.connect(self.refresh_status)
        header.addWidget(section)
        header.addStretch()
        header.addWidget(refresh)
        layout.addLayout(header)
        cards = QGridLayout()
        cards.setSpacing(12)
        for index, (name, subtitle) in enumerate((
            ("ComfyUI", "Imagens e perspectivas"), ("Hunyuan3D", "Reconstrução multiview"),
            ("Blender", "Otimização e validação"), ("Assets", "Projetos na pasta output"),
        )):
            cards.addWidget(self._create_card(name, subtitle), index // 2, index % 2)
        layout.addLayout(cards)

        section = QLabel("ETAPAS DO SEU TRABALHO")
        section.setObjectName("sectionTitle")
        layout.addWidget(section)
        steps = QGridLayout()
        steps.setSpacing(10)
        for index, (title, subtitle) in enumerate((
            ("01  Gerar imagem", "Crie e aprove sua referência"),
            ("02  Perspectivas", "Revise cada ângulo do ativo"),
            ("03  Preparar imagens", "Ajuste fundo e enquadramento"),
            ("04  Reconstrução 3D", "Transforme imagens em geometria"),
            ("05  Otimizar e exportar", "Compare e prepare o GLB final"),
            ("Diagnóstico", "Confira modelos e dependências"),
        )):
            button = QPushButton(title + "\n" + subtitle)
            button.setObjectName("workflowStep")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda checked=False, page=index + 1: self.navigate_requested.emit(page))
            steps.addWidget(button, index // 2, index % 2)
        layout.addLayout(steps)
        note = QLabel("O status de porta indica disponibilidade de conexão. Abra Diagnóstico para conferir as APIs e dependências.")
        note.setWordWrap(True)
        note.setObjectName("pageDescription")
        layout.addWidget(note)
        layout.addStretch()

    def _set_status(self, name, message, color):
        label = self.status_labels[name]
        label.setText(message)
        label.setStyleSheet(
            f"color: {color}; font-size: 13px; font-weight: 600;"
        )

    def refresh_status(self):
        settings = get_settings()
        comfy = urlsplit(settings.comfy_url)
        hunyuan = urlsplit(settings.hunyuan_url)
        if port_available(comfy.port, comfy.hostname):
            self._set_status(
                "ComfyUI", f"{comfy.hostname}:{comfy.port} acessível", "#65D6A0"
            )
        else:
            self._set_status(
                "ComfyUI", f"{comfy.hostname}:{comfy.port} indisponível", "#E6AC69"
            )

        if port_available(hunyuan.port, hunyuan.hostname):
            self._set_status(
                "Hunyuan3D", f"{hunyuan.hostname}:{hunyuan.port} acessível", "#65D6A0"
            )
        else:
            self._set_status(
                "Hunyuan3D", f"{hunyuan.hostname}:{hunyuan.port} indisponível", "#E6AC69"
            )

        try:
            find_blender(settings)
            self._set_status(
                "Blender", "Instalado", "#65D6A0"
            )
        except FileNotFoundError:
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
