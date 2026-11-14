from services.settings import get_settings

import json
import sys
import urllib.request

from PySide6.QtCore import QProcess, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QWidget,
    QHBoxLayout,
    QLabel,
    QPushButton,
)

from agents.image_agent import ROOT
from ui.widgets.circular_progress import CircularProgress
from ui.widgets.server_lifecycle import shutdown_server, resume_status_monitor, log_output


COMFY_URL = get_settings().comfy_url + "/system_stats"


class ComfyStatusWorker(QThread):
    status_checked = Signal(bool)

    def run(self):
        try:
            with urllib.request.urlopen(
                COMFY_URL,
                timeout=1,
            ) as response:
                data = json.load(response)

            available = (
                isinstance(data, dict)
                and "devices" in data
            )

            self.status_checked.emit(available)

        except Exception:
            self.status_checked.emit(False)


class ComfyControl(QWidget):
    ready = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)

        self.starting = False
        self.stopping = False
        self.available = False
        self.process_failed = False
        self.restart_pending = False
        self.last_output = ""
        self._closing = False

        # Processo principal do inicializador
        self.process = QProcess(self)
        self.process.setProcessChannelMode(
            QProcess.MergedChannels
        )

        self.process.readyReadStandardOutput.connect(
            self._read_output
        )
        self.process.errorOccurred.connect(
            self._process_error
        )
        self.process.finished.connect(
            self._process_finished
        )

        # Processo auxiliar para encerrar a árvore
        self.stop_process = QProcess(self)
        self.stop_process.setProcessChannelMode(
            QProcess.MergedChannels
        )
        self.stop_process.finished.connect(
            self._stop_finished
        )
        self.stop_process.errorOccurred.connect(
            self._stop_error
        )

        # Verificação assíncrona da API
        self.status_worker = ComfyStatusWorker(self)
        self.status_worker.status_checked.connect(
            self._status_result
        )

        # Monitoramento periódico
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.check_status)

        # Interface
        self.progress = CircularProgress()
        self.progress.set_state("idle")

        self.status = QLabel(
            "ComfyUI: verificando..."
        )

        self.start_button = QPushButton(
            "Iniciar"
        )
        self.stop_button = QPushButton(
            "Encerrar"
        )
        self.restart_button = QPushButton(
            "Reiniciar"
        )

        self.start_button.clicked.connect(
            self.start_comfyui
        )
        self.stop_button.clicked.connect(
            self.stop_comfyui
        )
        self.restart_button.clicked.connect(
            self.restart_comfyui
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        layout.addWidget(self.progress)
        layout.addWidget(self.status)
        layout.addStretch()
        layout.addWidget(self.start_button)
        layout.addWidget(self.stop_button)
        layout.addWidget(self.restart_button)

        self._update_buttons()
        self.timer.start()
        self.check_status()

    def _owned_process_running(self):
        return (
            self.process.state()
            != QProcess.NotRunning
        )

    def _set_status(self, message, color):
        self.status.setText(message)
        self.status.setStyleSheet(
            f"color: {color}; font-size: 13px;"
        )

    def _update_buttons(self):
        owned = self._owned_process_running()
        busy = self.starting or self.stopping

        self.start_button.setEnabled(
            not busy
            and not self.available
            and not owned
        )

        self.stop_button.setEnabled(
            owned and not self.stopping
        )

        self.restart_button.setEnabled(
            owned
            and not self.stopping
            and not self.restart_pending
        )

    def _read_output(self):
        data = bytes(
            self.process.readAllStandardOutput()
        ).decode("utf-8", errors="replace")

        self.last_output = (
            self.last_output + data
        )[-8000:]

    def start_comfyui(self):
        if (
            self._closing
            or self.stop_process.state() != QProcess.NotRunning
            or self.available
            or self.starting
            or self.stopping
            or self._owned_process_running()
        ):
            return

        script = (
            ROOT / "scripts" / "iniciar_comfyui.py"
        )
        python = (
            get_settings().app_python
        )

        if not script.is_file() or not python.is_file():
            self._show_error(
                "Inicializador ou Python não encontrado."
            )
            return

        self.starting = True
        self.available = False
        self.process_failed = False
        self.restart_pending = False
        self.last_output = ""

        self.progress.set_state("loading")
        self._set_status(
            "ComfyUI: inicializando...",
            "#E6AC69",
        )

        self.process.setProgram(str(python))
        self.process.setArguments([str(script)])
        self.process.setWorkingDirectory(str(ROOT))
        self.process.start()

        self._update_buttons()

    def stop_comfyui(self):
        # Nunca encerrar um servidor externo.
        if not self._owned_process_running():
            return

        if self.stopping:
            return

        if sys.platform != "win32":
            self._show_error(
                "Encerramento disponível apenas no Windows."
            )
            return

        pid = self.process.processId()
        if not pid:
            self._show_error(
                "PID do processo não encontrado."
            )
            return

        self.stopping = True
        self.starting = False

        self.progress.set_state("loading")
        self._set_status(
            "ComfyUI: encerrando...",
            "#E6AC69",
        )

        self._update_buttons()

        # Encerra somente a árvore do processo
        # iniciado por este controlador.
        self.stop_process.setProgram("taskkill.exe")
        self.stop_process.setArguments([
            "/PID", str(pid),
            "/T",
            "/F",
        ])

        self.stop_process.start()

    def restart_comfyui(self):
        if (
            not self._owned_process_running()
            or self.stopping
        ):
            return

        self.restart_pending = True
        self.stop_comfyui()

    def check_status(self):
        if self._closing:
            return

        if not self.status_worker.isRunning():
            self.status_worker.start()

    def _status_result(self, available):
        if self._closing:
            return

        was_available = self.available
        self.available = available

        # Encerramento em andamento
        if self.stopping:
            self.progress.set_state("loading")
            self._set_status(
                "ComfyUI: encerrando...",
                "#E6AC69",
            )
            self._update_buttons()
            return

        # API disponível
        if available:
            self.starting = False
            self.process_failed = False

            self.progress.set_state("success")

            if self._owned_process_running():
                message = "ComfyUI: disponível"
            else:
                message = (
                    "ComfyUI: disponível (instância externa)"
                )

            self._set_status(message, "#65D6A0")
            self._update_buttons()

            if not was_available:
                self.ready.emit()

            return

        # Reinicialização após encerramento
        if self.restart_pending:
            if not self._owned_process_running():
                self.restart_pending = False
                QTimer.singleShot(
                    0,
                    self.start_comfyui,
                )
                return

            self.progress.set_state("loading")
            self._set_status(
                "ComfyUI: aguardando encerramento...",
                "#E6AC69",
            )
            self._update_buttons()
            return

        # Inicializando
        if self.starting or self._owned_process_running():
            self.progress.set_state("loading")
            self._set_status(
                "ComfyUI: aguardando API...",
                "#E6AC69",
            )
            self._update_buttons()
            return

        # Falha anterior
        if self.process_failed:
            self.progress.set_state("error")
            self._update_buttons()
            return

        # Desligado
        self.progress.set_state("idle")
        self._set_status(
            "ComfyUI: indisponível",
            "#E6AC69",
        )
        self._update_buttons()

    def _show_error(self, message):
        self.starting = False
        self.stopping = False
        self.restart_pending = False
        self.process_failed = True

        self.progress.set_state("error")
        self._set_status(
            f"ComfyUI: {message}",
            "#E57373",
        )

        self._update_buttons()

    def _process_error(self, error):
        if self._closing:
            return

        if self.stopping:
            return

        # QProcess pode emitir Crashed durante o
        # encerramento da árvore de processos.
        if error == QProcess.Crashed:
            return

        message = self.process.errorString()
        print("[ComfyUI] Erro:", message)
        self._show_error(message)

    def _process_finished(self, exit_code, exit_status):
        if self._closing:
            return

        self._read_output()

        self.starting = False

        if self.stopping:
            self._complete_stop()
            return

        print("\n=== LOG COMFYUI ===")
        log_output(self.last_output[-4000:])

        self.process_failed = True
        self.progress.set_state("error")

        self._set_status(
            f"ComfyUI: processo encerrado "
            f"(código {exit_code})",
            "#E57373",
        )

        self._update_buttons()
        self.check_status()

    def _stop_error(self, error):
        if self._closing:
            return

        message = self.stop_process.errorString()
        print("[ComfyUI] Falha no encerramento:", message)

        self._show_error(
            f"Falha ao encerrar: {message}"
        )

    def _stop_finished(self, exit_code, exit_status):
        if self._closing:
            return

        output = bytes(
            self.stop_process.readAllStandardOutput()
        ).decode("utf-8", errors="replace")

        print("\n=== ENCERRAMENTO COMFYUI ===")
        log_output(output[-4000:])

        if exit_code != 0 and self._owned_process_running():
            self._show_error(
                f"taskkill retornou código {exit_code}"
            )
            return

        self._complete_stop()

    def _complete_stop(self):
        if (
            self._owned_process_running()
            or self.stop_process.state() != QProcess.NotRunning
        ):
            return

        self.stopping = False
        self.process_failed = False

        self.progress.set_state("loading")
        self._set_status(
            "ComfyUI: verificando encerramento...",
            "#E6AC69",
        )

        self._update_buttons()
        self.check_status()

    def shutdown_status_monitor(self):
        """
        Finaliza o monitoramento de conectividade
        sem desligar o servidor ComfyUI.
        """
        self._closing = True
        self.timer.stop()

        if self.status_worker.isRunning():
            print(
                "[ComfyControl] Aguardando consulta finalizar...",
                flush=True,
            )

            if not self.status_worker.wait(3000):
                print(
                    "[ComfyControl] Consulta ainda em andamento.",
                    flush=True,
                )
                return False

        print(
            "[ComfyControl] Monitor encerrado.",
            flush=True,
        )

        return True

    def shutdown(self):
        """Aguarda os monitores e encerra apenas a árvore iniciada aqui."""
        return shutdown_server(self)

    def resume_status_monitor(self):
        resume_status_monitor(self)
