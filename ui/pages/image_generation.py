import json
import re
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QWidget,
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
        layout = QVBoxLayout(self)
        layout.setSpacing(16)

        title = QLabel("Gerar imagem")
        title.setStyleSheet(
            "color: #F4F6FA; font-size: 28px; font-weight: 700;"
        )
        layout.addWidget(title)

        description = QLabel(
            "Gere, visualize e aprove referências utilizando SDXL."
        )
        description.setStyleSheet("color: #91A0B3;")
        self.comfy_control = ComfyControl()
        layout.addWidget(self.comfy_control)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText(
            "Nome do asset (ex.: guerreiro_grego)"
        )
        self.name_input.textChanged.connect(self._reset_preview)
        layout.addWidget(self.name_input)

        self.prompt_input = QTextEdit()
        self.prompt_input.setPlaceholderText(
            "Descreva o personagem ou objeto..."
        )
        self.prompt_input.setMaximumHeight(130)
        layout.addWidget(self.prompt_input)

        self.preview = QLabel("Nenhuma imagem carregada")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(280)
        self.preview.setStyleSheet("""
            background-color: #171D27;
            border: 1px solid #2A3443;
            border-radius: 12px;
            color: #91A0B3;
        """)
        layout.addWidget(self.preview, stretch=1)

        self.status = QLabel("Pronto para gerar.")
        self.status.setStyleSheet(
            "color: #91A0B3; font-size: 12px;"
        )
        layout.addWidget(self.status)

        buttons = QHBoxLayout()
        buttons.setSpacing(12)

        self.load_button = QPushButton("Carregar existente")
        self.generate_button = QPushButton("Gerar imagem")
        self.approve_button = QPushButton("Aprovar referência")

        self.approve_button.setEnabled(False)

        self.load_button.clicked.connect(self.load_existing)
        self.generate_button.clicked.connect(self.generate_image)
        self.approve_button.clicked.connect(self.approve_image)

        for button in (
            self.load_button,
            self.generate_button,
            self.approve_button,
        ):
            button.setMinimumHeight(42)
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet("""
                QPushButton {
                    background-color: #26384B;
                    color: #F4F6FA;
                    border: 1px solid #38506A;
                    border-radius: 7px;
                    padding: 10px;
                }
                QPushButton:hover {
                    background-color: #344A62;
                }
                QPushButton:disabled {
                    background-color: #1D222B;
                    color: #657184;
                    border-color: #2A3443;
                }
            """)
            buttons.addWidget(button)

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
