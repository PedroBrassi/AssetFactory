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


HUNYUAN_URL = get_settings().hunyuan_url + "/gradio_api/info"
COMFY_URL = get_settings().comfy_url + "/system_stats"


def api_available(url, expected_key=None):
    try:
        with urllib.request.urlopen(url, timeout=1) as response:
            data = json.load(response)

        if not isinstance(data, dict):
            return False

        return (
            expected_key in data
            if expected_key
            else True
        )
    except Exception:
        return False


class HunyuanStatusWorker(QThread):
    status_checked = Signal(bool, bool)

    def run(self):
        hunyuan_ready = api_available(HUNYUAN_URL)
        comfy_active = api_available(COMFY_URL, "devices")
        self.status_checked.emit(hunyuan_ready, comfy_active)


class HunyuanControl(QWidget):
    ready = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)

        self.starting = False
        self.stopping = False
        self.available = False
        self.comfy_active = False
        self.process_failed = False
        self.restart_pending = False
        self.generation_busy = False
        self.last_output = ""
        self._closing = False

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

        self.status_worker = HunyuanStatusWorker(self)
        self.status_worker.status_checked.connect(
            self._status_result
        )

        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.check_status)

        self.progress = CircularProgress()
        self.progress.set_state("idle")

        self.status = QLabel("Hunyuan: verificando...")

        self.start_button = QPushButton("Iniciar")
        self.stop_button = QPushButton("Encerrar")
        self.restart_button = QPushButton("Reiniciar")

        self.start_button.clicked.connect(self.start_hunyuan)
        self.stop_button.clicked.connect(self.stop_hunyuan)
        self.restart_button.clicked.connect(self.restart_hunyuan)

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
        return self.process.state() != QProcess.NotRunning

    def _set_status(self, message, color):
        self.status.setText(message)
        self.status.setStyleSheet(
            f"color: {color}; font-size: 13px;"
        )

    def _update_buttons(self):
        owned = self._owned_process_running()

        busy = (
            self.starting
            or self.stopping
            or self.generation_busy
        )

        self.start_button.setEnabled(
            not busy
            and not self.available
            and not self.comfy_active
            and not owned
        )

        self.stop_button.setEnabled(
            owned and not busy
        )

        self.restart_button.setEnabled(
            owned
            and not busy
            and not self.restart_pending
        )

    def _read_output(self):
        data = bytes(
            self.process.readAllStandardOutput()
        ).decode("utf-8", errors="replace")
        self.last_output = (self.last_output + data)[-8000:]

    def start_hunyuan(self):
        if (
            self._closing
            or self.stop_process.state() != QProcess.NotRunning
            or self.available
            or self.starting
            or self.stopping
            or self.comfy_active
            or self._owned_process_running()
        ):
            return

        script = ROOT / "scripts" / "iniciar_hunyuan_mv.py"
        python = get_settings().app_python

        if not script.is_file() or not python.is_file():
            self._show_error("Inicializador não encontrado.")
            return

        self.starting = True
        self.process_failed = False
        self.restart_pending = False
        self.last_output = ""

        self.progress.set_state("loading")
        self._set_status(
            "Hunyuan: inicializando modelos...",
            "#E6AC69",
        )

        self.process.setProgram(str(python))
        self.process.setArguments([str(script)])
        self.process.setWorkingDirectory(str(ROOT))
        self.process.start()

        self._update_buttons()

    def stop_hunyuan(self):
        if (
            self.generation_busy
            or not self._owned_process_running()
            or self.stopping
        ):
            return

        if sys.platform != "win32":
            self._show_error(
                "Encerramento disponível apenas no Windows."
            )
            return

        pid = self.process.processId()
        if not pid:
            self._show_error("PID não encontrado.")
            return

        self.stopping = True
        self.starting = False

        self.progress.set_state("loading")
        self._set_status(
            "Hunyuan: encerrando...",
            "#E6AC69",
        )
        self._update_buttons()

        self.stop_process.setProgram("taskkill.exe")
        self.stop_process.setArguments([
            "/PID", str(pid), "/T", "/F"
        ])
        self.stop_process.start()

    def restart_hunyuan(self):
        if (
            self.generation_busy
            or not self._owned_process_running()
            or self.stopping
        ):
            return

        self.restart_pending = True
        self.stop_hunyuan()

    
    def check_status(self):
        """Consulta o estado dos servidores sem sobrepor verificações."""

        if self._closing:
            return

        if not self.status_worker.isRunning():
            self.status_worker.start()


    def _status_result(self, hunyuan_ready, comfy_active):
        if self._closing:
            return
        
        was_available = self.available
        self.available = hunyuan_ready
        self.comfy_active = comfy_active

        if self.stopping:
            self.progress.set_state("loading")
            self._set_status(
                "Hunyuan: encerrando...",
                "#E6AC69",
            )
            self._update_buttons()
            return

        if hunyuan_ready:
            self.starting = False
            self.process_failed = False
            self.progress.set_state("success")

            message = (
                "Hunyuan: disponível"
                if self._owned_process_running()
                else "Hunyuan: disponível (instância externa)"
            )
            self._set_status(message, "#65D6A0")
            self._update_buttons()

            if not was_available:
                self.ready.emit()
            return

        if self.restart_pending:
            if not self._owned_process_running():
                if comfy_active:
                    self.restart_pending = False
                    self._show_error(
                        "ComfyUI ativo. Encerre antes de reiniciar."
                    )
                    return
                self.restart_pending = False
                QTimer.singleShot(0, self.start_hunyuan)
                return

            self.progress.set_state("loading")
            self._set_status(
                "Hunyuan: aguardando encerramento...",
                "#E6AC69",
            )
            self._update_buttons()
            return

        if self.starting or self._owned_process_running():
            self.progress.set_state("loading")
            self._set_status(
                "Hunyuan: aguardando API...",
                "#E6AC69",
            )
            self._update_buttons()
            return

        if self.process_failed:
            self.progress.set_state("error")
            self._update_buttons()
            return

        self.progress.set_state("idle")

        if comfy_active:
            self._set_status(
                "Hunyuan: ComfyUI ativo — encerre-o primeiro",
                "#E6AC69",
            )
        else:
            self._set_status(
                "Hunyuan: indisponível",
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
            f"Hunyuan: {message}", "#E57373"
        )
        self._update_buttons()

    def _process_error(self, error):
        if self._closing:
            return

        if self.stopping or error == QProcess.Crashed:
            return

        self._show_error(self.process.errorString())

    def _process_finished(self, exit_code, exit_status):
        if self._closing:
            return

        self._read_output()
        self.starting = False

        if self.stopping:
            self._complete_stop()
            return

        print("\n=== LOG HUNYUAN ===")
        log_output(self.last_output[-4000:])

        self.process_failed = True
        self.progress.set_state("error")
        self._set_status(
            f"Hunyuan: processo encerrado (código {exit_code})",
            "#E57373",
        )
        self._update_buttons()
        self.check_status()

    def _stop_error(self, error):
        if self._closing:
            return

        self._show_error(
            f"Falha ao encerrar: {self.stop_process.errorString()}"
        )

    def _stop_finished(self, exit_code, exit_status):
        if self._closing:
            return

        output = bytes(
            self.stop_process.readAllStandardOutput()
        ).decode("utf-8", errors="replace")
        print("\n=== ENCERRAMENTO HUNYUAN ===")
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
            "Hunyuan: verificando encerramento...",
            "#E6AC69",
        )
        self._update_buttons()
        self.check_status()

    
    def set_generation_busy(self, busy):
        """Impede desligar o Hunyuan durante uma geração."""
        self.generation_busy = bool(busy)
        self._update_buttons()


    def shutdown_status_monitor(self):
        """
        Encerra o monitoramento periódico de conectividade.

        Não desliga o servidor Hunyuan3D nem o ComfyUI.
        Deve ser chamado pela thread principal do Qt.
        """
        self._closing = True

        # Não permitir que o timer inicie novas consultas.
        self.timer.stop()

        # O worker faz até duas requisições HTTP
        # sequenciais com timeout de 1 segundo.
        if self.status_worker.isRunning():
            print(
                "[HunyuanControl] Aguardando consulta "
                "de conectividade finalizar...",
                flush=True,
            )

            finished = self.status_worker.wait(3000)

            if not finished:
                print(
                    "[HunyuanControl] A consulta não "
                    "terminou dentro do limite.",
                    flush=True,
                )
                return False

        print(
            "[HunyuanControl] Monitor de conectividade encerrado.",
            flush=True,
        )

        return True

    def shutdown(self):
        """Aguarda os monitores e encerra apenas a árvore iniciada aqui."""
        return shutdown_server(self)

    def resume_status_monitor(self):
        resume_status_monitor(self)
