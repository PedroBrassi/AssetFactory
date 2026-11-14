import json
from pathlib import Path
from PySide6.QtCore import Qt, Signal, QEvent
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QWidget, QLabel, QPushButton, QMessageBox, QProgressBar, QComboBox, QCheckBox, QSizePolicy
from agents.image_agent import ROOT
from services.pipeline_manager import PipelineManager
from services.turnaround_session import TurnaroundSession
from services.reference_import import imported_sources
from services.preparation_review import read_report, report_files, protected_asset
from services.settings import get_settings
from ui.workers.preparation_worker import PreparationWorker, PreparationApprovalWorker
from ui.theme import action
from ui.widgets.page_layout import AdaptiveRow, scrollable_layout

VIEW_NAMES = {"front": "Frente", "back": "Costas", "left": "Lateral esquerda", "right": "Lateral direita", "side": "Lateral"}


class NormalizationPage(QWidget):
    stage_event = Signal(str, str, dict)
    images_ready = Signal(str, dict)

    def __init__(self, parent=None, output_root=None):
        super().__init__(parent)
        self.output_root = output_root
        self.asset_name = None
        self.worker = None
        self.prepared_files = {}
        self.report = {}
        self.preview_pixmap = None
        self._pending = None
        self._preserve = False
        layout, content = scrollable_layout(self)
        title = QLabel("Preparação e revisão das vistas")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        self.asset_label = QLabel("Nenhum ativo selecionado.")
        layout.addWidget(self.asset_label)
        description = QLabel("Remova o fundo e alinhe as vistas. Confira cabelo, roupas, mãos, pés e efeitos antes de aprovar. Acessórios permanecem separados. A reconstrução 3D só começa quando você a iniciar.")
        description.setObjectName("pageDescription")
        description.setWordWrap(True)
        layout.addWidget(description)
        self.sources_label = QLabel()
        self.sources_label.setWordWrap(True)
        layout.addWidget(self.sources_label)
        choices = AdaptiveRow(content)
        self.versions = QComboBox()
        self.versions.setMinimumContentsLength(18)
        self.views = QComboBox()
        choices.addWidget(QLabel("Versão:"))
        choices.addWidget(self.versions)
        choices.addWidget(QLabel("Vista:"))
        choices.addWidget(self.views)
        layout.addLayout(choices)
        self.preview = QLabel("O resultado aparecerá aqui.")
        self.preview.setObjectName("imagePreview")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(280)
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.preview.installEventFilter(self)
        layout.addWidget(self.preview, 1)
        self.quality_label = QLabel()
        self.quality_label.setWordWrap(True)
        self.quality_label.setTextFormat(Qt.PlainText)
        layout.addWidget(self.quality_label)
        self.acknowledge = QCheckBox("Revisei a comparação e os avisos desta versão.")
        layout.addWidget(self.acknowledge)
        self.progress = QProgressBar()
        layout.addWidget(self.progress)
        self.status = QLabel("Aguardando ativo.")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        layout.addWidget(self.status)
        buttons = AdaptiveRow(content)
        self.prepare_button = QPushButton("Preparar nova versão")
        self.approve_button = QPushButton("Aprovar e enviar à reconstrução")
        action(self.prepare_button)
        action(self.approve_button, "approve")
        buttons.addWidget(self.prepare_button)
        buttons.addWidget(self.approve_button)
        layout.addLayout(buttons)
        self.prepare_button.clicked.connect(self.start_preparation)
        self.approve_button.clicked.connect(self.approve_preparation)
        self.versions.currentIndexChanged.connect(self._select_version)
        self.views.currentIndexChanged.connect(self._show_view)
        self.acknowledge.toggled.connect(self._update_buttons)
        self._update_buttons()

    def is_busy(self):
        return self.worker is not None

    def _manager(self):
        return PipelineManager(self.output_root)

    def set_asset(self, name):
        if self.is_busy():
            return False
        self.asset_name = name
        self.asset_label.setText(f"Ativo: {name or 'nenhum'}")
        self.prepared_files, self.report = {}, {}
        self.preview_pixmap = None
        self.preview.setText("O resultado aparecerá aqui.")
        self.quality_label.clear()
        self.acknowledge.setChecked(False)
        self._reload_versions()
        self.refresh()
        return True

    def _reload_versions(self, select=None):
        self.versions.blockSignals(True)
        self.versions.clear()
        paths = []
        if self.asset_name:
            folder = self._manager().asset_dir(self.asset_name) / "image_prepared"
            paths = sorted(folder.glob("prep_*/report.json"), reverse=True)
            try:
                stage = self._manager().load_asset(self.asset_name)["stages"]["preparation"]
                current = Path(stage["files"].get("report", ""))
                if current.is_file() and current not in paths:
                    paths.append(current)
            except (FileNotFoundError, ValueError, KeyError):
                pass
        for path in paths:
            self.versions.addItem(path.parent.name.removeprefix("prep_"), str(path))
        index = self.versions.findData(str(select)) if select else 0
        self.versions.setCurrentIndex(max(0, index) if paths else -1)
        self.versions.blockSignals(False)
        self._select_version()

    def _select_version(self, *_):
        self.prepared_files, self.report = {}, {}
        self.acknowledge.setChecked(False)
        self.views.blockSignals(True)
        self.views.clear()
        path = self.versions.currentData()
        try:
            if path:
                self.report = read_report(path)
                self.prepared_files = report_files(path)
                for label in self.report["images"]:
                    self.views.addItem(VIEW_NAMES.get(label, label), label)
                checks = self.report.get("checks", [])
                heading = {"ok": "Verificações concluídas. Revise a fidelidade visual.", "warning": "Revise os avisos antes de aprovar.", "blocked": "Há erros que impedem a aprovação."}.get(self.report.get("quality"), "Versão antiga: prepare novamente para verificar a qualidade.")
                self.quality_label.setText(heading + "\n" + "\n".join(f"• {VIEW_NAMES.get(c.get('view'), c.get('view') or 'Vistas')}: {c['message']}" for c in checks))
            else:
                self.quality_label.clear()
        except (OSError, ValueError, KeyError) as error:
            self.quality_label.setText(f"Relatório indisponível: {error}")
            self.report, self.prepared_files = {}, {}
        self.views.blockSignals(False)
        self._show_view()
        self._update_buttons()

    def _show_view(self, *_):
        from PySide6.QtGui import QPainter, QColor
        label = self.views.currentData()
        item = self.report.get("images", {}).get(label, {})
        before, after = QPixmap(item.get("before_preview", "")), QPixmap(item.get("after_preview", ""))
        self.preview_pixmap = None
        if not before.isNull() and not after.isNull():
            canvas = QPixmap(960, 500)
            canvas.fill(QColor(22, 28, 36))
            painter = QPainter(canvas)
            painter.setPen(QColor("white"))
            painter.drawText(10, 22, "ANTES · original alinhado")
            painter.drawText(490, 22, "DEPOIS · fundo quadriculado = transparente")
            painter.drawPixmap(10, 35, before)
            painter.drawPixmap(490, 35, after)
            painter.end()
            self.preview_pixmap = canvas
        elif self.prepared_files.get("sheet"):
            self.preview_pixmap = QPixmap(self.prepared_files["sheet"])
        if self.preview_pixmap is None or self.preview_pixmap.isNull():
            self.preview.setText("O resultado aparecerá aqui.")
        else:
            self._resize_preview()

    def _show_sheet(self):
        self._show_view()

    def _resize_preview(self):
        if self.preview_pixmap is not None and not self.preview_pixmap.isNull():
            self.preview.setPixmap(self.preview_pixmap.scaled(self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._resize_preview()

    def eventFilter(self, watched, event):
        if watched is self.preview and event.type() == QEvent.Resize:
            self._resize_preview()
        return super().eventFilter(watched, event)

    def refresh(self):
        try:
            sources = self._collect_sources()
            self.sources_label.setText("Vistas aprovadas: " + ", ".join(sources))
            self.status.setText("Confira o resultado antes de aprovar." if self.prepared_files else "Pronto para preparar imagens.")
        except Exception as error:
            self.sources_label.setText(str(error))
            self.status.setText("Aguardando referências válidas.")
        self._update_buttons()

    def _update_buttons(self, *_):
        busy = self.is_busy()
        try:
            ready = bool(self.asset_name and self._collect_sources())
        except Exception:
            ready = False
        self.prepare_button.setEnabled(ready and not busy)
        quality = self.report.get("quality")
        self.approve_button.setEnabled(not busy and bool(self.prepared_files.get("front")) and quality in ("ok", "warning") and (quality != "warning" or self.acknowledge.isChecked()))
        self.acknowledge.setVisible(quality == "warning")
        for control in (self.versions, self.views, self.acknowledge):
            control.setEnabled(not busy)

    def start_automatic_preparation(self):
        if get_settings().data["preparation"]["auto_after_import"]:
            self.start_preparation()

    def start_preparation(self):
        if self.is_busy():
            return
        try:
            sources = self._collect_sources()
            state = self._manager().get_or_create(self.asset_name)
            self._preserve = protected_asset(self._manager(), self.asset_name) or state["stages"]["preparation"]["status"] == "completed"
        except Exception as error:
            QMessageBox.warning(self, "Imagens indisponíveis", str(error))
            return
        self._pending = None
        self.worker = PreparationWorker(self.asset_name, sources, parent=self, output_root=self.output_root)
        self.worker.completed.connect(self._preparation_completed)
        self.worker.failed.connect(self._preparation_failed)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished.connect(self._worker_finished)
        self.progress.setValue(0)
        self.status.setText("Preparando imagens em segundo plano…")
        if not self._preserve:
            self.stage_event.emit(self.asset_name, "running", {})
        self._update_buttons()
        self.worker.start()

    def _on_progress(self, value, message):
        self.progress.setRange(0, 100)
        self.progress.setValue(value)
        self.status.setText(message)

    def _preparation_completed(self, files):
        self._pending = ("prepared", files)

    def _preparation_failed(self, message):
        self._pending = ("preparation_failed", message)

    def _approval_failed(self, message):
        self._pending = ("approval_failed", message)

    def _approval_completed(self, name, files):
        self._pending = ("approved", (name, files))

    def _worker_finished(self):
        worker, self.worker = self.worker, None
        if worker is not None:
            worker.deleteLater()
        pending, self._pending = self._pending, None
        if pending:
            kind, data = pending
            self.progress.setRange(0, 100)
            self.progress.setValue(0 if kind.endswith("failed") else 100)
            if kind == "prepared":
                self._reload_versions(data["report"])
                self.status.setText("Nova versão pronta para revisão. Resultados anteriores preservados.")
                if not self._preserve:
                    self.stage_event.emit(self.asset_name, "awaiting_approval", data)
            elif kind == "approved":
                name, files = data
                self.status.setText(f"Imagens aprovadas para {name}. Inicie a reconstrução quando desejar.")
                self._update_buttons()
                self.images_ready.emit(name, {k: v for k, v in files.items() if k in ("front", "back", "left", "right")})
                return
            else:
                self.status.setText(f"Não foi possível concluir: {data}. A versão anterior foi mantida.")
                if kind == "preparation_failed" and not self._preserve:
                    self.stage_event.emit(self.asset_name, "failed", {"error": data})
        self._update_buttons()

    def approve_preparation(self):
        if self.is_busy() or not self.asset_name or not self.approve_button.isEnabled():
            return
        self._pending = None
        self.worker = PreparationApprovalWorker(self.report["object_name"], self.prepared_files["report"], self.acknowledge.isChecked(), parent=self, output_root=self.output_root)
        self.worker.completed.connect(self._approval_completed)
        self.worker.failed.connect(self._approval_failed)
        self.worker.finished.connect(self._worker_finished)
        self.status.setText("Verificando arquivos e registrando aprovação…")
        self._update_buttons()
        self.worker.start()

    def _collect_sources(self):
        if not self.asset_name:
            raise ValueError("Selecione um ativo.")

        imported = imported_sources(self.asset_name, output_root=self.output_root) if getattr(self, "output_root", None) else imported_sources(self.asset_name)
        if imported is not None:
            return imported

        manager = PipelineManager(getattr(self, "output_root", None))
        try:
            state = manager.load_asset(self.asset_name)
            perspectives = state["stages"]["perspectives"]
            files = perspectives.get("files", {})
            if perspectives["status"] == "completed" and files.get("front"):
                views = {k: Path(v) for k, v in files.items() if k in ("front", "back", "left", "right")}
                if not all(path.is_file() for path in views.values()):
                    raise FileNotFoundError("Uma vista aprovada não foi encontrada.")
                return views
        except FileNotFoundError:
            if manager.manifest_path(self.asset_name).is_file():
                raise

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
