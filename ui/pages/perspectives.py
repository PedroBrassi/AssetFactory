
import json
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QWidget,
    QSizePolicy,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QComboBox,
    QTextEdit,
    QPushButton,
    QMessageBox,
)

from agents.image_agent import ROOT
from services.turnaround_session import (
    TurnaroundSession,
    default_prompt,
)
from ui.workers.turnaround_worker import TurnaroundWorker
from services.reference_import import ReferenceImportService, imported_sources
from ui.theme import action
from ui.widgets.page_layout import AdaptiveRow, scrollable_layout


VIEW_NAMES = {
    "back": "Traseira",
    "left": "Esquerda",
    "right": "Direita",
}


class PerspectivesPage(QWidget):
    perspectives_ready = Signal(str, dict)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.asset_name = None
        self.session = None
        self.worker = None
        self.preview_path = None
        self.preview_pixmap = None

        self._setup_ui()

    def _setup_ui(self):
        layout, content = scrollable_layout(self)

        title = QLabel("Perspectivas")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        description = QLabel("Gere um ângulo por vez e aprove as vistas antes de preparar as imagens.")
        description.setObjectName("pageDescription")
        description.setWordWrap(True)
        layout.addWidget(description)

        self.asset_label = QLabel(
            "Selecione um ativo para começar."
        )
        layout.addWidget(self.asset_label)

        self.view_combo = QComboBox()
        self.view_combo.setAccessibleName("Perspectiva para gerar ou revisar")

        for key, label in VIEW_NAMES.items():
            self.view_combo.addItem(label, key)

        self.view_combo.currentIndexChanged.connect(
            self._refresh_view
        )
        layout.addWidget(QLabel("Vista do ativo"))
        layout.addWidget(self.view_combo)

        layout.addWidget(QLabel("Prompt da perspectiva"))

        self.prompt_input = QTextEdit()
        self.prompt_input.setMaximumHeight(115)
        self.prompt_input.setMinimumHeight(95)
        layout.addWidget(self.prompt_input)

        self.preview = QLabel(
            "Nenhuma perspectiva disponível."
        )
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(240)
        self.preview.setObjectName("imagePreview")
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.preview.setWordWrap(True)

        layout.addWidget(self.preview, 1)

        self.status = QLabel("Aguardando ativo.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        buttons = AdaptiveRow(content)

        self.start_button = QPushButton(
            "Iniciar sessão"
        )
        self.generate_button = QPushButton(
            "Gerar perspectiva"
        )
        self.approve_button = QPushButton(
            "Aprovar perspectiva"
        )
        action(self.generate_button)
        action(self.approve_button, "approve", "Salvar esta vista como aprovada.")

        buttons.addWidget(self.start_button)
        buttons.addWidget(self.generate_button)
        buttons.addWidget(self.approve_button)

        layout.addLayout(buttons)

        self.start_button.clicked.connect(
            self.start_session
        )
        self.generate_button.clicked.connect(
            self.generate_view
        )
        self.approve_button.clicked.connect(
            self.approve_view
        )

        self._update_buttons()

    def is_busy(self):
        return (
            self.worker is not None
            and self.worker.isRunning()
        )

    def set_asset(self, name):
        if self.worker is not None:
            return False

        self.asset_name = name
        self.session = None
        self.preview_path = None

        self.asset_label.setText(
            f"Ativo: {name or 'nenhum'}"
        )

        self.refresh()
        return True

    def _paths(self):
        if not self.asset_name:
            return None

        folder = (
            ROOT / "output"
            / self.asset_name
            / "images"
        )

        return {
            "base": folder / "base.png",
            "approval": folder / "preview_approval.json",
        }

    def refresh(self):
        if self.asset_name and ReferenceImportService().manifest_path(self.asset_name).is_file():
            try:
                files = imported_sources(self.asset_name)
                self.status.setText("Vistas importadas e aprovadas: " + ", ".join(files) + ". Continue em Preparar imagens.")
            except (ValueError, OSError) as error:
                self.status.setText(str(error))
            for button in (self.start_button, self.generate_button, self.approve_button):
                button.setEnabled(False)
            self.preview_pixmap = None
            self.preview.setText("Este ativo usa recortes da prancha importada. Revise-os em Importar referência.")
            return

        if not self.asset_name:
            self.status.setText(
                "Selecione um ativo."
            )
            self._refresh_view()
            return

        paths = self._paths()

        if self.is_busy():
            return

        if not paths["base"].is_file():
            self.session = None
            self.status.setText(
                "Gere e aprove uma imagem frontal."
            )

        elif not paths["approval"].is_file():
            self.session = None
            self.status.setText(
                "A imagem frontal ainda não foi aprovada."
            )

        else:
            self.session = TurnaroundSession(
                self.asset_name
            )

            if self.session.metadata_path.is_file():
                summary = self.session.summary()
                self.status.setText(
                    "Pendentes: "
                    + (
                        ", ".join(summary["pending"])
                        if summary["pending"]
                        else "nenhuma"
                    )
                )
            else:
                self.status.setText(
                    "Referência aprovada. "
                    "Clique em Iniciar sessão."
                )

        self._refresh_view()

    def start_session(self):
        if not self.asset_name or self.is_busy():
            return

        paths = self._paths()

        try:
            if not paths["approval"].is_file():
                raise RuntimeError(
                    "A referência frontal não foi aprovada."
                )

            approval = json.loads(
                paths["approval"].read_text(
                    encoding="utf-8-sig"
                )
            )

            if not approval.get("approved"):
                raise RuntimeError(
                    "Referência ainda não aprovada."
                )

            description = approval.get(
                "prompt", ""
            ).strip()

            if not description:
                raise RuntimeError(
                    "A aprovação não possui um prompt."
                )

            session = TurnaroundSession(
                self.asset_name
            )

            if not session.metadata_path.is_file():
                session.start(description)

            self.session = session
            self.refresh()

        except Exception as error:
            QMessageBox.warning(
                self,
                "Não foi possível iniciar",
                str(error),
            )

    def _current_view(self):
        return self.view_combo.currentData()

    def _refresh_view(self, index=None):
        self.preview_pixmap = None
        self.preview_path = None
        self.preview.clear()

        view = self._current_view()

        if not view or not self.session:
            self.preview.setText(
                "Nenhuma imagem disponível."
            )
            self._update_buttons()
            return

        if not self.session.metadata_path.is_file():
            self.preview.setText(
                "Inicie a sessão."
            )
            self._update_buttons()
            return

        data = self.session.load()
        info = data["views"][view]

        # Evita substituir o prompt digitado
        # durante uma geração em andamento.
        if not self.is_busy():
            self.prompt_input.setPlainText(
                info.get(
                    "prompt",
                    default_prompt(
                        view,
                        data["description"],
                    ),
                )
            )

        approved = (
            self.session.folder / f"{view}.png"
        )
        candidate = (
            self.session.folder
            / "candidates"
            / f"{view}_candidate.png"
        )

        if info["approved"] and approved.is_file():
            path = approved
        elif candidate.is_file():
            path = candidate
        else:
            path = None

        if path:
            self.preview_path = path
            self.preview_pixmap = QPixmap(
                str(path)
            )
            self._resize_preview()
        else:
            self.preview.setText(
                "Perspectiva ainda não gerada."
            )

        self._update_buttons()

    def _resize_preview(self):
        if (
            self.preview_pixmap is None
            or self.preview_pixmap.isNull()
        ):
            return

        self.preview.setPixmap(
            self.preview_pixmap.scaled(
                self.preview.size(),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._resize_preview()

    def _update_buttons(self):
        busy = self.worker is not None
        ready = (
            self.session is not None
            and self.session.metadata_path.is_file()
        )

        view = self._current_view()

        approved = False
        candidate_exists = False

        if ready and view:
            data = self.session.load()
            info = data["views"][view]

            approved = (
                info["approved"]
                and (
                    self.session.folder
                    / f"{view}.png"
                ).is_file()
            )

            candidate_exists = (
                self.session.folder
                / "candidates"
                / f"{view}_candidate.png"
            ).is_file()

        self.start_button.setEnabled(
            not busy
            and bool(self.asset_name)
            and not ready
        )

        self.generate_button.setEnabled(
            not busy and ready and not approved
        )

        self.approve_button.setEnabled(
            not busy
            and ready
            and not approved
            and candidate_exists
        )

        self.view_combo.setEnabled(not busy)
        self.prompt_input.setEnabled(not busy)

    def generate_view(self):
        if self.worker is not None or not self.session:
            return

        view = self._current_view()
        prompt = self.prompt_input.toPlainText().strip()

        if not prompt:
            QMessageBox.warning(
                self,
                "Prompt obrigatório",
                "Informe a descrição da perspectiva.",
            )
            return

        self.worker = TurnaroundWorker(
            self.asset_name,
            view,
            prompt,
            parent=self,
        )

        self.worker.completed.connect(
            self._generation_completed
        )
        self.worker.failed.connect(
            self._generation_failed
        )
        self.worker.finished.connect(
            self._worker_finished
        )

        self.status.setText(
            f"Gerando perspectiva {view}..."
        )

        self._update_buttons()
        self.worker.start()

    def _generation_completed(self, view, path):
        self.status.setText(
            f"Perspectiva {view} gerada. "
            "Revise e aprove ou gere novamente."
        )

        self.preview_path = Path(path)
        self.preview_pixmap = QPixmap(path)
        self._resize_preview()

    def _generation_failed(self, message):
        self.status.setText(
            "Falha na geração."
        )
        QMessageBox.critical(
            self,
            "Erro ao gerar perspectiva",
            message,
        )

    def _worker_finished(self):
        worker = self.worker
        self.worker = None

        if worker is not None:
            worker.deleteLater()

        self.refresh()

    def approve_view(self):
        if self.worker is not None or not self.session:
            return

        try:
            view = self._current_view()
            result = self.session.approve(view)

            self.status.setText(
                f"Perspectiva aprovada: {result.name}"
            )

            self.refresh()
            self._check_ready()

        except Exception as error:
            QMessageBox.critical(
                self,
                "Erro na aprovação",
                str(error),
            )

    def _check_ready(self):
        """
        Para o MVP, três vistas são suficientes:
        frente, traseira e esquerda.
        A direita permanece opcional.
        """
        summary = self.session.summary()
        approved = summary["approved"]

        required = ("front", "back", "left")

        if not all(approved.get(v) for v in required):
            return

        files = {
            view: str(
                self.session.folder / f"{view}.png"
            )
            for view in required
        }

        if approved.get("right"):
            files["right"] = str(
                self.session.folder / "right.png"
            )

        self.perspectives_ready.emit(
            self.asset_name,
            files,
        )
