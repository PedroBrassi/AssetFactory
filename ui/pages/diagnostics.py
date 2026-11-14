from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHeaderView, QHBoxLayout, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
    QApplication, QComboBox, QLineEdit,
)

from ui.workers.diagnostics_worker import DiagnosticsWorker
from ui.theme import action


class DiagnosticsPage(QWidget):
    def __init__(self, parent=None, worker_factory=DiagnosticsWorker):
        super().__init__(parent)
        self.worker = None
        self.worker_factory = worker_factory
        self.results = []
        self._cancel_requested = False
        self._checked_once = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Diagnóstico")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        description = QLabel("Verifica dependências e serviços sem iniciar servidores, carregar modelos ou alterar arquivos.")
        description.setWordWrap(True)
        description.setObjectName("pageDescription")
        layout.addWidget(description)
        controls = QHBoxLayout()
        self.refresh_button = QPushButton("Verificar novamente")
        action(self.refresh_button)
        self.refresh_button.clicked.connect(self.start_checks)
        self.cancel_button = QPushButton("Cancelar")
        self.cancel_button.clicked.connect(self.cancel_checks)
        self.cancel_button.setEnabled(False)
        controls.addWidget(self.refresh_button)
        controls.addWidget(self.cancel_button)
        controls.addStretch()
        self.copy_button = QPushButton("Copiar relatório")
        self.copy_button.setEnabled(False)
        self.copy_button.clicked.connect(self._copy_report)
        controls.addWidget(self.copy_button)
        layout.addLayout(controls)
        self.status_label = QLabel("A verificação começa ao abrir esta página.")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        filters = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar dependência ou detalhe…")
        self.search_input.setAccessibleName("Buscar no diagnóstico")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._apply_filter)
        self.status_filter = QComboBox()
        self.status_filter.setAccessibleName("Filtrar estado do diagnóstico")
        self.status_filter.addItem("Todos os resultados", "all")
        self.status_filter.addItem("Erros e avisos", "issues")
        self.status_filter.addItem("Somente erros", "error")
        self.status_filter.currentIndexChanged.connect(self._apply_filter)
        filters.addWidget(self.search_input, 1)
        filters.addWidget(self.status_filter)
        layout.addLayout(filters)
        self.table = QTableWidget(0, 3)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setHorizontalHeaderLabels(["Dependência", "Estado", "Detalhes / ação"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setWordWrap(True)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
        self.table.setColumnWidth(0, 250)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        layout.addWidget(self.table)
        note = QLabel("Arquivos presentes não garantem integridade dos pesos, compatibilidade CUDA ou qualidade de geração. Serviços parados aparecem como aviso.")
        note.setWordWrap(True)
        layout.addWidget(note)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._checked_once:
            self._checked_once = True
            QTimer.singleShot(0, self.start_checks)

    def is_busy(self):
        # Keep the worker alive until its queued finished signal is handled.
        return self.worker is not None

    def start_checks(self):
        if self.is_busy():
            return
        self.results.clear()
        self.copy_button.setEnabled(False)
        self._cancel_requested = False
        self.table.setRowCount(0)
        self.refresh_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.status_label.setText("Verificando dependências…")
        self.worker = self.worker_factory(self)
        self.worker.result_ready.connect(self._add_result)
        self.worker.finished.connect(self._finished)
        self.worker.start()

    def _add_result(self, result):
        self.results.append(result)
        row = self.table.rowCount()
        self.table.insertRow(row)
        labels = {"ok": "OK", "warning": "Aviso", "error": "Erro"}
        colors = {"ok": "#65D6A0", "warning": "#E6AC69", "error": "#FF8585"}
        for column, text in enumerate((result.name, labels[result.status], result.detail)):
            item = QTableWidgetItem(text)
            item.setToolTip(text)
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            if column == 1:
                item.setForeground(QColor(colors[result.status]))
            self.table.setItem(row, column, item)
        self.table.resizeRowToContents(row)
        self._apply_filter()

    def _apply_filter(self, *args):
        query = self.search_input.text().strip().casefold()
        selected = self.status_filter.currentData()
        for row, result in enumerate(self.results):
            match_status = selected == "all" or (selected == "issues" and result.status != "ok") or selected == result.status
            match_text = query in (result.name + " " + result.detail).casefold()
            self.table.setRowHidden(row, not (match_status and match_text))

    def _copy_report(self):
        labels = {"ok": "OK", "warning": "Aviso", "error": "Erro"}
        report = "Diagnóstico AssetFactory\n\n" + "\n\n".join(
            f"{labels[result.status]} — {result.name}\n{result.detail}" for result in self.results
        )
        QApplication.clipboard().setText(report)

    def cancel_checks(self):
        if self.worker is not None:
            self._cancel_requested = True
            self.worker.requestInterruption()
            self.cancel_button.setEnabled(False)
            self.status_label.setText("Cancelando após a verificação atual. Aguarde antes de fechar a janela.")

    def _finished(self):
        cancelled = self._cancel_requested
        self.worker.deleteLater()
        self.worker = None
        self.refresh_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.copy_button.setEnabled(bool(self.results))
        counts = {status: sum(r.status == status for r in self.results) for status in ("ok", "warning", "error")}
        self.status_label.setText(
            ("Verificação cancelada" if cancelled else "Verificação concluída")
            + f" — {counts['ok']} OK, {counts['warning']} aviso(s), {counts['error']} erro(s)."
        )

    def closeEvent(self, event):
        if self.is_busy():
            self.cancel_checks()
            event.ignore()
            return
        super().closeEvent(event)
