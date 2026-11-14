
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
    QPushButton,
    QMessageBox,
    QProgressBar,
)

from agents.image_agent import ROOT
from services.pipeline_manager import PipelineManager
from services.turnaround_session import TurnaroundSession
from ui.workers.preparation_worker import PreparationWorker
from ui.theme import action
from ui.widgets.page_layout import AdaptiveRow, scrollable_layout
from services.reference_import import imported_sources


class NormalizationPage(QWidget):
    stage_event = Signal(str, str, dict)
    images_ready = Signal(str, dict)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.asset_name = None
        self.worker = None
        self.prepared_files = {}

        self._build_ui()

    def _build_ui(self):
        layout, content = scrollable_layout(self)

        title = QLabel("Normalização de imagens")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        self.asset_label = QLabel(
            "Nenhum ativo selecionado."
        )
        layout.addWidget(self.asset_label)

        description = QLabel(
            "Remove fundos, ajusta as proporções "
            "e prepara as vistas para o Hunyuan3D."
        )
        description.setWordWrap(True)
        description.setObjectName("pageDescription")
        layout.addWidget(description)

        self.sources_label = QLabel(
            "Nenhuma imagem de origem identificada."
        )
        self.sources_label.setWordWrap(True)
        layout.addWidget(self.sources_label)

        self.preview = QLabel(
            "A composição das imagens aparecerá aqui."
        )
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(260)
        self.preview.setObjectName("imagePreview")
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.preview.setWordWrap(True)
        layout.addWidget(self.preview, 1)

        self.preview_pixmap = None

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.status = QLabel("Aguardando ativo.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        buttons = AdaptiveRow(content)

        self.prepare_button = QPushButton(
            "Preparar imagens"
        )

        self.approve_button = QPushButton(
            "Aprovar e enviar à reconstrução"
        )
        action(self.prepare_button)
        action(self.approve_button, "approve")

        buttons.addWidget(self.prepare_button)
        buttons.addWidget(self.approve_button)

        layout.addLayout(buttons)

        self.prepare_button.clicked.connect(
            self.start_preparation
        )

        self.approve_button.clicked.connect(
            self.approve_preparation
        )

        self._update_buttons()

    def is_busy(self):
        # Inclui o intervalo entre o sinal de resultado
        # e o encerramento efetivo da thread.
        return self.worker is not None

    def set_asset(self, name):
        if self.is_busy():
            return False

        self.asset_name = name
        self.prepared_files = {}
        self.preview_pixmap = None

        self.preview.clear()
        self.preview.setText(
            "A composição das imagens aparecerá aqui."
        )

        self.asset_label.setText(
            f"Ativo: {name or 'nenhum'}"
        )

        if name:
            try:
                state = PipelineManager().load_asset(name)

                preparation = state["stages"]["preparation"]

                if preparation["status"] in (
                    "awaiting_approval",
                    "completed",
                ):
                    self.prepared_files = dict(
                        preparation.get("files", {})
                    )

                    self._show_sheet()
            except (FileNotFoundError, ValueError, KeyError):
                pass

        self.refresh()
        return True

    def _collect_sources(self):
        if not self.asset_name:
            raise ValueError("Selecione um ativo.")

        imported = imported_sources(self.asset_name)
        if imported is not None:
            return imported

        folder = (
            ROOT / "output"
            / self.asset_name
            / "images"
        )

        approval_path = (
            folder / "preview_approval.json"
        )

        if not approval_path.is_file():
            raise FileNotFoundError(
                "A imagem frontal precisa estar aprovada."
            )

        approval = json.loads(
            approval_path.read_text(
                encoding="utf-8-sig"
            )
        )

        if not approval.get("approved"):
            raise ValueError(
                "A referência frontal não foi aprovada."
            )

        front = folder / "front.png"

        if not front.is_file():
            front = folder / "base.png"

        if not front.is_file():
            raise FileNotFoundError(
                "Imagem frontal não encontrada."
            )

        sources = {"front": front}

        session = TurnaroundSession(self.asset_name)

        if session.metadata_path.is_file():
            data = session.load()

            for view in ("back", "left", "right"):
                info = data["views"].get(view, {})
                path = folder / f"{view}.png"

                if info.get("approved") and path.is_file():
                    sources[view] = path

        return sources

    def refresh(self):
        if not self.asset_name:
            self.sources_label.setText(
                "Nenhum ativo selecionado."
            )
            self.status.setText("Aguardando ativo.")
            self._update_buttons()
            return

        try:
            sources = self._collect_sources()

            self.sources_label.setText(
                "Vistas aprovadas: "
                + ", ".join(sources.keys())
            )

            if self.prepared_files:
                self.status.setText(
                    "Resultado preparado disponível."
                )
            else:
                self.status.setText(
                    "Pronto para preparar imagens."
                )

        except Exception as error:
            self.sources_label.setText(str(error))
            self.status.setText(
                "Aguardando referências válidas."
            )

        self._update_buttons()

    def _update_buttons(self):
        busy = self.is_busy()

        ready = False

        if not busy and self.asset_name:
            try:
                ready = bool(self._collect_sources())
            except Exception:
                ready = False

        self.prepare_button.setEnabled(
            ready and not busy
        )

        prepared = bool(
            self.prepared_files.get("front")
            and self.prepared_files.get("report")
        )

        self.approve_button.setEnabled(
            prepared and not busy
        )

    def start_preparation(self):
        if self.is_busy():
            return

        try:
            sources = self._collect_sources()
        except Exception as error:
            QMessageBox.warning(
                self,
                "Imagens indisponíveis",
                str(error),
            )
            return

        if self.prepared_files:
            answer = QMessageBox.question(
                self,
                "Preparar novamente?",
                "Já existe um resultado carregado.\n"
                "Deseja gerar uma nova preparação?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )

            if answer != QMessageBox.Yes:
                return

        self.prepared_files = {}

        self.worker = PreparationWorker(
            name=self.asset_name,
            sources=sources,
            parent=self,
        )

        self.worker.completed.connect(
            self._preparation_completed
        )

        self.worker.failed.connect(
            self._preparation_failed
        )

        self.worker.finished.connect(
            self._worker_finished
        )

        self.progress.setRange(0, 0)

        self.status.setText(
            "Preparando imagens. "
            "A remoção de fundo pode levar algum tempo."
        )

        self.stage_event.emit(
            self.asset_name,
            "running",
            {},
        )

        self._update_buttons()
        self.worker.start()

    def _preparation_completed(self, files):
        self.prepared_files = dict(files)

        self.progress.setRange(0, 100)
        self.progress.setValue(100)

        self.status.setText(
            "Imagens preparadas. "
            "Confira o resultado antes de aprovar."
        )

        self._show_sheet()

        self.stage_event.emit(
            self.asset_name,
            "awaiting_approval",
            self.prepared_files,
        )

    def _preparation_failed(self, message):
        self.progress.setRange(0, 100)
        self.progress.setValue(0)

        self.status.setText(
            f"Falha na preparação: {message}"
        )

        self.stage_event.emit(
            self.asset_name,
            "failed",
            {"error": message},
        )

        QMessageBox.critical(
            self,
            "Falha na preparação",
            message,
        )

    def _worker_finished(self):
        worker = self.worker
        self.worker = None

        if worker is not None:
            worker.deleteLater()

        self._update_buttons()

    def _show_sheet(self):
        sheet = self.prepared_files.get("sheet")

        if not sheet or not Path(sheet).is_file():
            return

        pixmap = QPixmap(str(sheet))

        if pixmap.isNull():
            return

        self.preview_pixmap = pixmap
        self._resize_preview()

    def _resize_preview(self):
        if self.preview_pixmap is None:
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

    def approve_preparation(self):
        if self.is_busy() or not self.asset_name:
            return

        files = {
            key: str(Path(value).resolve())
            for key, value in self.prepared_files.items()
        }

        if not files.get("front") or not files.get("report"):
            QMessageBox.warning(
                self,
                "Resultado incompleto",
                "Prepare as imagens antes de aprovar.",
            )
            return

        if not all(Path(p).is_file() for p in files.values()):
            QMessageBox.warning(
                self,
                "Arquivos ausentes",
                "Um ou mais arquivos preparados "
                "não foram encontrados.",
            )
            return

        self.stage_event.emit(
            self.asset_name,
            "completed",
            files,
        )

        self.images_ready.emit(
            self.asset_name,
            {
                key: value
                for key, value in files.items()
                if key in ("front", "back", "left", "right")
            },
        )

        self.status.setText(
            "Imagens aprovadas e enviadas à reconstrução."
        )
