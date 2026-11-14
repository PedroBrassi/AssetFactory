import json
import re
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QWidget,
    QFrame,
    QSizePolicy,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTextEdit,
    QPushButton,
    QMessageBox,
)

from agents.image_agent import ROOT
from services.asset_export import AssetExportService
from services.asset_flow import _save_approval
from ui.workers.image_worker import ImageGenerationWorker
from agents.image_agent import ImageAgent
from ui.widgets.comfy_control import ComfyControl
from ui.theme import action
from ui.widgets.page_layout import AdaptiveRow, scrollable_layout

class ImageGenerationPage(QWidget):
    reference_approved = Signal(str, str)

    def __init__(self):
        super().__init__()

        self.worker = None
        self.current_path = None
        self.current_name = None
        self.current_prompt = None
        self.preview_pixmap = None
        self.generating = False

        self._setup_ui()

    def _setup_ui(self):
        layout, content = scrollable_layout(self)
        layout.setSpacing(12)
        title = QLabel("Gerar imagem")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        description = QLabel("Gere, visualize e aprove sua referência antes de criar as perspectivas.")
        description.setObjectName("pageDescription")
        description.setWordWrap(True)
        layout.addWidget(description)

        server_card = QFrame()
        server_card.setObjectName("panelCard")
        server_layout = QVBoxLayout(server_card)
        server_layout.setContentsMargins(16, 12, 16, 12)
        server_layout.setSpacing(6)
        server_title = QLabel("COMFYUI  /  GERAÇÃO SDXL")
        server_title.setObjectName("sectionTitle")
        server_layout.addWidget(server_title)
        self.comfy_control = ComfyControl()
        server_layout.addWidget(self.comfy_control)
        layout.addWidget(server_card)

        workspace = AdaptiveRow(content, breakpoint=860)
        form = QFrame()
        form.setObjectName("panelCard")
        fields = QVBoxLayout(form)
        fields.setContentsMargins(18, 16, 18, 16)
        fields.setSpacing(10)
        section = QLabel("DESCRIÇÃO DO ATIVO")
        section.setObjectName("sectionTitle")
        fields.addWidget(section)
        fields.addWidget(QLabel("Nome do ativo"))
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Ex.: guerreiro_grego")
        self.name_input.setAccessibleName("Nome do ativo")
        self.name_input.setToolTip("Use letras sem acentos, números, hífen ou sublinhado.")
        self.name_input.textChanged.connect(self._reset_preview)
        fields.addWidget(self.name_input)
        fields.addWidget(QLabel("Descreva sua referência"))
        self.prompt_input = QTextEdit()
        self.prompt_input.setPlaceholderText("Aparência, materiais, pose e estilo…")
        self.prompt_input.setAccessibleName("Descrição da referência")
        self.prompt_input.setMinimumHeight(130)
        fields.addWidget(self.prompt_input, 1)
        hint = QLabel("Confira a silhueta e os detalhes da imagem antes de aprovar.")
        hint.setObjectName("pageDescription")
        hint.setWordWrap(True)
        fields.addWidget(hint)
        workspace.addWidget(form, 1)

        self.preview = QLabel("Sua referência aparece aqui\nGere uma imagem ou carregue um resultado existente.")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(280)
        self.preview.setMinimumWidth(0)
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.preview.setObjectName("imagePreview")
        self.preview.setWordWrap(True)
        workspace.addWidget(self.preview, 2)
        layout.addLayout(workspace, 1)

        self.status = QLabel("Pronto para gerar.")
        self.status.setWordWrap(True)
        self.status.setObjectName("pageDescription")
        layout.addWidget(self.status)
        buttons = AdaptiveRow(content)
        self.load_button = QPushButton("Carregar existente")
        self.generate_button = QPushButton("Gerar imagem")
        self.approve_button = QPushButton("Aprovar referência")
        self.approve_button.setEnabled(False)
        self.load_button.clicked.connect(self.load_existing)
        self.generate_button.clicked.connect(self.generate_image)
        self.approve_button.clicked.connect(self.approve_image)
        action(self.generate_button, tooltip="Gerar uma nova imagem no ComfyUI.")
        action(self.approve_button, "approve", "Aprovar a referência e continuar para as perspectivas.")
        for button in (self.load_button, self.generate_button, self.approve_button):
            button.setMinimumHeight(40)
            buttons.addWidget(button, 1)
        layout.addLayout(buttons)

    def _asset_paths(self, name):
        folder = ROOT / "output" / name / "images"

        return {
            "folder": folder,
            "base": folder / "base.png",
            "approval": folder / "preview_approval.json",
            "session": folder / "turnaround_session.json",
            "report": folder / "image_report.json",
        }

    def _validate_name(self):
        name = self.name_input.text().strip()

        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            QMessageBox.warning(
                self,
                "Nome inválido",
                "Use apenas letras, números, - e _.",
            )
            return None

        return name

    def _reset_preview(self):
        if self.generating:
            return

        self.current_path = None
        self.current_name = None
        self.current_prompt = None
        self.preview_pixmap = None

        self.preview.setPixmap(QPixmap())
        self.preview.setText("Nenhuma imagem carregada")
        self.approve_button.setEnabled(False)

    def _show_preview(self, path):
        pixmap = QPixmap(str(path))

        if pixmap.isNull():
            raise RuntimeError(
                f"Não foi possível abrir a imagem: {path}"
            )

        self.preview_pixmap = pixmap
        self._resize_preview()

    def _resize_preview(self):
        if self.preview_pixmap is None:
            return

        size = self.preview.size()

        self.preview.setPixmap(
            self.preview_pixmap.scaled(
                size,
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._resize_preview()

    def _set_busy(self, busy):
        self.generating = busy
        self.name_input.setEnabled(not busy)
        self.prompt_input.setEnabled(not busy)
        self.load_button.setEnabled(not busy)
        self.generate_button.setEnabled(not busy)
        self.approve_button.setEnabled(
            not busy and self.current_path is not None
        )

    def load_existing(self):
        name = self._validate_name()
        if name is None:
            return

        paths = self._asset_paths(name)

        if not paths["base"].is_file():
            QMessageBox.information(
                self,
                "Imagem não encontrada",
                "Não existe base.png para este asset.",
            )
            return

        try:
            prompt = ""

            if paths["report"].is_file():
                report = json.loads(
                    paths["report"].read_text(
                        encoding="utf-8-sig"
                    )
                )
                prompt = report.get("prompt", "")

            if paths["approval"].is_file():
                approval = json.loads(
                    paths["approval"].read_text(
                        encoding="utf-8-sig"
                    )
                )
                if approval.get("approved"):
                    prompt = approval.get("prompt", prompt)

            self.current_path = paths["base"]
            self.current_name = name
            self.current_prompt = prompt

            self._show_preview(paths["base"])

            if prompt:
                self.prompt_input.setPlainText(prompt)

            already_approved = paths["approval"].is_file()

            self.approve_button.setEnabled(
                not already_approved
                and not paths["session"].exists()
                and bool(prompt)
            )

            self.status.setText(
                "Referência já aprovada."
                if already_approved
                else "Imagem existente carregada."
            )

        except Exception as error:
            QMessageBox.critical(
                self, "Erro ao carregar", str(error)
            )

    def generate_image(self):
        name = self._validate_name()
        if name is None:
            return

        prompt = self.prompt_input.toPlainText().strip()
        status = ImageAgent().diagnose()

        if status["status"] != "PASS":
            QMessageBox.warning(
                self,
                "ComfyUI indisponível",
                "O ComfyUI não está disponível.\n\n"
                "Inicie o servidor antes de gerar imagens.\n\n"
                f"Detalhes: {status.get('error', 'Erro desconhecido')}",
            )
            return

        if not prompt:
            QMessageBox.warning(
                self,
                "Descrição obrigatória",
                "Informe uma descrição para gerar a imagem.",
            )
            return

        paths = self._asset_paths(name)

        if paths["approval"].exists():
            QMessageBox.warning(
                self,
                "Referência protegida",
                "Este asset já possui uma referência aprovada.",
            )
            return

        if paths["session"].exists():
            QMessageBox.warning(
                self,
                "Sessão existente",
                "Este asset já possui uma sessão multiview.",
            )
            return

        if paths["base"].exists():
            answer = QMessageBox.question(
                self,
                "Regenerar imagem?",
                "Já existe uma imagem não aprovada.\n"
                "A nova geração substituirá base.png.\n\n"
                "Deseja continuar?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )

            if answer != QMessageBox.Yes:
                return

        self.current_path = None
        self.current_name = name
        self.current_prompt = prompt
        self.preview_pixmap = None

        self.preview.setPixmap(QPixmap())
        self.preview.setText("Gerando imagem com SDXL...")

        self._set_busy(True)
        self.status.setText(
            "Geração em andamento. Aguardando ComfyUI..."
        )

        self.worker = ImageGenerationWorker(name, prompt)
        self.worker.completed.connect(self._generation_completed)
        self.worker.failed.connect(self._generation_failed)
        self.worker.start()

    def _generation_completed(self, path):
        try:
            self.current_path = Path(path)
            self._show_preview(self.current_path)
            self.status.setText(
                "Imagem gerada. Revise antes de aprovar."
            )

        except Exception as error:
            self.current_path = None
            QMessageBox.critical(
                self,
                "Erro de visualização",
                str(error),
            )

        finally:
            self._set_busy(False)

    def _generation_failed(self, message):
        self.current_path = None
        self.preview_pixmap = None

        self.preview.setPixmap(QPixmap())
        self.preview.setText("Falha na geração.")
        self.status.setText("Erro na geração.")

        self._set_busy(False)

        QMessageBox.critical(
            self,
            "Falha no SDXL",
            message,
        )

    def approve_image(self):
        if self.current_path is None:
            return

        name = self.current_name
        prompt = self.current_prompt

        if not name or not prompt:
            QMessageBox.warning(
                self,
                "Dados incompletos",
                "É necessário conhecer o prompt da imagem.",
            )
            return

        paths = self._asset_paths(name)

        if paths["approval"].exists():
            QMessageBox.warning(
                self,
                "Já aprovado",
                "Esta referência já foi aprovada.",
            )
            return

        if paths["session"].exists():
            QMessageBox.warning(
                self,
                "Sessão existente",
                "Este asset já possui uma sessão multiview.",
            )
            return

        if self.current_path != paths["base"]:
            QMessageBox.warning(
                self,
                "Imagem inconsistente",
                "A imagem carregada não corresponde ao asset.",
            )
            return

        try:
            exporter = AssetExportService()
            destination = exporter.export_reference(
                name, self.current_path
            )

            _save_approval(name, prompt, self.current_path)

            self.reference_approved.emit(
                name,
                str(self.current_path),
            )

            self.approve_button.setEnabled(False)
            self.status.setText(
                f"Referência aprovada e exportada: {destination}"
            )

            QMessageBox.information(
                self,
                "Referência aprovada",
                "Imagem aprovada com sucesso!\n\n"
                "Agora você poderá gerar as perspectivas.",
            )

        except Exception as error:
            QMessageBox.critical(
                self,
                "Erro na aprovação",
                str(error),
            )
