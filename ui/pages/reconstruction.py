import re
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QElapsedTimer, Signal
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QFrame,
    QPushButton,
    QLineEdit,
    QFileDialog,
    QProgressBar,
    QMessageBox,
    QSizePolicy,
    QScrollArea,
    QComboBox,
)

from agents.mesh_agent import OUTPUT_DIR
from ui.widgets.hunyuan_control import HunyuanControl
from ui.widgets.glb_viewer import GLBViewer
from ui.workers.mesh_worker import MeshGenerationWorker
from ui.theme import action
from ui.widgets.page_layout import AdaptiveRow


IMAGE_FILTER = "Imagens (*.png *.jpg *.jpeg *.webp)"


class ReconstructionPage(QWidget):
    
    model_ready = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.worker = None
        self.image_inputs = {}

        self.generation_clock = QElapsedTimer()
        self.generation_active = False
        self.generation_stage = "Aguardando geração"

        self._build_ui()

        self.ui_timer = QTimer(self)
        self.ui_timer.setInterval(1000)
        self.ui_timer.timeout.connect(
            self._update_generate_button
        )
        self.ui_timer.start()

        self._update_generate_button()

    def _build_ui(self):
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        page = QWidget()
        page.setObjectName("scrollContent")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 10, 0)
        layout.setSpacing(16)

        title = QLabel("Reconstrução 3D")
        title.setObjectName("pageTitle")

        description = QLabel(
            "Gere modelos tridimensionais usando "
            "o Hunyuan3D-2mv."
        )
        description.setStyleSheet(
            "color: #91A0B3; font-size: 13px;"
        )

        layout.addWidget(title)
        layout.addWidget(description)

        # ==================================
        # Servidor Hunyuan
        # ==================================

        server_card = self._create_card()

        server_layout = QVBoxLayout(server_card)
        server_layout.setContentsMargins(16, 16, 16, 16)
        server_layout.setSpacing(12)

        server_title = QLabel(
            "Servidor Hunyuan3D-2mv"
        )
        server_title.setStyleSheet(
            "font-size: 15px; font-weight: 600;"
            "border: none;"
        )

        self.hunyuan_control = HunyuanControl()

        server_layout.addWidget(server_title)
        server_layout.addWidget(self.hunyuan_control)

        layout.addWidget(server_card)

        # ==================================
        # Imagens e visualizador
        # ==================================

        content_layout = AdaptiveRow(page, breakpoint=820)
        content_layout.setSpacing(14)

        reference_card = self._create_card()

        reference_layout = QVBoxLayout(reference_card)
        reference_layout.setContentsMargins(14, 14, 14, 14)
        reference_layout.setSpacing(10)

        reference_title = QLabel(
            "Imagens de referência"
        )
        reference_title.setStyleSheet(
            "font-size: 15px; font-weight: 600;"
            "border: none;"
        )
        reference_layout.addWidget(reference_title)

        name_label = QLabel("Nome do personagem")
        name_label.setStyleSheet(
            "color: #ADB9CA; border: none;"
        )

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText(
            "Ex.: heroi_base"
        )
        self.name_input.setText("personagem")

        reference_layout.addWidget(name_label)
        reference_layout.addWidget(self.name_input)

        # ==================================
        # Configurações de qualidade
        # ==================================

        quality_label = QLabel("Qualidade da reconstrução")
        quality_label.setStyleSheet(
            "color: #ADB9CA; font-size: 12px; border: none;"
        )

        self.quality_combo = QComboBox()

        self.quality_combo.addItem(
            "Rápido — 5 passos / 256",
            (5, 256),
        )

        self.quality_combo.addItem(
            "Equilibrado — 20 passos / 256",
            (20, 256),
        )

        self.quality_combo.addItem(
            "Qualidade — 30 passos / 256",
            (30, 256),
        )

        self.quality_combo.addItem(
            "Detalhado — 40 passos / 256",
            (40, 256),
        )

        self.quality_combo.addItem(
            "Alta resolução — 30 passos / 384",
            (30, 384),
        )

        # Selecionar 20 passos por padrão
        self.quality_combo.setCurrentIndex(1)

        reference_layout.addWidget(quality_label)
        reference_layout.addWidget(self.quality_combo)

        self._add_image_selector(
            reference_layout,
            "principal",
            "Imagem principal *",
        )

        self._add_image_selector(
            reference_layout,
            "front",
            "Vista frontal",
        )

        self._add_image_selector(
            reference_layout,
            "back",
            "Vista traseira",
        )

        self._add_image_selector(
            reference_layout,
            "left",
            "Vista esquerda",
        )

        self._add_image_selector(
            reference_layout,
            "right",
            "Vista direita",
        )

        help_label = QLabel(
            "* Imagem principal obrigatória.\n"
            "As perspectivas adicionais são opcionais."
        )
        help_label.setWordWrap(True)
        help_label.setStyleSheet(
            "color: #91A0B3; font-size: 11px;"
            "border: none;"
        )

        reference_layout.addWidget(help_label)
        reference_layout.addStretch()

        viewer_card = self._create_card()

        viewer_layout = QVBoxLayout(viewer_card)
        viewer_layout.setContentsMargins(14, 14, 14, 14)
        viewer_layout.setSpacing(10)

        viewer_title = QLabel("Visualizador 3D")
        viewer_title.setStyleSheet(
            "font-size: 15px; font-weight: 600;"
            "border: none;"
        )

        self.glb_viewer = GLBViewer()

        viewer_layout.addWidget(viewer_title)
        viewer_layout.addWidget(self.glb_viewer, 1)

        reference_card.setSizePolicy(
            QSizePolicy.Expanding,
            QSizePolicy.Expanding,
        )

        viewer_card.setSizePolicy(
            QSizePolicy.Expanding,
            QSizePolicy.Expanding,
        )

        content_layout.addWidget(reference_card, 1)
        content_layout.addWidget(viewer_card, 1)

        layout.addLayout(content_layout, 1)

        # ==================================
        # Barra de progresso
        # ==================================

        progress_card = self._create_card()

        progress_layout = QVBoxLayout(progress_card)
        progress_layout.setContentsMargins(16, 14, 16, 14)
        progress_layout.setSpacing(10)

        progress_header = QHBoxLayout()

        progress_title = QLabel(
            "Progresso da modelagem"
        )
        progress_title.setStyleSheet(
            "font-size: 14px;"
            "font-weight: 600;"
            "border: none;"
        )

        self.progress_percent = QLabel("0%")
        self.progress_percent.setStyleSheet(
            "color: #E6AC69;"
            "font-size: 14px;"
            "font-weight: 700;"
            "border: none;"
        )

        progress_header.addWidget(progress_title)
        progress_header.addStretch()
        progress_header.addWidget(
            self.progress_percent
        )

        self.generation_progress = QProgressBar()
        self.generation_progress.setRange(0, 100)
        self.generation_progress.setValue(0)
        self.generation_progress.setTextVisible(False)
        self.generation_progress.setFixedHeight(12)

        self.generation_progress.setStyleSheet("""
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

        self.progress_status = QLabel(
            "Aguardando geração."
        )
        self.progress_status.setWordWrap(True)
        self.progress_status.setStyleSheet(
            "color: #91A0B3;"
            "font-size: 12px;"
            "border: none;"
        )

        progress_layout.addLayout(progress_header)
        progress_layout.addWidget(
            self.generation_progress
        )
        progress_layout.addWidget(
            self.progress_status
        )

        # ==================================
        # Informações da execução
        # ==================================

        info_layout = QHBoxLayout()
        info_layout.setSpacing(16)

        self.generation_info = QLabel(
            "Nenhuma geração iniciada."
        )
        self.generation_info.setWordWrap(True)
        self.generation_info.setStyleSheet(
            "color: #ADB9CA;"
            "font-size: 12px;"
            "border: none;"
        )

        self.elapsed_label = QLabel("Tempo: 00:00")
        self.elapsed_label.setStyleSheet(
            "color: #91A0B3;"
            "font-size: 12px;"
            "border: none;"
        )

        info_layout.addWidget(
            self.generation_info,
            1,
        )

        info_layout.addWidget(
            self.elapsed_label,
        )

        progress_layout.addLayout(info_layout)

        layout.addWidget(progress_card)

        # ==================================
        # Botão de geração
        # ==================================

        button_layout = QHBoxLayout()

        button_layout.addStretch()

        self.generate_button = QPushButton(
            "Gerar modelo 3D"
        )
        self.generate_button.setMinimumHeight(36)
        action(self.generate_button, tooltip="Reconstruir usando as imagens e a qualidade selecionadas.")
        self.generate_button.clicked.connect(
            self.start_generation
        )

        button_layout.addWidget(
            self.generate_button
        )

        layout.addLayout(button_layout)

        scroll.setWidget(page)
        outer_layout.addWidget(scroll)

    def _create_card(self):
        card = QFrame()
        card.setObjectName("reconstructionCard")

        card.setStyleSheet("""
            QFrame#reconstructionCard {
                background-color: #182331;
                border: 1px solid #344153;
                border-radius: 12px;
            }
        """)

        return card

    def _add_image_selector(
        self,
        layout,
        key,
        label_text,
    ):
        label = QLabel(label_text)
        label.setStyleSheet(
            "color: #ADB9CA;"
            "font-size: 12px;"
            "border: none;"
        )

        row = QHBoxLayout()
        row.setSpacing(6)

        field = QLineEdit()
        field.setPlaceholderText(
            "Selecione uma imagem..."
        )

        button = QPushButton("...")
        button.setFixedWidth(36)

        button.clicked.connect(
            lambda checked=False, name=key:
                self._browse_image(name)
        )

        row.addWidget(field, 1)
        row.addWidget(button)

        layout.addWidget(label)
        layout.addLayout(row)

        self.image_inputs[key] = field

    def _browse_image(self, key):
        initial_dir = Path.cwd() / "output"

        current = self.image_inputs[key].text().strip()

        if current:
            current_path = Path(current)
            if current_path.is_file():
                initial_dir = current_path.parent

        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar imagem",
            str(initial_dir),
            IMAGE_FILTER,
        )

        if filename:
            self.image_inputs[key].setText(
                filename
            )

    # ==================================
    # Validação
    # ==================================

    def _generation_running(self):
        return (
            self.worker is not None
            and self.worker.isRunning()
        )

    def _update_generate_button(self):
        self._update_elapsed_time()

        if self._generation_running():
            self.generate_button.setEnabled(False)
            self.generate_button.setText(
                "Gerando modelo..."
            )
            return

        ready = self.hunyuan_control.available
        comfy_active = (
            self.hunyuan_control.comfy_active
        )
        server_busy = (
            self.hunyuan_control.starting
            or self.hunyuan_control.stopping
        )

        can_generate = (
            ready
            and not comfy_active
            and not server_busy
        )

        self.generate_button.setEnabled(
            can_generate
        )

        self.generate_button.setText(
            "Gerar modelo 3D"
        )

        if not ready:
            tooltip = (
                "Inicie o Hunyuan3D primeiro."
            )
        elif comfy_active:
            tooltip = (
                "Encerre o ComfyUI antes "
                "de gerar o modelo."
            )
        elif server_busy:
            tooltip = (
                "Aguarde o servidor Hunyuan."
            )
        else:
            tooltip = (
                "Gerar modelo usando "
                "as imagens selecionadas."
            )

        self.generate_button.setToolTip(
            tooltip
        )

    def _get_generation_data(self):
        name = self.name_input.text().strip()

        if not re.fullmatch(
            r"[A-Za-z0-9_-]+",
            name,
        ):
            raise ValueError(
                "Use apenas letras, números, "
                "hífen e sublinhado no nome."
            )

        paths = {}

        for key, field in self.image_inputs.items():
            value = field.text().strip()

            if not value:
                paths[key] = None
                continue

            path = Path(value).resolve()

            if not path.is_file():
                raise FileNotFoundError(
                    f"Imagem '{key}' não encontrada:\n"
                    f"{path}"
                )

            if path.suffix.lower() not in (
                ".png", ".jpg", ".jpeg", ".webp"
            ):
                raise ValueError(
                    f"Formato inválido na imagem '{key}'."
                )

            paths[key] = str(path)

        if not paths["principal"]:
            raise ValueError(
                "Selecione a imagem principal."
            )

        return name, paths


    def _update_elapsed_time(self):
        """Atualiza o tempo decorrido da geração."""

        if not self.generation_active:
            return

        if not self.generation_clock.isValid():
            return

        elapsed_seconds = (
            self.generation_clock.elapsed() // 1000
        )

        hours, remainder = divmod(
            elapsed_seconds,
            3600,
        )

        minutes, seconds = divmod(
            remainder,
            60,
        )

        if hours:
            formatted = (
                f"{hours:02d}:"
                f"{minutes:02d}:"
                f"{seconds:02d}"
            )
        else:
            formatted = (
                f"{minutes:02d}:"
                f"{seconds:02d}"
            )

        self.elapsed_label.setText(
            f"Tempo: {formatted}"
        )


    # ==================================
    # Geração 3D
    # ==================================
    def start_generation(self):
        if self.worker is not None:
            return

        self._update_generate_button()

        if not self.generate_button.isEnabled():
            return

        try:
            name, paths = (
                self._get_generation_data()
            )
        except (
            ValueError,
            FileNotFoundError,
        ) as error:
            QMessageBox.warning(
                self,
                "Imagens inválidas",
                str(error),
            )
            return

        # Evita sobrescrever modelos anteriores
        # sem confirmação.
        output_dir = OUTPUT_DIR / name

        existing_files = [
            output_dir / "raw.glb",
            output_dir / "textured.glb",
            output_dir / "report.json",
        ]

        if any(
            path.exists()
            for path in existing_files
        ):
            answer = QMessageBox.question(
                self,
                "Arquivos existentes",
                "Já existem resultados para "
                f"'{name}'.\n\n"
                "Deseja substituí-los?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )

            if answer != QMessageBox.Yes:
                return

        steps, resolution = self.quality_combo.currentData()

        self.worker = MeshGenerationWorker(
            image_path=paths["principal"],
            name=name,
            front_path=paths["front"],
            back_path=paths["back"],
            left_path=paths["left"],
            right_path=paths["right"],
            steps=steps,
            octree_resolution=resolution,
            guidance_scale=5.0,
            parent=self,
        )

        self.worker.status_changed.connect(
            self.set_generation_status
        )

        self.worker.generation_finished.connect(
            self._generation_finished
        )

        self.worker.generation_failed.connect(
            self.fail_generation
        )

        self.worker.finished.connect(
            self._worker_finished
        )

        # Proíbe o encerramento do servidor
        # durante uma reconstrução.
        self.hunyuan_control.set_generation_busy(
            True
        )

        self.begin_generation()
        self._update_generate_button()

        self.worker.start()
   
    def begin_generation(self):
        """Inicia os indicadores da reconstrução."""

        self.generation_active = True
        self.generation_clock.start()

        self.generation_progress.setRange(0, 0)

        self.progress_percent.setText("...")

        self.progress_status.setText(
            "Preparando reconstrução..."
        )

        name = self.name_input.text().strip()

        steps, resolution = (
            self.quality_combo.currentData()
        )

        self.generation_info.setText(
            f"Personagem: {name}  |  "
            f"{steps} passos  |  "
            f"Resolução {resolution}"
        )

        self.elapsed_label.setText(
            "Tempo: 00:00"
        )

        self.progress_percent.setStyleSheet(
            "color: #E6AC69;"
            "font-size: 14px;"
            "font-weight: 700;"
            "border: none;"
        )

    def set_generation_status(self, message):
        """Apresenta a etapa atual enviada pelo worker."""

        self.generation_stage = message
        self.progress_status.setText(message)

    def update_generation_progress(
        self,
        step,
        total_steps,
    ):
        # Preparado para os callbacks reais.
        if total_steps <= 0:
            return

        step = max(
            0,
            min(step, total_steps),
        )

        percent = round(
            100 * step / total_steps
        )

        self.generation_progress.setRange(
            0, 100
        )
        self.generation_progress.setValue(
            percent
        )

        self.progress_percent.setText(
            f"{percent}%"
        )

        self.progress_status.setText(
            f"Inferência: passo "
            f"{step} de {total_steps}"
        )

    def set_exporting(self):
        self.generation_progress.setRange(0, 0)

        self.progress_percent.setText("...")

        self.progress_status.setText(
            "Extraindo e exportando a malha..."
        )

    
    def finish_generation(self):
        """Finaliza os indicadores após sucesso."""

        self._update_elapsed_time()
        self.generation_active = False

        self.generation_progress.setRange(0, 100)
        self.generation_progress.setValue(100)

        self.progress_percent.setText("100%")

        self.progress_status.setText(
            "Reconstrução concluída com sucesso."
        )

        self.progress_percent.setStyleSheet(
            "color: #65D6A0;"
            "font-size: 14px;"
            "font-weight: 700;"
            "border: none;"
        )


    def _generation_finished(self, report):
        model = (
            report.get("textured")
            or report.get("raw")
        )

        if not model:
            self.fail_generation(
                "O Hunyuan não retornou "
                "um arquivo GLB."
            )
            return

        model_path = Path(model)

        if not model_path.is_file():
            self.fail_generation(
                "O GLB retornado não foi encontrado."
            )
            return

        if not self.glb_viewer.load_model(
            str(model_path)
        ):
            self.fail_generation(
                "Não foi possível abrir o GLB."
            )
            return

        self.finish_generation()
        self.model_ready.emit(str(model_path))

        QMessageBox.information(
            self,
            "Reconstrução concluída",
            "Modelo gerado com sucesso!\n\n"
            f"Arquivo: {model_path.name}",
        )

    def fail_generation(self, message):
        self._update_elapsed_time()
        self.generation_active = False

        self.generation_progress.setRange(
            0, 100
        )

        self.generation_progress.setValue(0)

        self.progress_percent.setText(
            "ERRO"
        )

        self.progress_status.setText(
            message
        )

        print(
            "[ReconstructionPage] Erro:",
            message,
        )

        QMessageBox.critical(
            self,
            "Erro na reconstrução",
            message,
        )

    def _worker_finished(self):
        self.hunyuan_control.set_generation_busy(
            False
        )

        finished_worker = self.worker
        self.worker = None

        if finished_worker is not None:
            finished_worker.deleteLater()

        self._update_generate_button()
