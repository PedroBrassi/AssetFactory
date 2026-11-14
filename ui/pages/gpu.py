from services.settings import get_settings
"""GPU dashboard fed by one shared background monitor."""
from datetime import datetime

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from services.gpu_telemetry import assess_gpu
from ui.theme import action
from ui.widgets.page_layout import AdaptiveRow, scrollable_layout


def memory_text(value):
    if value is None:
        return "Não informado"
    if value < 1024:
        return f"{value:.0f} MiB"
    return f"{value / 1024:.1f} GiB".replace(".", ",")


class GpuPage(QWidget):
    refresh_requested = Signal()
    navigate_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.snapshot = None
        self.interval_seconds = get_settings().data["gpu"]["poll_interval_ms"] / 1000
        layout, content = scrollable_layout(self)
        title = QLabel("GPU e VRAM")
        title.setObjectName("pageTitle")
        description = QLabel("Acompanhe a memória e os processos antes de iniciar uma geração.")
        description.setObjectName("pageDescription")
        description.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(description)

        controls = QHBoxLayout()
        self.gpu_selector = QComboBox()
        self.gpu_selector.setAccessibleName("GPU monitorada")
        self.gpu_selector.setMinimumWidth(0)
        self.gpu_selector.currentIndexChanged.connect(self._show_device)
        self.refresh_button = QPushButton("Atualizar agora")
        action(self.refresh_button)
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        controls.addWidget(self.gpu_selector, 1)
        controls.addWidget(self.refresh_button)
        layout.addLayout(controls)
        self.updated_label = QLabel(f"Aguardando a primeira leitura. Atualização automática a cada {self.interval_seconds:g} segundos.")
        self.updated_label.setWordWrap(True)
        self.updated_label.setObjectName("pageDescription")
        layout.addWidget(self.updated_label)

        metrics = QGridLayout()
        metrics.setSpacing(12)
        for column, caption in enumerate(("VRAM USADA / TOTAL", "UTILIZAÇÃO DA GPU")):
            card = QFrame()
            card.setObjectName("panelCard")
            body = QVBoxLayout(card)
            body.setContentsMargins(18, 16, 18, 16)
            heading = QLabel(caption)
            heading.setObjectName("sectionTitle")
            value = QLabel("—")
            value.setStyleSheet("font-size: 24px; font-weight: 700; color: #F4F6FA;")
            value.setWordWrap(True)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            detail = QLabel("Aguardando leitura")
            detail.setWordWrap(True)
            detail.setObjectName("pageDescription")
            body.addWidget(heading)
            body.addWidget(value)
            body.addWidget(bar)
            body.addWidget(detail)
            metrics.addWidget(card, 0, column)
            if column == 0:
                self.memory_value, self.memory_bar, self.free_label = value, bar, detail
            else:
                self.utilization_value, self.utilization_bar, self.utilization_detail = value, bar, detail
        layout.addLayout(metrics)

        self.advice_label = QLabel("Conferindo o ambiente…")
        self.advice_label.setWordWrap(True)
        self.advice_label.setMargin(14)
        layout.addWidget(self.advice_label)
        self.services_label = QLabel("ComfyUI e Hunyuan3D: aguardando leitura.")
        self.services_label.setWordWrap(True)
        layout.addWidget(self.services_label)
        service_buttons = AdaptiveRow(content)
        self.comfy_button = QPushButton("Abrir controle ComfyUI")
        self.hunyuan_button = QPushButton("Abrir controle Hunyuan3D")
        self.comfy_button.clicked.connect(lambda: self.navigate_requested.emit(1))
        self.hunyuan_button.clicked.connect(lambda: self.navigate_requested.emit(4))
        service_buttons.addWidget(self.comfy_button)
        service_buttons.addWidget(self.hunyuan_button)
        layout.addLayout(service_buttons)

        section = QLabel("PROCESSOS DE GPU E SERVIDORES LOCAIS")
        section.setObjectName("sectionTitle")
        layout.addWidget(section)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Processo / serviço", "PID", "GPU", "VRAM", "Tipo"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setMinimumHeight(210)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, 5):
            self.table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeToContents)
        layout.addWidget(self.table)
        self.empty_label = QLabel("Aguardando a lista de processos.")
        self.empty_label.setWordWrap(True)
        layout.addWidget(self.empty_label)
        self.notices_label = QLabel()
        self.notices_label.setWordWrap(True)
        self.notices_label.setObjectName("pageDescription")
        layout.addWidget(self.notices_label)
        note = QLabel("No Windows, o driver pode omitir processos ou sua VRAM. Servidor local sem GPU atribuída não comprova uso de GPU. Alertas são orientativos; nenhum processo é iniciado ou encerrado aqui.")
        note.setWordWrap(True)
        note.setObjectName("pageDescription")
        layout.addWidget(note)

    def set_snapshot(self, snapshot, comfy_active=False, hunyuan_active=False):
        self.snapshot = snapshot
        previous = self.gpu_selector.currentData()
        self.gpu_selector.blockSignals(True)
        self.gpu_selector.clear()
        for device in snapshot.devices:
            self.gpu_selector.addItem(f"GPU {device.index} — {device.name}", device.uuid)
        selected = self.gpu_selector.findData(previous)
        self.gpu_selector.setCurrentIndex(selected if selected >= 0 else 0 if snapshot.devices else -1)
        self.gpu_selector.setEnabled(bool(snapshot.devices))
        self.gpu_selector.blockSignals(False)
        self._show_device()
        stamp = datetime.fromtimestamp(snapshot.captured_at).strftime("%H:%M:%S") if snapshot.captured_at else "—"
        self.updated_label.setText(f"Última leitura: {stamp} · Atualização automática a cada {self.interval_seconds:g} segundos.")
        advice = assess_gpu(snapshot, comfy_active, hunyuan_active)
        palette = {"ok": ("#193A32", "#ADEDD0"),
                   "warning": ("#3B3021", "#F3CB8C"), "unavailable": ("#273344", "#C4D3E6")}
        background, color = palette[advice.level]
        self.advice_label.setStyleSheet(f"background: {background}; color: {color}; border-radius: 10px;")
        self.advice_label.setText(advice.text)
        found = {p.service for p in snapshot.processes}
        comfy = "ativo ou iniciando" if comfy_active or "ComfyUI" in found else "não detectado"
        hunyuan = "ativo ou iniciando" if hunyuan_active or "Hunyuan3D" in found else "não detectado"
        self.services_label.setText(f"ComfyUI: {comfy}  ·  Hunyuan3D: {hunyuan}")
        gpu_names = {d.uuid: f"GPU {d.index}" for d in snapshot.devices}
        self.table.setRowCount(len(snapshot.processes))
        for row, process in enumerate(snapshot.processes):
            name = process.name.replace("\\", "/").rsplit("/", 1)[-1]
            display = f"{process.service} · {name}" if process.service else name
            kind = {"C": "Computação", "G": "Gráficos", "C+G": "Misto"}.get(process.kind, process.kind)
            for column, value in enumerate((display, str(process.pid), gpu_names.get(process.gpu_uuid, "Não informada"),
                                            memory_text(process.memory_mib), kind)):
                item = QTableWidgetItem(value)
                item.setToolTip(process.name if column == 0 else value)
                self.table.setItem(row, column, item)
            self.table.resizeRowToContents(row)
        self.empty_label.setVisible(not snapshot.processes)
        self.empty_label.setText("Nenhum processo informado pelo driver ou servidor identificado. Isso não significa que a GPU esteja ociosa.")
        self.notices_label.setText("\n".join(snapshot.notices))
        self.notices_label.setVisible(bool(snapshot.notices))
        return advice

    def _show_device(self, *args):
        device = next((d for d in self.snapshot.devices if d.uuid == self.gpu_selector.currentData()), None) if self.snapshot else None
        self.memory_value.setText(f"{memory_text(device.used_mib)} / {memory_text(device.total_mib)}" if device else "—")
        self.free_label.setText("Livre: " + memory_text(device.free_mib) if device else "VRAM indisponível")
        self.memory_bar.setValue(round(device.memory_percent) if device and device.memory_percent is not None else 0)
        self.memory_bar.setEnabled(bool(device and device.memory_percent is not None))
        value = device.utilization if device else None
        self.utilization_value.setText(f"{value:.0f}%" if value is not None else "—")
        self.utilization_bar.setValue(round(min(100, value)) if value is not None else 0)
        self.utilization_bar.setEnabled(value is not None)
        self.utilization_detail.setText("Carga de processamento nesta leitura" if value is not None else "Utilização não informada pelo driver")
