
import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QFrame,
    QPushButton,
    QLineEdit,
    QComboBox,
    QFileDialog,
    QProgressBar,
    QMessageBox,
    QScrollArea,
)

from ui.widgets.glb_viewer import GLBViewer
from ui.workers.optimization_worker import (
    OptimizationWorker,
    QUALITY_PROFILES,
)
from ui.workers.godot_export_worker import GodotExportWorker
from ui.theme import action
from ui.widgets.page_layout import AdaptiveRow


class OptimizationPage(QWidget):
    pipeline_event = Signal(str, dict)
    export_event = Signal(str, dict)

    def __init__(self, parent=None):
        super().__init__(parent)

        # Estado da otimização
        self.worker = None
        self.report = None
        self.source_path = None
        self.optimized_path = None
        self.current_view = None

        # Estado da exportação
        self.export_worker = None
        self.last_export_dir = None

        # Cronômetro
        self.clock = QElapsedTimer()
        self.clock_timer = QTimer(self)
        self.clock_timer.setInterval(1000)
        self.clock_timer.timeout.connect(
            self._update_elapsed_time
        )

        self._build_ui()
        self._update_buttons()

    # ==========================================
    # COMPONENTES VISUAIS
    # ==========================================

    def _create_card(self):
        card = QFrame()
        card.setObjectName("optimizationCard")
        card.setStyleSheet("""
            QFrame#optimizationCard {
                background-color: #182331;
                border: 1px solid #344153;
                border-radius: 12px;
            }
        """)
        return card

    def _create_label(self, text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet(
            "color: #ADB9CA;"
            "font-size: 12px;"
            "border: none;"
        )
        return label

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        page = QWidget()
        page.setObjectName("scrollContent")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 10, 0)
        layout.setSpacing(16)

        # Cabeçalho
        title = QLabel("Otimização 3D")
        title.setObjectName("pageTitle")

        description = self._create_label(
            "Reduza a geometria no Blender, compare "
            "os resultados e exporte para Godot 4."
        )

        layout.addWidget(title)
        layout.addWidget(description)

        # ======================================
        # CONFIGURAÇÕES + VISUALIZADOR
        # ======================================

        content = AdaptiveRow(page, breakpoint=900)
        content.setSpacing(14)

        settings_card = self._create_card()
        settings_layout = QVBoxLayout(settings_card)
        settings_layout.setContentsMargins(
            16, 16, 16, 16
        )
        settings_layout.setSpacing(12)

        settings_title = QLabel(
            "Configurações de otimização"
        )
        settings_title.setStyleSheet(
            "font-size: 15px;"
            "font-weight: 600;"
            "border: none;"
        )
        settings_layout.addWidget(settings_title)

        settings_layout.addWidget(
            self._create_label("Modelo de origem")
        )

        file_row = QHBoxLayout()

        self.source_input = QLineEdit()
        self.source_input.setReadOnly(True)
        self.source_input.setPlaceholderText(
            "Selecione um arquivo GLB..."
        )

        self.browse_button = QPushButton("Selecionar")
        self.browse_button.clicked.connect(
            self._browse_source
        )

        file_row.addWidget(self.source_input, 1)
        file_row.addWidget(self.browse_button)
        settings_layout.addLayout(file_row)

        settings_layout.addWidget(
            self._create_label("Perfil de otimização")
        )

        self.profile_combo = QComboBox()
        self.profile_combo.addItem(
            "Conservador — preservar 90%",
            "conservador",
        )
        self.profile_combo.addItem(
            "Equilibrado — preservar 70%",
            "equilibrado",
        )
        self.profile_combo.addItem(
            "Agressivo — preservar 50%",
            "agressivo",
        )
        self.profile_combo.setCurrentIndex(1)

        self.profile_combo.currentIndexChanged.connect(
            self._update_profile_description
        )

        settings_layout.addWidget(self.profile_combo)

        self.profile_description = self._create_label("")
        settings_layout.addWidget(
            self.profile_description
        )
        self._update_profile_description()

        self.optimize_button = QPushButton(
            "Otimizar no Blender"
        )
        self.optimize_button.setMinimumHeight(36)
        action(self.optimize_button)
        self.optimize_button.clicked.connect(
            self.start_optimization
        )

        settings_layout.addWidget(
            self.optimize_button
        )
        settings_layout.addStretch()

        # Visualizador
        viewer_card = self._create_card()
        viewer_layout = QVBoxLayout(viewer_card)
        viewer_layout.setContentsMargins(
            14, 14, 14, 14
        )
        viewer_layout.setSpacing(10)

        viewer_title = QLabel("Visualização 3D")
        viewer_title.setStyleSheet(
            "font-size: 15px;"
            "font-weight: 600;"
            "border: none;"
        )
        viewer_layout.addWidget(viewer_title)

        comparison_row = QHBoxLayout()

        self.original_button = QPushButton("Original")
        self.optimized_button = QPushButton("Otimizado")

        self.original_button.clicked.connect(
            lambda: self._show_model("original")
        )
        self.optimized_button.clicked.connect(
            lambda: self._show_model("optimized")
        )

        comparison_row.addWidget(self.original_button)
        comparison_row.addWidget(self.optimized_button)
        comparison_row.addStretch()
        viewer_layout.addLayout(comparison_row)

        self.glb_viewer = GLBViewer()
        viewer_layout.addWidget(self.glb_viewer, 1)

        self.view_status = self._create_label(
            "Nenhum modelo selecionado."
        )
        viewer_layout.addWidget(self.view_status)

        content.addWidget(settings_card, 1)
        content.addWidget(viewer_card, 2)
        layout.addLayout(content, 1)

        # ======================================
        # PROGRESSO
        # ======================================

        progress_card = self._create_card()
        progress_layout = QVBoxLayout(progress_card)
        progress_layout.setContentsMargins(
            16, 14, 16, 14
        )
        progress_layout.setSpacing(10)

        progress_header = QHBoxLayout()

        progress_title = QLabel(
            "Processamento no Blender"
        )
        progress_title.setStyleSheet(
            "font-size: 14px;"
            "font-weight: 600;"
            "border: none;"
        )

        self.elapsed_label = self._create_label(
            "Tempo: 00:00"
        )

        progress_header.addWidget(progress_title)
        progress_header.addStretch()
        progress_header.addWidget(self.elapsed_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(12)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                background-color: #344153;
                border: none;
                border-radius: 6px;
            }
            QProgressBar::chunk {
                background-color: #E6AC69;
                border-radius: 6px;
            }
        """)

        self.progress_status = self._create_label(
            "Aguardando otimização."
        )

        progress_layout.addLayout(progress_header)
        progress_layout.addWidget(self.progress_bar)
        progress_layout.addWidget(self.progress_status)

        layout.addWidget(progress_card)

        # ======================================
        # RESULTADOS
        # ======================================

        metrics_card = self._create_card()
        metrics_layout = QVBoxLayout(metrics_card)
        metrics_layout.setContentsMargins(
            16, 14, 16, 14
        )
        metrics_layout.setSpacing(10)

        metrics_title = QLabel(
            "Comparação de resultados"
        )
        metrics_title.setStyleSheet(
            "font-size: 14px;"
            "font-weight: 600;"
            "border: none;"
        )

        self.metrics_label = self._create_label(
            "Nenhum resultado disponível."
        )

        metrics_layout.addWidget(metrics_title)
        metrics_layout.addWidget(self.metrics_label)
        layout.addWidget(metrics_card)

        # ======================================
        # APROVAÇÃO
        # ======================================

        approval_row = AdaptiveRow(page, breakpoint=780)

        self.approval_status = self._create_label(
            "Aguardando resultado."
        )

        self.approve_button = QPushButton(
            "Aprovar otimização"
        )
        self.reject_button = QPushButton(
            "Rejeitar otimização"
        )
        action(self.approve_button, "approve")
        action(self.reject_button, "danger")

        self.approve_button.clicked.connect(
            lambda: self._save_approval(True)
        )
        self.reject_button.clicked.connect(
            lambda: self._save_approval(False)
        )

        approval_row.addWidget(
            self.approval_status, 1
        )
        approval_row.addWidget(self.reject_button)
        approval_row.addWidget(self.approve_button)

        layout.addLayout(approval_row)

        # ======================================
        # EXPORTAÇÃO GODOT
        # ======================================

        export_card = self._create_card()
        export_layout = QVBoxLayout(export_card)
        export_layout.setContentsMargins(
            16, 14, 16, 14
        )
        export_layout.setSpacing(10)

        export_title = QLabel("Exportação para Godot 4")
        export_title.setStyleSheet(
            "font-size: 14px;"
            "font-weight: 600;"
            "border: none;"
        )

        export_description = self._create_label(
            "Exporte o GLB aprovado com validação "
            "automática e versionamento."
        )

        export_buttons = QHBoxLayout()

        self.export_button = QPushButton(
            "Exportar para Godot 4"
        )
        self.open_export_button = QPushButton(
            "Abrir pasta"
        )
        action(self.export_button, tooltip="Validar e criar uma nova versão do pacote para Godot 4.")

        self.export_button.clicked.connect(
            self.start_godot_export
        )
        self.open_export_button.clicked.connect(
            self.open_export_folder
        )

        export_buttons.addWidget(self.export_button)
        export_buttons.addWidget(self.open_export_button)

        self.export_status = self._create_label(
            "Aguardando aprovação da otimização."
        )

        export_layout.addWidget(export_title)
        export_layout.addWidget(export_description)
        export_layout.addLayout(export_buttons)
        export_layout.addWidget(self.export_status)

        layout.addWidget(export_card)

        # Finalização correta do scroll
        scroll.setWidget(page)
        outer.addWidget(scroll)

    # ==========================================
    # CONTROLE DE ESTADO
    # ==========================================

    def _is_running(self):
        return (
            self.worker is not None
            or self.export_worker is not None
        )

    def _update_buttons(self):
        busy = self._is_running()

        self.browse_button.setEnabled(not busy)
        self.profile_combo.setEnabled(not busy)

        self.optimize_button.setEnabled(
            not busy and self.source_path is not None
        )

        self.original_button.setEnabled(
            not busy and self.source_path is not None
        )

        self.optimized_button.setEnabled(
            not busy and self.optimized_path is not None
        )

        pending = (
            self.report is not None
            and self.report.get("status")
            == "PENDING_VISUAL_APPROVAL"
        )

        approved = (
            self.report is not None
            and self.report.get("status") == "APPROVED"
        )

        self.approve_button.setEnabled(
            pending and not busy
        )
        self.reject_button.setEnabled(
            pending and not busy
        )

        self.export_button.setEnabled(
            approved and not busy
        )

        self.open_export_button.setEnabled(
            self.last_export_dir is not None
            and self.last_export_dir.is_dir()
            and not busy
        )

    def _update_profile_description(self):
        profile = self.profile_combo.currentData()
        ratio = QUALITY_PROFILES.get(profile, 1.0)
        reduction = round((1.0 - ratio) * 100)

        self.profile_description.setText(
            f"Redução solicitada: {reduction}% "
            "dos triângulos dos objetos elegíveis. "
            "Componentes pequenos são preservados."
        )

    # ==========================================
    # SELEÇÃO DE ARQUIVO
    # ==========================================

    def _browse_source(self):
        if self._is_running():
            return

        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar modelo original",
            str(Path.cwd() / "output"),
            "Modelos GLB (*.glb)",
        )

        if filename:
            self.load_source(filename)

    def load_source(self, filename):
        if self._is_running():
            return False

        path = Path(filename).resolve()

        if (
            not path.is_file()
            or path.suffix.lower() != ".glb"
        ):
            QMessageBox.warning(
                self,
                "GLB inválido",
                "Selecione um arquivo GLB existente.",
            )
            return False

        self.source_path = path
        self.optimized_path = None
        self.report = None
        self.last_export_dir = None

        self.source_input.setText(str(path))
        self.metrics_label.setText(
            "Execute uma otimização para comparar."
        )
        self.approval_status.setText(
            "Aguardando resultado."
        )
        self.export_status.setText(
            "Aguardando aprovação da otimização."
        )

        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_status.setText(
            "Aguardando otimização."
        )

        self._show_model("original")
        self._update_buttons()

        return True

 
    def restore_pipeline_results(self, state):
        """
        Recupera resultados de otimização e exportação
        já registrados no PipelineManager.

        Não executa Blender e não modifica os GLBs.
        """
        if self._is_running():
            return False

        stages = state.get("stages", {})
        optimization = stages.get("optimization", {})
        export = stages.get("export", {})

        # ==========================================
        # Recuperar otimização
        # ==========================================

        optimization_status = optimization.get("status")
        optimization_files = optimization.get("files", {})

        if optimization_status in (
            "awaiting_approval",
            "completed",
            "rejected",
        ):
            model_value = optimization_files.get("model")
            report_value = optimization_files.get("report")

            if model_value and report_value:
                model = Path(model_value).resolve()
                report_path = Path(report_value).resolve()

                if model.is_file() and report_path.is_file():
                    try:
                        report = json.loads(
                            report_path.read_text(
                                encoding="utf-8-sig"
                            )
                        )

                        actual_status = report.get("status")
                        allowed_statuses = {
                            "PENDING_VISUAL_APPROVAL",
                            "APPROVED",
                            "REJECTED",
                        }

                        if (
                            model.suffix.lower() == ".glb"
                            and actual_status in allowed_statuses
                            and Path(
                                report.get("output", "")
                            ).resolve() == model
                        ):
                            report["report_path"] = str(
                                report_path
                            )

                            self.report = report
                            self.optimized_path = model

                            self.approval_status.setText({
                                "PENDING_VISUAL_APPROVAL":
                                    "Otimização anterior aguardando aprovação.",
                                "APPROVED":
                                    "Otimização anterior aprovada.",
                                "REJECTED":
                                    "Otimização anterior rejeitada.",
                            }[actual_status])

                            original = report.get(
                                "original_triangles"
                            )
                            optimized = report.get(
                                "optimized_triangles"
                            )
                            reduction = report.get(
                                "reduction_percent"
                            )

                            self.metrics_label.setText(
                                "Resultado recuperado\n"
                                f"Triângulos originais: {original}\n"
                                f"Triângulos otimizados: {optimized}\n"
                                f"Redução: {reduction}%\n"
                                f"Perfil: {report.get('profile', 'N/D')}"
                            )

                            self._show_model("optimized")

                            print(
                                "[AssetFactory] Otimização recuperada:",
                                model.name,
                            )

                    except (OSError, ValueError, TypeError) as error:
                        print(
                            "[AssetFactory] Falha ao recuperar "
                            "otimização:",
                            error,
                        )

        # ==========================================
        # Recuperar exportação Godot
        # ==========================================

        if export.get("status") == "completed":
            export_files = export.get("files", {})

            model_value = export_files.get("model")
            manifest_value = export_files.get("manifest")
            validation_value = export_files.get("validation")

            if all((
                model_value,
                manifest_value,
                validation_value,
            )):
                model = Path(model_value).resolve()
                manifest = Path(manifest_value).resolve()
                validation = Path(validation_value).resolve()

                if all(
                    path.is_file()
                    for path in (model, manifest, validation)
                ):
                    try:
                        metadata = json.loads(
                            manifest.read_text(
                                encoding="utf-8-sig"
                            )
                        )

                        if (
                            metadata.get("target") == "Godot 4"
                            and metadata.get("model_file")
                            == model.name
                        ):
                            self.last_export_dir = model.parent

                            self.export_status.setText(
                                "Exportação anterior recuperada:\n"
                                f"{self.last_export_dir}"
                            )

                            print(
                                "[AssetFactory] Exportação recuperada:",
                                self.last_export_dir,
                            )

                    except (OSError, ValueError, TypeError) as error:
                        print(
                            "[AssetFactory] Falha ao recuperar "
                            "exportação:",
                            error,
                        )

        self._update_buttons()
        return True
   

    def _show_model(self, mode):
        if mode == "original":
            path = self.source_path
            label = "Exibindo: modelo original"
        elif mode == "optimized":
            path = self.optimized_path
            label = "Exibindo: modelo otimizado"
        else:
            return

        if path is None or not path.is_file():
            return

        if self.glb_viewer.load_model(str(path)):
            self.current_view = mode
            self.view_status.setText(label)

    # ==========================================
    # OTIMIZAÇÃO
    # ==========================================

    def start_optimization(self):
        if self._is_running():
            return

        if self.source_path is None:
            return

        profile = self.profile_combo.currentData()

        self.report = None
        self.optimized_path = None
        self.last_export_dir = None

        self.metrics_label.setText(
            "Processamento em andamento..."
        )
        self.approval_status.setText(
            "Aguardando resultado do Blender."
        )
        self.export_status.setText(
            "Aguardando aprovação da otimização."
        )

        self.worker = OptimizationWorker(
            source_path=str(self.source_path),
            profile=profile,
            parent=self,
        )

        self.worker.status_changed.connect(
            self._set_status
        )
        self.worker.log_received.connect(
            self._on_log
        )
        self.worker.optimization_finished.connect(
            self._optimization_finished
        )
        self.worker.optimization_failed.connect(
            self._optimization_failed
        )
        self.worker.finished.connect(
            self._worker_finished
        )

        self.clock.start()
        self.elapsed_label.setText("Tempo: 00:00")
        self.clock_timer.start()

        self.progress_bar.setRange(0, 0)
        self.progress_status.setText(
            "Inicializando Blender..."
        )

        self._update_buttons()
        self.pipeline_event.emit(
            "running",
            {"source": str(self.source_path)},
        )
        self.worker.start()

    def _set_status(self, message):
        self.progress_status.setText(message)

    def _on_log(self, message):
        print("[OptimizationPage]", message)

    def _update_elapsed_time(self):
        if not self.clock.isValid():
            return

        seconds = self.clock.elapsed() // 1000
        minutes, seconds = divmod(seconds, 60)

        self.elapsed_label.setText(
            f"Tempo: {minutes:02d}:{seconds:02d}"
        )

    def _stop_clock(self):
        self._update_elapsed_time()
        self.clock_timer.stop()

    def _optimization_finished(self, report):
        self._stop_clock()

        self.report = report

        self.optimized_path = Path(
            report["output"]
        ).resolve()

        self.pipeline_event.emit(
            "awaiting_approval",
            {
                "model": str(self.optimized_path),
                "report": str(report["report_path"]),
            },
        )

        original = report["original_triangles"]
        optimized = report["optimized_triangles"]
        original_size = report["original_size_mb"]
        optimized_size = report["optimized_size_mb"]
        reduction = report["reduction_percent"]

        self.metrics_label.setText(
            f"Triângulos: {original:,} → {optimized:,}\n"
            f"Redução: {reduction}%\n"
            f"Tamanho: {original_size:.2f} MB "
            f"→ {optimized_size:.2f} MB\n"
            f"Perfil: {report['profile']}"
        )

        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)

        self.progress_status.setText(
            "Otimização concluída. "
            "Compare o resultado antes de aprovar."
        )
        self.approval_status.setText(
            "Aguardando aprovação visual."
        )

        self._show_model("optimized")
        self._update_buttons()

    def _optimization_failed(self, message):
        self._stop_clock()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        self.progress_status.setText(
            "Falha na otimização."
        )
        self.approval_status.setText(
            "Otimização não concluída."
        )

        QMessageBox.critical(
            self,
            "Erro no Blender",
            message,
        )

    def _worker_finished(self):
        worker = self.worker
        self.worker = None

        if worker is not None:
            worker.deleteLater()

        self._update_buttons()

    # ==========================================
    # APROVAÇÃO VISUAL
    # ==========================================

    def _save_approval(self, approved):
        if self._is_running() or self.report is None:
            return

        if self.report.get("status") != (
            "PENDING_VISUAL_APPROVAL"
        ):
            return

        report_path = Path(
            self.report["report_path"]
        )

        if not report_path.is_file():
            QMessageBox.critical(
                self,
                "Relatório não encontrado",
                str(report_path),
            )
            return

        status = (
            "APPROVED" if approved else "REJECTED"
        )

        temp_path = report_path.with_suffix(
            ".json.tmp"
        )

        try:
            data = json.loads(
                report_path.read_text(
                    encoding="utf-8"
                )
            )

            if data.get("status") != (
                "PENDING_VISUAL_APPROVAL"
            ):
                raise RuntimeError(
                    "O relatório já possui uma decisão."
                )

            data["status"] = status
            data["reviewed_at"] = (
                datetime.now().isoformat()
            )
            data["profile"] = self.report["profile"]

            temp_path.write_text(
                json.dumps(
                    data,
                    indent=2,
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            temp_path.replace(report_path)
            self.report["status"] = status

        except Exception as error:
            QMessageBox.critical(
                self,
                "Erro ao salvar decisão",
                str(error),
            )
            return

        self.pipeline_event.emit(
            "completed" if approved else "rejected",
            {
                "model": str(self.optimized_path),
                "report": str(report_path),
            },
        )

        if approved:
            self.approval_status.setText(
                "Otimização aprovada."
            )
            self.export_status.setText(
                "Modelo aprovado. Pronto para exportação."
            )
        else:
            self.approval_status.setText(
                "Otimização rejeitada. "
                "O GLB original foi preservado."
            )
            self.export_status.setText(
                "Exportação indisponível: resultado rejeitado."
            )

        self._update_buttons()

    # ==========================================
    # EXPORTAÇÃO PARA GODOT 4
    # ==========================================

    def start_godot_export(self):
        if self._is_running() or self.report is None:
            return

        if self.report.get("status") != "APPROVED":
            QMessageBox.warning(
                self,
                "Aprovação necessária",
                "Aprove a otimização antes de exportar.",
            )
            return

        report_path = self.report.get("report_path")

        if not report_path:
            QMessageBox.critical(
                self,
                "Relatório ausente",
                "Relatório da otimização não encontrado.",
            )
            return

        self.last_export_dir = None

        self.export_worker = GodotExportWorker(
            report_path,
            parent=self,
        )

        self.export_worker.status_changed.connect(
            self._set_export_status
        )
        self.export_worker.export_finished.connect(
            self._godot_export_finished
        )
        self.export_worker.export_failed.connect(
            self._godot_export_failed
        )
        self.export_worker.finished.connect(
            self._godot_export_worker_finished
        )

        self.export_status.setText(
            "Preparando exportação..."
        )

        self._update_buttons()

        self.export_event.emit(
            "running",
            {
                "source": str(self.source_path),
            },
        )

        self.export_worker.start()

    def _set_export_status(self, message):
        self.export_status.setText(message)

    
    def _godot_export_finished(self, result):
        # ==================================
        # Diagnóstico do resultado
        # ==================================

        print(
            "[GodotExport] Resultado recebido:",
            repr(result),
            flush=True,
        )

        if not isinstance(result, dict):
            self._godot_export_failed(
                "O worker retornou um resultado inválido.\n"
                f"Valor recebido: {result!r}"
            )
            return

        required_fields = [
            "export_dir",
            "validation_status",
            "triangles",
            "warnings",
        ]

        missing_fields = [
            field
            for field in required_fields
            if field not in result
        ]

        if missing_fields:
            self._godot_export_failed(
                "O resultado da exportação está incompleto.\n"
                f"Campos ausentes: {', '.join(missing_fields)}\n"
                f"Resultado recebido: {result!r}"
            )
            return

        # ==================================
        # Validar pasta de exportação
        # ==================================

        export_dir = Path(result["export_dir"])

        if not export_dir.is_dir():
            self._godot_export_failed(
                "A pasta de exportação não foi encontrada:\n"
                f"{export_dir}"
            )
            return

        self.last_export_dir = export_dir

        self.export_event.emit(
            "completed",
            {
                "source": str(self.source_path),
                "model": str(result["model"]),
                "manifest": str(result["manifest"]),
                "validation": str(export_dir / "validation.json"),
            },
        )

        # ==================================
        # Informações da exportação
        # ==================================

        status = result["validation_status"]
        triangles = result["triangles"]
        warnings = result["warnings"]

        if not isinstance(triangles, int):
            self._godot_export_failed(
                "Quantidade de triângulos inválida."
            )
            return

        if not isinstance(warnings, list):
            self._godot_export_failed(
                "Lista de avisos inválida."
            )
            return

        # ==================================
        # Atualizar interface
        # ==================================

        self.export_status.setText(
            "Exportação concluída! "
            f"Validação: {status} | "
            f"Triângulos: {triangles:,} | "
            f"Avisos: {len(warnings)}"
        )

        print(
            "[GodotExport] Exportação concluída:",
            str(self.last_export_dir),
            flush=True,
        )

        QMessageBox.information(
            self,
            "Exportação concluída",
            "Modelo preparado para Godot 4.\n\n"
            f"Pasta:\n{self.last_export_dir}\n\n"
            f"Validação: {status}\n"
            f"Triângulos: {triangles:,}\n"
            f"Avisos: {len(warnings)}",
        )


    def _godot_export_failed(self, message):
        self.export_event.emit(
            "failed",
            {
                "source": str(self.source_path) if self.source_path else "",
                "error": str(message),
            },
        )

        self.export_status.setText(
            "Falha na exportação."
        )

        QMessageBox.critical(
            self,
            "Erro na exportação",
            message,
        )

    def _godot_export_worker_finished(self):
        worker = self.export_worker
        self.export_worker = None

        if worker is not None:
            worker.deleteLater()

        self._update_buttons()

    def open_export_folder(self):
        if self.last_export_dir is None:
            return

        if not self.last_export_dir.is_dir():
            QMessageBox.warning(
                self,
                "Pasta não encontrada",
                str(self.last_export_dir),
            )
            return

        opened = QDesktopServices.openUrl(
            QUrl.fromLocalFile(
                str(self.last_export_dir)
            )
        )

        if not opened:
            QMessageBox.warning(
                self,
                "Não foi possível abrir a pasta",
                str(self.last_export_dir),
            )
