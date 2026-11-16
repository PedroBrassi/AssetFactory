import sys

from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
    QMessageBox,
    QComboBox,
    QPushButton,
)

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtGui import QKeySequence, QShortcut, QIcon
from ui.theme import apply_theme
from ui.pages.dashboard import DashboardPage
from ui.pages.image_generation import ImageGenerationPage
from ui.pages.reconstruction import ReconstructionPage
from ui.pages.optimization import OptimizationPage
from ui.pages.perspectives import PerspectivesPage
from ui.pages.normalization import NormalizationPage
from ui.pages.diagnostics import DiagnosticsPage
from ui.pages.gpu import GpuPage, memory_text
from ui.pages.reference_import import ReferenceImportPage
from ui.pages.animation import AnimationPage
from ui.workers.gpu_monitor import GpuMonitor

from services.pipeline_manager import PipelineManager
from pathlib import Path

class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("AssetFactory")
        desktop_icon = Path(__file__).resolve().parents[1] / "tools/desktop/AssetFactory.ico"
        if desktop_icon.is_file():
            self.setWindowIcon(QIcon(str(desktop_icon)))
        self.resize(1360, 860)
        self.setMinimumSize(900, 600)

        # Inicializar os serviços antes da interface.
        self.pipeline_manager = PipelineManager()
        self.settings = QSettings(
            "AssetFactory",
            "AssetFactory",
        )
        self.active_asset_name = None

        self._setup_ui()
        self._apply_style()


    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)

        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ==================================
        # Barra lateral
        # ==================================

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)

        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(18, 24, 18, 24)
        sidebar_layout.setSpacing(14)

        brand_mark = QLabel("AF")
        brand_mark.setObjectName("brandMark")
        brand_mark.setAlignment(Qt.AlignCenter)
        brand_mark.setFixedSize(42, 42)
        self.brand_mark = brand_mark
        sidebar_layout.addWidget(brand_mark)

        logo = QLabel("AssetFactory")
        logo.setObjectName("logo")
        sidebar_layout.addWidget(logo)

        subtitle = QLabel("ESTÚDIO DE ASSETS 3D")
        subtitle.setObjectName("subtitle")
        sidebar_layout.addWidget(subtitle)

        self.navigation = QListWidget()
        self.navigation.setObjectName("navigation")

        page_names = [
            "Visão geral",
            "Gerar imagem",
            "Perspectivas",
            "Normalização",
            "Reconstrução 3D",
            "Otimização",
            "Diagnóstico",
            "GPU e VRAM",
            "Importar referência",
            "Animação",
        ]

        navigation_labels = [
            "Visão geral", "01   Gerar imagem", "02   Perspectivas",
            "03   Preparar imagens", "04   Reconstrução 3D",
            "05   Otimizar e exportar", "Diagnóstico", "GPU e VRAM", "Importar referência",
            "Animação · MIA / Rigify",
        ]
        self._page_hints = [
            "Acompanhe o ambiente e acesse as etapas de produção.",
            "Gere uma referência e aprove a imagem antes de continuar.",
            "Gere e aprove cada vista do seu ativo.",
            "Revise o fundo e o enquadramento antes da reconstrução.",
            "Transforme as imagens preparadas em um modelo 3D.",
            "Compare, aprove e exporte o modelo para Godot 4.",
            "Confira as dependências sem iniciar os servidores.",
            "Confira a VRAM livre e os processos antes de iniciar uma geração.",
            "Importe uma prancha e revise as vistas existentes e os acessórios.",
            "Gere um rig automático com MIA ou ajuste os pontos com Blender e Rigify.",
        ]
        for index, text in enumerate(navigation_labels):
            item = QListWidgetItem(text)
            item.setToolTip(f"{self._page_hints[index]} (Ctrl+{(index + 1) % 10})")
            self.navigation.addItem(item)
        self.navigation.setAccessibleName("Etapas de produção")
        sidebar_layout.addWidget(self.navigation)

        sidebar_footer = QLabel("PRODUÇÃO LOCAL  /  GODOT 4")
        sidebar_footer.setObjectName("eyebrow")
        sidebar_layout.addWidget(sidebar_footer)
        sidebar_hint = QLabel("Do conceito ao GLB,\ncom revisão em cada etapa.")
        sidebar_hint.setObjectName("sidebarHint")
        sidebar_hint.setWordWrap(True)
        sidebar_layout.addWidget(sidebar_hint)
        shortcuts_hint = QLabel("Ctrl + 1–9 para navegar")
        shortcuts_hint.setObjectName("sidebarHint")
        sidebar_layout.addWidget(shortcuts_hint)
        self.sidebar_footer_labels = (sidebar_footer, sidebar_hint, shortcuts_hint)

        # ==================================
        # Conteúdo principal
        # ==================================

        content = QFrame()
        content.setObjectName("content")

        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(28, 24, 24, 24)
        content_layout.setSpacing(22)

        # ==================================
        # Gerenciamento de ativos
        # ==================================

        asset_frame = QFrame()
        asset_frame.setObjectName("assetToolbar")
        asset_toolbar = QHBoxLayout(asset_frame)
        asset_toolbar.setContentsMargins(16, 12, 16, 12)
        asset_toolbar.setSpacing(12)

        asset_label = QLabel("PROJETO ATUAL")
        asset_label.setObjectName("eyebrow")

        self.asset_selector = QComboBox()
        self.asset_selector.setMinimumWidth(140)
        self.asset_selector.setMinimumHeight(34)
        self.asset_selector.setPlaceholderText("Comece em Gerar imagem")
        self.asset_selector.setAccessibleName("Ativo atual")
        self.asset_selector.setToolTip("Selecione um projeto local para retomar o trabalho.")

        self.refresh_assets_button = QPushButton(
            "Atualizar"
        )
        self.refresh_assets_button.setToolTip("Atualizar a lista de projetos locais.")

        self.refresh_assets_button.clicked.connect(
            self.refresh_assets
        )

        asset_toolbar.addWidget(asset_label)
        asset_toolbar.addWidget(self.asset_selector, 1)
        asset_toolbar.addWidget(self.refresh_assets_button)

        content_layout.addWidget(asset_frame)


        self.pages = QStackedWidget()

        # Uma página para cada item do menu.
        for page_name in page_names:
            if page_name == "Visão geral":
                page = DashboardPage()
                page.navigate_requested.connect(self.navigation.setCurrentRow)

            elif page_name == "Gerar imagem":
                page = ImageGenerationPage()
                self.image_generation_page = page

            elif page_name == "Reconstrução 3D":
                page = ReconstructionPage()
                self.reconstruction_page = page
            
            elif page_name == "Otimização":
                page = OptimizationPage()
                self.optimization_page = page

            elif page_name == "Perspectivas":
                page = PerspectivesPage()
                self.perspectives_page = page

            elif page_name == "Normalização":
                page = NormalizationPage()
                self.normalization_page = page

            elif page_name == "Diagnóstico":
                page = DiagnosticsPage()
                self.diagnostics_page = page

            elif page_name == "GPU e VRAM":
                page = GpuPage()
                self.gpu_page = page
                page.navigate_requested.connect(self.navigation.setCurrentRow)

            elif page_name == "Importar referência":
                page = ReferenceImportPage()
                self.reference_import_page = page
                page.asset_saved.connect(lambda name: self.refresh_assets(select_name=name))
                page.references_approved.connect(self._on_imported_references)

            elif page_name == "Animação":
                page = AnimationPage()
                self.animation_page = page

            else:
                page = self._create_placeholder_page(
                    page_name
                )

            self.pages.addWidget(page)

        content_layout.addWidget(self.pages)

        layout.addWidget(sidebar)
        layout.addWidget(content, stretch=1)

        # ==================================
        # Navegação
        # ==================================

        self.navigation.currentRowChanged.connect(
            self.pages.setCurrentIndex
        )
        self.navigation.currentRowChanged.connect(self._update_navigation_hint)
        self._navigation_shortcuts = []
        for index in range(len(page_names)):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{(index + 1) % 10}"), self)
            shortcut.activated.connect(lambda index=index: self.navigation.setCurrentRow(index))
            self._navigation_shortcuts.append(shortcut)

        self.navigation.setCurrentRow(0)
        self.reconstruction_page.model_ready.connect(
            self.open_model_for_optimization
        )

        self.asset_selector.currentIndexChanged.connect(
            self._on_asset_changed
        )
        
        self.refresh_assets()

        self.optimization_page.pipeline_event.connect(
            self._on_optimization_event
        )

        self.optimization_page.export_event.connect(
            self._on_export_event
        )

        self.perspectives_page.perspectives_ready.connect(
            self._on_perspectives_ready
        )

        self.image_generation_page.reference_approved.connect(
            self._on_reference_approved
        )

        self.normalization_page.stage_event.connect(
            self._on_preparation_event
        )

        self.normalization_page.images_ready.connect(
            self._on_prepared_images_ready
        )

        self.gpu_status_button = QPushButton("GPU: verificando…")
        self.gpu_status_button.setAccessibleName("Abrir monitoramento de GPU e VRAM")
        self.gpu_status_button.clicked.connect(lambda: self.navigation.setCurrentRow(7))
        self.statusBar().addPermanentWidget(self.gpu_status_button)
        self.gpu_monitor = GpuMonitor(self)
        self.gpu_monitor.snapshot_ready.connect(self._on_gpu_snapshot)
        self.gpu_monitor.busy_changed.connect(lambda busy: self.gpu_page.refresh_button.setEnabled(not busy))
        self.gpu_page.refresh_requested.connect(self.gpu_monitor.refresh)
        self.gpu_monitor.start()

    def _on_gpu_snapshot(self, snapshot):
        comfy = self.image_generation_page.comfy_control
        hunyuan = self.reconstruction_page.hunyuan_control
        advice = self.gpu_page.set_snapshot(snapshot, comfy.available or comfy.starting, hunyuan.available or hunyuan.starting)
        if snapshot.devices:
            device = max(snapshot.devices, key=lambda d: d.memory_percent if d.memory_percent is not None else -1)
            utilization = f"{device.utilization:.0f}%" if device.utilization is not None else "—"
            text = f"GPU {device.index} · VRAM {memory_text(device.used_mib)}/{memory_text(device.total_mib)} · uso {utilization}"
        else:
            text = "GPU · leitura indisponível"
        if advice.level == "warning":
            text = "Atenção · " + text
        self.gpu_status_button.setText(text)
        self.gpu_status_button.setToolTip(advice.text + "\nClique para ver todas as GPUs e os processos.")
        color = "#F3CB8C" if advice.level == "warning" else "#A5F0E4" if advice.level == "ok" else "#AAB9CF"
        self.gpu_status_button.setStyleSheet(f"padding: 3px 10px; color: {color};")

    def fix_initial_window_geometry(self):
        """
        Corrige a posição inicial da janela e força
        a atualização visual após sua exibição.
        """
        screen = self.screen()

        if screen is None:
            screen = QApplication.primaryScreen()

        if screen is None:
            return

        available = screen.availableGeometry()

        # Mantém a janela dentro da área utilizável
        # do monitor, respeitando a barra de tarefas.
        width = min(1360, max(600, available.width() - 40))
        height = min(860, max(450, available.height() - 60))

        x = available.x() + (available.width() - width) // 2
        y = available.y() + (available.height() - height) // 2

        self.setGeometry(x, y, width, height)

        # Redimensionamento mínimo para forçar o Qt/Windows
        # a atualizar a moldura, já que um redimensionamento
        # manual está fazendo os botões reaparecerem.
        self.resize(width - 1, height)
        self.resize(width, height)

        print(
            "[AssetFactory] Geometria inicial:",
            self.geometry(),
            flush=True,
        )


    def _create_placeholder_page(self, page_name):
        """Cria páginas ainda não implementadas."""

        page = QWidget()
        page_layout = QVBoxLayout(page)

        title = QLabel(page_name)
        title.setObjectName("pageTitle")

        description = QLabel(
            "Esta funcionalidade será integrada ao pipeline."
        )
        description.setObjectName("pageDescription")

        page_layout.addWidget(title)
        page_layout.addWidget(description)
        page_layout.addStretch()

        return page


    def open_model_for_optimization(self, model_path):
        """
        Recebe o GLB produzido pelo Hunyuan3D
        e abre automaticamente a página de otimização.
        """
        from pathlib import Path

        path = Path(model_path).resolve()

        if not path.is_file():
            QMessageBox.warning(
                self,
                "Modelo não encontrado",
                f"O GLB não existe:\n{path}",
            )
            return False

        if path.suffix.lower() != ".glb":
            QMessageBox.warning(
                self,
                "Formato inválido",
                "O arquivo deve ser um GLB.",
            )
            return False

        # Reutiliza a validação e o carregamento
        # já implementados na OptimizationPage.
        if not self.optimization_page.load_source(str(path)):
            return False

        try:
            self.pipeline_manager.register_model(
                name=path.parent.name,
                model_path=str(path),
            )
        except Exception as error:
            QMessageBox.warning(
                self,
                "Registro do pipeline",
                "O modelo foi carregado, mas não foi "
                f"possível registrar seu estado:\n{error}",
            )

        # Seleciona a página correspondente no menu.
        self.navigation.setCurrentRow(
            self.pages.indexOf(self.optimization_page)
        )

        self.refresh_assets(
            select_name=path.parent.name
        )

        return True


    def refresh_assets(self, select_name=None):
        """
        Atualiza a lista de ativos registrados.

        Preserva a seleção atual ou recupera
        o último ativo utilizado.
        """
        current = self.asset_selector.currentData()

        preferred = (
            select_name
            or current
            or self.settings.value(
                "last_asset",
                "",
                type=str,
            )
        )

        assets = self.pipeline_manager.list_assets()

        self.asset_selector.blockSignals(True)
        self.asset_selector.clear()

        for asset in assets:
            name = asset["name"]
            self.asset_selector.addItem(name, name)

        self.asset_selector.blockSignals(False)

        if not assets:
            self.active_asset_name = None
            return

        names = [asset["name"] for asset in assets]

        if preferred not in names:
            preferred = names[0]

        index = self.asset_selector.findData(preferred)

        self.asset_selector.blockSignals(True)
        self.asset_selector.setCurrentIndex(index)
        self.asset_selector.blockSignals(False)

        self._on_asset_changed()


    def _on_asset_changed(self, index=None):
        """
        Recupera o projeto selecionado e
        carrega seu último GLB registrado.
        """
        name = self.asset_selector.currentData()

        if not name:
            return

        # Não trocar de projeto enquanto houver
        # processamento assíncrono em andamento.
        if (
            self.reconstruction_page._generation_running()
            or self.optimization_page._is_running()
            or self.reference_import_page.is_busy()
            or self.normalization_page.is_busy()
            or (getattr(self, "animation_page", None) and self.animation_page.is_busy())
        ):
            QMessageBox.warning(
                self,
                "Processamento em andamento",
                "Aguarde o processamento terminar "
                "antes de trocar de ativo.",
            )

            previous_index = (
                self.asset_selector.findData(
                    self.active_asset_name
                )
            )

            self.asset_selector.blockSignals(True)
            self.asset_selector.setCurrentIndex(
                previous_index
            )
            self.asset_selector.blockSignals(False)
            return

        try:
            state = self.pipeline_manager.load_asset(name)

        except Exception as error:
            QMessageBox.warning(
                self,
                "Erro ao carregar projeto",
                str(error),
            )
            return

        # Caminho registrado na reconstrução.
        reconstruction = state["stages"]["reconstruction"]

        model_path = reconstruction.get(
            "files", {}
        ).get("model")

        if model_path:
            model = Path(model_path).resolve()

            if self.optimization_page.load_source(str(model)):
                # Recupera a otimização e exportação
                # associadas ao ativo selecionado.
                self.optimization_page.restore_pipeline_results(
                    state
                )

                self.navigation.setCurrentRow(
                    self.pages.indexOf(
                        self.optimization_page
                    )
                )

            else:
                QMessageBox.warning(
                    self,
                    "Modelo não localizado",
                    f"O projeto existe, mas o GLB "
                    f"registrado não foi encontrado:\n{model}",
                )

        self.active_asset_name = name

        self.settings.setValue(
            "last_asset",
            name,
        )

        print(
            "[AssetFactory] Ativo selecionado:",
            name,
        )

        if not self.perspectives_page.set_asset(name):
            QMessageBox.warning(
                self,
                "Geração em andamento",
                "Aguarde a perspectiva atual terminar.",
            )
            return

        if not self.normalization_page.set_asset(name):
            QMessageBox.warning(
                self,
                "Preparação em andamento",
                "Aguarde a preparação atual terminar.",
            )
            return

        self.reference_import_page.set_asset(name)
        self.animation_page.set_asset(name)

    def _on_imported_references(self, name):
        self.refresh_assets(select_name=name)
        self.navigation.setCurrentRow(self.pages.indexOf(self.normalization_page))
        if self.normalization_page.asset_name == name:
            self.normalization_page.start_automatic_preparation()

    def _on_optimization_event(self, status, data):
        """
        Registra no pipeline os eventos emitidos
        pela página de otimização.
        """
        try:
            source = self.optimization_page.source_path

            if source is None:
                raise ValueError(
                    "Nenhum modelo de origem selecionado."
                )

            output_root = (
                Path(__file__).resolve().parents[1]
                / "output"
            ).resolve()

            source = Path(source).resolve()
            relative = source.relative_to(output_root)

            if len(relative.parts) < 2:
                raise ValueError(
                    "O modelo não pertence a um ativo."
                )

            name = relative.parts[0]

            if status == "running":
                files = None

            elif status in (
                "awaiting_approval",
                "completed",
            ):
                files = {
                    "model": data["model"],
                    "report": data["report"],
                }

            else:
                files = None

            self.pipeline_manager.update_stage(
                name=name,
                stage="optimization",
                status=status,
                files=files,
                error=data.get("error"),
            )

            print(
                "[PipelineManager]",
                name,
                "optimization:",
                status,
            )

        except Exception as error:
            print(
                "[PipelineManager] Falha ao registrar otimização:",
                error,
            )

            QMessageBox.warning(
                self,
                "Estado do pipeline",
                "A operação principal não foi desfeita, "
                "mas houve uma falha ao registrar seu estado:\n"
                f"{error}",
            )


    def _on_export_event(self, status, data):
        """
        Registra o estado da exportação para Godot 4.
        """
        try:
            source = Path(data["source"]).resolve()

            output_root = (
                Path(__file__).resolve().parents[1]
                / "output"
            ).resolve()

            relative = source.relative_to(output_root)

            if len(relative.parts) < 2:
                raise ValueError(
                    "Origem fora da estrutura de ativos."
                )

            name = relative.parts[0]

            files = None

            if status == "completed":
                files = {
                    "model": data["model"],
                    "manifest": data["manifest"],
                    "validation": data["validation"],
                }

            self.pipeline_manager.update_stage(
                name=name,
                stage="export",
                status=status,
                files=files,
                error=data.get("error"),
            )

            print(
                "[PipelineManager]",
                name,
                "export:",
                status,
            )

        except Exception as error:
            print(
                "[PipelineManager] Erro ao registrar exportação:",
                error,
            )

            QMessageBox.warning(
                self,
                "Registro da exportação",
                "Não foi possível atualizar "
                "o estado persistente:\n"
                f"{error}",
            )


    def closeEvent(self, event):
        if getattr(self, "animation_page", None) and self.animation_page.is_busy():
            QMessageBox.warning(self, "Animação em andamento", "Aguarde a criação do projeto ou do rig terminar.")
            event.ignore()
            return
        # 1. Impedir o fechamento durante trabalhos ativos.
        for index in range(self.pages.count()):
            page = self.pages.widget(index)

            if isinstance(page, ReconstructionPage):
                if page._generation_running():
                    QMessageBox.warning(
                        self,
                        "Reconstrução em andamento",
                        "Aguarde a reconstrução 3D terminar "
                        "antes de fechar o AssetFactory.",
                    )
                    event.ignore()
                    return

            if isinstance(page, OptimizationPage):
                if page._is_running():
                    QMessageBox.warning(
                        self,
                        "Processamento em andamento",
                        "Aguarde a otimização ou exportação "
                        "terminar antes de fechar o AssetFactory.",
                    )
                    event.ignore()
                    return

        if self.perspectives_page.is_busy():
            QMessageBox.warning(
                self,
                "Perspectiva em andamento",
                "Aguarde a geração FLUX terminar.",
            )
            event.ignore()
            return

        if self.normalization_page.is_busy():
            QMessageBox.warning(
                self,
                "Preparação em andamento",
                "Aguarde a preparação das imagens terminar.",
            )
            event.ignore()
            return

        if (
            self.image_generation_page.worker is not None
            and self.image_generation_page.worker.isRunning()
        ):
            QMessageBox.warning(
                self,
                "Geração em andamento",
                "Aguarde a geração SDXL terminar "
                "antes de fechar o AssetFactory.",
            )
            event.ignore()
            return

        # Só iniciar o encerramento após validar todos os trabalhos ativos.
        reference_import = getattr(self, "reference_import_page", None)
        if reference_import is not None and reference_import.is_busy():
            QMessageBox.warning(self, "Importação em andamento", "Aguarde a leitura ou gravação da prancha terminar.")
            event.ignore()
            return

        diagnostics = getattr(self, "diagnostics_page", None)
        if diagnostics is not None and diagnostics.is_busy():
            diagnostics.cancel_checks()
            event.ignore()
            return

        gpu_monitor = getattr(self, "gpu_monitor", None)
        if gpu_monitor is not None and not gpu_monitor.shutdown():
            self.statusBar().showMessage("Finalizando a leitura da GPU. Aguarde e feche novamente.")
            event.ignore()
            return

        controls = [self.image_generation_page.comfy_control]
        controls.extend(
            self.pages.widget(index).hunyuan_control
            for index in range(self.pages.count())
            if isinstance(self.pages.widget(index), ReconstructionPage)
        )
        for control in controls:
            if not control.shutdown():
                # O fechamento foi recusado: manter a interface operacional.
                for item in controls:
                    item.resume_status_monitor()
                if gpu_monitor is not None:
                    gpu_monitor.start()
                QMessageBox.warning(
                    self,
                    "Encerramento em andamento",
                    "Não foi possível finalizar os processos dos servidores "
                    "com segurança. Tente fechar novamente.",
                )
                event.ignore()
                return

        # 3. Permitir o encerramento normal.
        super().closeEvent(event)


    def _apply_style(self):
        apply_theme(self)

    def _update_navigation_hint(self, index):
        if 0 <= index < len(self._page_hints):
            self.statusBar().showMessage(self._page_hints[index])

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.height() < 720
        if hasattr(self, "brand_mark"):
            self.brand_mark.setVisible(not compact)
            for label in self.sidebar_footer_labels:
                label.setVisible(not compact)
  
    def _on_perspectives_ready(self, name, files):
        """
        Registra as perspectivas aprovadas
        e abre a página Normalização.
        """
        try:
            required = ("front", "back", "left")

            for view in required:
                path = files.get(view)

                if not path or not Path(path).is_file():
                    raise FileNotFoundError(
                        f"Vista obrigatória ausente: {view}"
                    )

            if self.normalization_page.is_busy():
                raise RuntimeError(
                    "Existe uma preparação de imagens em andamento."
                )

            self.pipeline_manager.update_stage(
                name=name,
                stage="perspectives",
                status="completed",
                files=files,
            )

            if not self.normalization_page.set_asset(name):
                raise RuntimeError(
                    "Não foi possível selecionar o ativo "
                    "na página Normalização."
                )

            self.navigation.setCurrentRow(
                self.pages.indexOf(
                    self.normalization_page
                )
            )

            print(
                "[PipelineManager]",
                name,
                "perspectives: completed",
                flush=True,
            )

            print(
                "[AssetFactory] Perspectivas enviadas "
                "para Normalização.",
                flush=True,
            )

        except Exception as error:
            QMessageBox.warning(
                self,
                "Integração das perspectivas",
                str(error),
            )

    def _on_reference_approved(self, name, image_path):
        """Registra a referência e abre as perspectivas."""
        try:
            self.pipeline_manager.update_stage(
                name=name,
                stage="image",
                status="completed",
                files={"reference": image_path},
            )

            self.refresh_assets(select_name=name)

            if not self.perspectives_page.set_asset(name):
                raise RuntimeError(
                    "Existe uma perspectiva sendo gerada."
                )

            self.navigation.setCurrentRow(
                self.pages.indexOf(self.perspectives_page)
            )

            print(
                "[PipelineManager]",
                name,
                "image: completed",
            )

        except Exception as error:
            QMessageBox.warning(
                self,
                "Integração de imagens",
                "A referência foi aprovada, mas não foi "
                "possível atualizar o fluxo:\n"
                f"{error}",
            )


    def _on_preparation_event(self, name, status, data):
        try:
            from services.preparation_review import protected_asset
            if protected_asset(self.pipeline_manager, name):
                return
            files = None

            if status in (
                "awaiting_approval",
                "completed",
            ):
                files = data

            self.pipeline_manager.update_stage(
                name=name,
                stage="preparation",
                status=status,
                files=files,
                error=data.get("error"),
            )

            print(
                "[PipelineManager]",
                name,
                "preparation:",
                status,
            )

        except Exception as error:
            QMessageBox.warning(
                self,
                "Registro da preparação",
                str(error),
            )

    def _on_prepared_images_ready(self, name, files):
        """
        Preenche a página de reconstrução
        com as imagens normalizadas.
        Não inicia a reconstrução automaticamente.
        """
        page = self.reconstruction_page

        if page._generation_running():
            QMessageBox.warning(
                self,
                "Reconstrução em andamento",
                "Aguarde a reconstrução atual terminar.",
            )
            return

        front = files.get("front")

        if not front or not Path(front).is_file():
            QMessageBox.warning(
                self,
                "Imagem frontal ausente",
                "A preparação não retornou uma vista frontal.",
            )
            return

        self.refresh_assets(select_name=name)
        page.name_input.setText(name)

        # O Hunyuan usa uma imagem principal obrigatória.
        page.image_inputs["principal"].setText(front)

        for key in ("front", "back", "left", "right"):
            path = files.get(key)

            page.image_inputs[key].setText(
                str(path) if path else ""
            )

        self.navigation.setCurrentRow(
            self.pages.indexOf(page)
        )

        print(
            "[AssetFactory]",
            name,
            "imagens enviadas ao Hunyuan3D.",
        )


def main():
    print(
        "[AssetFactory] Inicializando aplicação...",
        flush=True,
    )

    app = QApplication(sys.argv)

    window = MainWindow()
    window.show()
    QTimer.singleShot(0, window.fix_initial_window_geometry)

    print(
        "[AssetFactory] Janela apresentada.",
        flush=True,
    )

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
