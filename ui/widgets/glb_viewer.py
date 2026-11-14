
import json
import sys
import threading
import time

from http.server import (
    SimpleHTTPRequestHandler,
    ThreadingHTTPServer,
)
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


WEB_DIR = Path(__file__).resolve().parent / "web"

REQUIRED_FILES = (
    "viewer.html",
    "three.module.js",
    "OrbitControls.js",
    "GLTFLoader.js",
    "BufferGeometryUtils.js",
)

VIEWER_TIMEOUT_MS = 15000
VIEWER_CHECK_INTERVAL_MS = 200


class ViewerHTTPServer(ThreadingHTTPServer):
    """
    Servidor HTTP exclusivo do visualizador.

    Disponibiliza somente os arquivos permitidos
    e o modelo GLB selecionado.
    """

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, handler):
        super().__init__(address, handler)

        self.model_path = None
        self.model_lock = threading.Lock()

    def set_model(self, path):
        with self.model_lock:
            self.model_path = path

    def get_model(self):
        with self.model_lock:
            return self.model_path


class ViewerHandler(SimpleHTTPRequestHandler):
    """
    Atende apenas os arquivos do Three.js
    e o modelo GLB selecionado.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(
            *args,
            directory=str(WEB_DIR),
            **kwargs,
        )

    def log_message(self, format_string, *args):
        # Mantemos os logs HTTP desabilitados
        # para não poluir o PowerShell.
        pass

    def do_GET(self):
        path = urlsplit(self.path).path

        if path == "/model.glb":
            self._serve_model()
            return

        allowed = {
            "/viewer.html",
            "/three.module.js",
            "/OrbitControls.js",
            "/GLTFLoader.js",
            "/BufferGeometryUtils.js",
        }

        if path not in allowed:
            self.send_error(
                404,
                "Recurso nao permitido",
            )
            return

        super().do_GET()

    def _serve_model(self):
        model = self.server.get_model()

        if model is None:
            self.send_error(
                404,
                "Nenhum modelo selecionado",
            )
            return

        if not model.is_file():
            self.send_error(
                404,
                "Modelo nao encontrado",
            )
            return

        try:
            # O arquivo permanece aberto enquanto
            # seus dados são enviados.
            with model.open("rb") as source:
                size = model.stat().st_size

                self.send_response(200)

                self.send_header(
                    "Content-Type",
                    "model/gltf-binary",
                )

                self.send_header(
                    "Content-Length",
                    str(size),
                )

                self.send_header(
                    "Cache-Control",
                    "no-store",
                )

                self.send_header(
                    "X-Content-Type-Options",
                    "nosniff",
                )

                self.end_headers()

                while True:
                    chunk = source.read(
                        1024 * 1024
                    )

                    if not chunk:
                        break

                    self.wfile.write(chunk)

        except (
            BrokenPipeError,
            ConnectionResetError,
        ):
            pass

        except OSError as error:
            print(
                "[GLBViewer] Erro ao servir GLB:",
                error,
            )

    def end_headers(self):
        self.send_header(
            "Cache-Control",
            "no-store",
        )
        super().end_headers()


class DebugWebPage(QWebEnginePage):
    """
    Exibe mensagens JavaScript no PowerShell.
    """

    def javaScriptConsoleMessage(
        self,
        level,
        message,
        line_number,
        source_id,
    ):
        print(
            "[GLB JS] "
            f"{source_id}:{line_number}: "
            f"{message}",
            flush=True,
        )


class GLBViewer(QWidget):
    """
    Visualizador GLB integrado ao AssetFactory.

    Recursos:
    - Carregamento local de GLB
    - Three.js dentro do Qt WebEngine
    - Rotação e zoom
    - Centralização automática
    - Visualização wireframe
    - Diagnóstico de inicialização
    """

    def __init__(self, parent=None):
        super().__init__(parent)

        self.model_path = None

        self.page_loaded = False
        self.html_loaded = False

        self.wireframe_enabled = False

        self._server_closed = False
        self._closing = False
        self._viewer_checks = 0

        self._max_viewer_checks = max(
            1,
            VIEWER_TIMEOUT_MS
            // VIEWER_CHECK_INTERVAL_MS,
        )

        self._validate_files()
        self._start_server()
        self._build_ui()

        app = QApplication.instance()

        if app is not None:
            app.aboutToQuit.connect(
                self._shutdown_server
            )

    # =====================================
    # Inicialização
    # =====================================

    def _validate_files(self):
        missing = []

        for filename in REQUIRED_FILES:
            path = WEB_DIR / filename

            if not path.is_file():
                missing.append(filename)

        if missing:
            raise FileNotFoundError(
                "Arquivos do visualizador ausentes: "
                + ", ".join(missing)
            )

    def _start_server(self):
        self.server = ViewerHTTPServer(
            ("127.0.0.1", 0),
            ViewerHandler,
        )

        self.server_thread = threading.Thread(
            target=self.server.serve_forever,
            name="AssetFactoryGLBServer",
            daemon=True,
        )

        self.server_thread.start()

        self.base_url = (
            "http://127.0.0.1:"
            f"{self.server.server_port}"
        )

        print(
            "[GLBViewer] Servidor local:",
            self.base_url,
        )

    def _build_ui(self):
        layout = QVBoxLayout(self)

        layout.setContentsMargins(
            0, 0, 0, 0
        )

        layout.setSpacing(10)

        # ---------------------------------
        # Controles
        # ---------------------------------

        controls = QHBoxLayout()
        controls.setSpacing(8)

        self.open_button = QPushButton(
            "Abrir GLB"
        )

        self.reset_button = QPushButton(
            "Centralizar"
        )

        self.wireframe_button = QPushButton(
            "Wireframe"
        )

        self.wireframe_button.setCheckable(True)

        self.open_button.clicked.connect(
            self._select_model
        )

        self.reset_button.clicked.connect(
            self.reset_camera
        )

        self.wireframe_button.toggled.connect(
            self.set_wireframe
        )

        controls.addWidget(
            self.open_button
        )

        controls.addWidget(
            self.reset_button
        )

        controls.addWidget(
            self.wireframe_button
        )

        controls.addStretch()

        layout.addLayout(controls)

        # ---------------------------------
        # WebEngine
        # ---------------------------------

        self.web = QWebEngineView(self)

        self.web.setPage(
            DebugWebPage(self.web)
        )

        self.web.setMinimumHeight(200)

        self.web.loadFinished.connect(
            self._on_page_loaded
        )

        layout.addWidget(
            self.web,
            1,
        )

        # ---------------------------------
        # Informações
        # ---------------------------------

        self.model_label = QLabel(
            "Inicializando visualizador 3D..."
        )

        self.model_label.setWordWrap(True)

        self.model_label.setStyleSheet(
            "color: #91A0B3;"
            "font-size: 11px;"
        )

        layout.addWidget(
            self.model_label
        )

        self._update_buttons()

        self.web.setUrl(
            QUrl(
                self.base_url
                + "/viewer.html"
            )
        )

    def _update_buttons(self):
        if not hasattr(self, "open_button"):
            return

        self.open_button.setEnabled(
            self.page_loaded
        )

        self.reset_button.setEnabled(
            self.page_loaded
            and self.model_path is not None
        )

        self.wireframe_button.setEnabled(
            self.page_loaded
            and self.model_path is not None
        )

    # =====================================
    # Carregamento HTML / JavaScript
    # =====================================

    def _on_page_loaded(self, success):
        if self._closing:
            return

        self.html_loaded = success

        if not success:
            self.page_loaded = False

            self.model_label.setText(
                "Erro ao abrir a página 3D."
            )

            self._update_buttons()

            print(
                "[GLBViewer] Falha ao carregar HTML."
            )
            return

        print(
            "[GLBViewer] HTML carregado. "
            "Aguardando Three.js..."
        )

        self._viewer_checks = 0

        self._wait_for_viewer()

    def _wait_for_viewer(self):
        if self._closing:
            return

        if self.page_loaded:
            return

        if self._viewer_checks >= (
            self._max_viewer_checks
        ):
            self.model_label.setText(
                "Falha ao inicializar Three.js. "
                "Consulte os logs [GLB JS]."
            )

            print(
                "[GLBViewer] Tempo limite "
                "de inicialização atingido."
            )

            self._update_buttons()
            return

        self._viewer_checks += 1

        script = """
        (
            window.viewerReady === true &&
            typeof window.loadModel === "function" &&
            typeof window.resetCamera === "function" &&
            typeof window.setWireframe === "function"
        )
        """

        self.web.page().runJavaScript(
            script,
            self._on_viewer_ready,
        )

    def _on_viewer_ready(self, ready):
        if self._closing:
            return

        if ready:
            self.page_loaded = True

            print(
                "[GLBViewer] Three.js inicializado."
            )

            if self.model_path is None:
                self.model_label.setText(
                    "Selecione um arquivo GLB."
                )

            self._update_buttons()

            if self.model_path is not None:
                self._send_model_to_page()

            return

        QTimer.singleShot(
            VIEWER_CHECK_INTERVAL_MS,
            self,
            self._wait_for_viewer,
        )

    # =====================================
    # Seleção de modelos
    # =====================================

    def _select_model(self):
        initial_dir = (
            self.model_path.parent
            if self.model_path
            else Path.cwd() / "output"
        )

        filename, _ = (
            QFileDialog.getOpenFileName(
                self,
                "Selecionar modelo 3D",
                str(initial_dir),
                "Modelos GLB (*.glb)",
            )
        )

        if filename:
            self.load_model(filename)

    def load_model(self, filename):
        """
        Seleciona um modelo GLB existente.

        Pode ser utilizado pelas outras páginas
        do AssetFactory posteriormente.
        """

        path = Path(filename).resolve()

        if not path.is_file():
            self.model_label.setText(
                "Arquivo não encontrado."
            )
            return False

        if path.suffix.lower() != ".glb":
            self.model_label.setText(
                "Selecione um arquivo .glb."
            )
            return False

        self.model_path = path

        self.server.set_model(path)

        self.model_label.setText(
            f"Modelo: {path.name}"
        )

        self._update_buttons()

        if self.page_loaded:
            self._send_model_to_page()

        return True

    # =====================================
    # Comunicação com JavaScript
    # =====================================

    def _send_model_to_page(self):
        if not self.page_loaded:
            return

        if self.model_path is None:
            return

        version = time.monotonic_ns()

        url = (
            f"/model.glb?v={version}"
        )

        # json.dumps produz uma string
        # JavaScript corretamente escapada.
        script = (
            "window.loadModel("
            + json.dumps(url)
            + ");"
        )

        print(
            "[GLBViewer] Carregando:",
            self.model_path.name,
        )

        self.web.page().runJavaScript(
            script
        )

    def set_wireframe(self, enabled):
        self.wireframe_enabled = bool(enabled)

        if not self.page_loaded:
            return

        value = (
            "true"
            if enabled
            else "false"
        )

        self.web.page().runJavaScript(
            f"window.setWireframe({value});"
        )

    def reset_camera(self):
        if not self.page_loaded:
            return

        self.web.page().runJavaScript(
            "window.resetCamera();"
        )

    # =====================================
    # Encerramento
    # =====================================

    def _shutdown_server(self):
        if self._server_closed:
            return

        self._server_closed = True
        self._closing = True

        print(
            "[GLBViewer] Encerrando servidor local..."
        )

        self.server.shutdown()
        self.server.server_close()

        if (
            self.server_thread.is_alive()
            and threading.current_thread()
            is not self.server_thread
        ):
            self.server_thread.join(
                timeout=2
            )

    # =====================================
    # Limpeza final
    # =====================================

    def closeEvent(self, event):
        # O servidor também será encerrado
        # pelo aboutToQuit da aplicação.
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)

    viewer = GLBViewer()

    viewer.resize(
        960,
        650,
    )

    viewer.setWindowTitle(
        "AssetFactory - Visualizador GLB"
    )

    viewer.show()

    if len(sys.argv) > 1:
        viewer.load_model(
            sys.argv[1]
        )

    sys.exit(
        app.exec()
    )


if __name__ == "__main__":
    main()
