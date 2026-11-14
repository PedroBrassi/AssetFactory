from copy import deepcopy
from pathlib import Path
import re

from PySide6.QtCore import Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QWidget,
    QFrame, QGridLayout, QVBoxLayout)

from services.reference_import import ReferenceImportService, ROLES, validate_regions
from ui.theme import action
from ui.widgets.page_layout import AdaptiveRow, scrollable_layout
from ui.widgets.reference_canvas import ReferenceCanvas
from ui.workers.reference_import_worker import ReferenceImportWorker


class CoordinateInput(QLineEdit):
    valueChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__("0", parent)
        self.limit = 2**31 - 1
        self.setValidator(QIntValidator(0, self.limit, self))
        self.textChanged.connect(lambda text: self.valueChanged.emit(self.value()))
        self.editingFinished.connect(lambda: self.setText(str(self.value())))

    def setMaximum(self, maximum):
        self.limit = maximum
        self.validator().setTop(maximum)

    def setValue(self, value):
        self.setText(str(max(0, min(self.limit, value))))

    def value(self):
        return int(self.text()) if self.text().isdigit() else 0


class ReferenceImportPage(QWidget):
    asset_saved = Signal(str)
    references_approved = Signal(str)

    def __init__(self, parent=None, service=None):
        super().__init__(parent)
        self.service = service or ReferenceImportService()
        self.worker = None
        self.analysis = None
        self.regions = []
        self.saved_name = None
        self.approved = False
        self._result = None
        self._error = None
        layout, content = scrollable_layout(self)
        layout.setSpacing(12)
        title = QLabel("Importar referência")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        description = QLabel("1. Escolha a prancha  ·  2. Revise os recortes e ângulos  ·  3. Envie as vistas para preparação")
        description.setWordWrap(True)
        description.setObjectName("pageDescription")
        layout.addWidget(description)
        controls = AdaptiveRow(content)
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Nome do novo ativo, ex.: afrodite_referencia")
        self.name_input.setAccessibleName("Nome do ativo importado")
        self.name_input.textChanged.connect(self._update_buttons)
        self.browse_button = QPushButton("Escolher prancha")
        self.browse_button.clicked.connect(self._browse)
        action(self.browse_button)
        controls.addWidget(self.name_input, 1)
        controls.addWidget(self.browse_button)
        layout.addLayout(controls)
        self.source_label = QLabel("A imagem original será preservada. Nenhum servidor será iniciado nesta etapa.")
        self.source_label.setWordWrap(True)
        layout.addWidget(self.source_label)
        self.canvas = ReferenceCanvas()
        self.canvas.region_selected.connect(lambda row: self.table.setCurrentCell(row, 0))
        self.canvas.box_changed.connect(self._drawn_box)
        workspace = AdaptiveRow(content, breakpoint=900)
        workspace.addWidget(self.canvas, 2)
        review = QFrame()
        review.setObjectName("panelCard")
        review_layout = QVBoxLayout(review)
        review_layout.setContentsMargins(14, 14, 14, 14)
        review_layout.setSpacing(10)
        hint = QLabel("Sugestões por espaços e fundo, sem reconhecer poses. Confira as funções: a ordem frente / lateral / costas pode estar incorreta.")
        hint.setWordWrap(True)
        hint.setObjectName("pageDescription")
        review_layout.addWidget(hint)
        tools = QGridLayout()
        self.draw_button = QPushButton("Redesenhar recorte selecionado")
        self.draw_button.setCheckable(True)
        self.draw_button.toggled.connect(lambda checked: setattr(self.canvas, "edit_mode", checked))
        self.add_button = QPushButton("Adicionar recorte")
        self.add_button.clicked.connect(self._add_region)
        self.remove_button = QPushButton("Remover recorte")
        self.remove_button.clicked.connect(self._remove_region)
        tools.addWidget(self.draw_button, 0, 0, 1, 2)
        tools.addWidget(self.add_button, 1, 0)
        tools.addWidget(self.remove_button, 1, 1)
        review_layout.addLayout(tools)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Recorte", "Função / ângulo"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setMinimumHeight(170)
        self.table.setMaximumHeight(170)
        self.table.currentCellChanged.connect(self._select_region)
        review_layout.addWidget(self.table)
        coordinates = QGridLayout()
        self.coordinates = []
        for index, label in enumerate(("Esquerda", "Topo", "Direita", "Base")):
            form = QFormLayout()
            spin = CoordinateInput()
            spin.setAccessibleName(label + " do recorte em pixels")
            spin.valueChanged.connect(self._coords_changed)
            self.coordinates.append(spin)
            form.addRow(label, spin)
            coordinates.addLayout(form, index // 2, index % 2)
        review_layout.addLayout(coordinates)
        workspace.addWidget(review, 1)
        layout.addLayout(workspace, 1)
        self.status = QLabel("Escolha uma imagem para sugerir os recortes.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = AdaptiveRow(content)
        self.save_button = QPushButton("Salvar para revisar depois")
        self.save_button.clicked.connect(self.save_draft)
        self.approve_button = QPushButton("Aprovar recortes e continuar")
        self.approve_button.clicked.connect(self.approve)
        action(self.approve_button, "approve")
        actions.addWidget(self.save_button)
        actions.addWidget(self.approve_button)
        layout.addLayout(actions)
        self._update_buttons()

    def is_busy(self):
        return self.worker is not None

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar prancha de referência", "", "Imagens (*.jpeg *.jpg *.png *.webp)")
        if path:
            self.analyze_source(path)

    def analyze_source(self, source):
        if self.is_busy():
            return
        self.saved_name, self.approved = None, False
        self.analysis = None
        self.regions = []
        self.canvas.clear_image()
        self.draw_button.setChecked(False)
        self.source_label.setText("Lendo a imagem selecionada…")
        self._refresh_table()
        self._start("analyze", {"source": str(source)})

    def set_asset(self, name):
        if name == self.saved_name:
            return True
        if self.is_busy():
            return False
        if self.service.manifest_path(name).is_file():
            self._start("load", {"name": name})
        return True

    def _start(self, operation, payload):
        self._result, self._error = None, None
        self.operation = operation
        self.worker = ReferenceImportWorker(operation, payload, self, self.service)
        self.worker.result_ready.connect(self._remember_result)
        self.worker.failed.connect(self._remember_error)
        self.worker.finished.connect(self._finished)
        self.status.setText("Analisando e preservando a referência…" if operation in ("analyze", "load") else "Salvando os recortes…")
        self._update_buttons()
        self.worker.start()

    def _remember_result(self, result):
        self._result = result

    def _remember_error(self, error):
        self._error = error

    def _finished(self):
        operation = self.operation
        self.worker.deleteLater()
        self.worker = None
        result = self._result
        if self._error:
            self.status.setText(self._error)
        elif result is not None and operation in ("analyze", "load"):
            self.analysis = result
            self.regions = deepcopy(result["regions"])
            if operation == "load":
                self.saved_name = result["name"]
                self.approved = result["manifest"]["status"] == "approved"
                self.name_input.setText(self.saved_name)
            elif not self.name_input.text().strip():
                name = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(result["source"]).stem)
                self.name_input.setText(name)
            self.canvas.set_image(result["thumbnail"], result["size"])
            self.source_label.setText(f"Prancha: {Path(result['source']).name} · {result['size'][0]} × {result['size'][1]} pixels")
            self._refresh_table()
            self.status.setText("Importação já aprovada; as vistas estão disponíveis em Preparar imagens." if self.approved else "Revise cada recorte e confirme frente, costas e pelo menos uma lateral. Acessórios ficam separados.")
        elif result is not None and operation in ("save", "update"):
            self.saved_name = self.name_input.text().strip()
            self.status.setText("Rascunho salvo. Revise os recortes antes de aprovar.")
            self.asset_saved.emit(self.saved_name)
        elif result is not None and operation == "approve":
            self.approved = True
            self.status.setText("Vistas aprovadas e enviadas para preparação. Acessórios preservados separadamente.")
            self.references_approved.emit(self.saved_name)
        self._update_buttons()

    def _refresh_table(self):
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.regions))
        for row, region in enumerate(self.regions):
            self.table.setItem(row, 0, QTableWidgetItem(f"Recorte {row + 1}"))
            combo = QComboBox()
            for key, label in ROLES.items():
                combo.addItem(label, key)
            combo.setCurrentIndex(combo.findData(region["role"]))
            combo.currentIndexChanged.connect(lambda index, row=row, combo=combo: self._role_changed(row, combo.currentData()))
            self.table.setCellWidget(row, 1, combo)
        self.table.blockSignals(False)
        self.canvas.regions = self.regions
        if self.regions:
            self.table.setCurrentCell(0, 0)
            self._select_region(0)
        else:
            self.canvas.selected = -1
        self.canvas.update()

    def _role_changed(self, row, role):
        self.regions[row]["role"] = role
        self._update_buttons()

    def _select_region(self, row, *args):
        self.canvas.selected = row
        if 0 <= row < len(self.regions) and self.analysis:
            for index, spin in enumerate(self.coordinates):
                spin.blockSignals(True)
                spin.setMaximum(self.analysis["size"][index % 2])
                spin.setValue(self.regions[row]["box"][index])
                spin.blockSignals(False)
        self.canvas.update()

    def _coords_changed(self, *args):
        row = self.table.currentRow()
        if 0 <= row < len(self.regions):
            self.regions[row]["box"] = [spin.value() for spin in self.coordinates]
            self.canvas.update()
            self._update_buttons()

    def _drawn_box(self, box):
        row = self.table.currentRow()
        if 0 <= row < len(self.regions):
            self.regions[row]["box"] = box
            self._select_region(row)
            self._update_buttons()

    def _add_region(self):
        if self.analysis and len(self.regions) < 24:
            w, h = self.analysis["size"]
            self.regions.append({"id": max((r["id"] for r in self.regions), default=0) + 1, "box": [0, 0, w, h], "role": "unassigned"})
            self._refresh_table()
            self.table.setCurrentCell(len(self.regions) - 1, 0)
            self._update_buttons()

    def _remove_region(self):
        row = self.table.currentRow()
        if 0 <= row < len(self.regions):
            self.regions.pop(row)
            self._refresh_table()
            self._update_buttons()

    def _update_buttons(self, *args):
        busy, editable = self.is_busy(), bool(self.analysis) and not self.approved
        self.browse_button.setEnabled(not busy)
        self.name_input.setEnabled(not busy and not self.saved_name)
        for widget in (self.table, self.canvas, self.draw_button, self.add_button, self.remove_button, *self.coordinates):
            widget.setEnabled(editable and not busy)
        valid_name = bool(re.fullmatch(r"[A-Za-z0-9_-]+", self.name_input.text().strip()))
        valid = valid_name
        try:
            validate_regions(self.regions, self.analysis["size"] if self.analysis else (0, 0), approving=True)
        except ValueError as error:
            valid = False
            self.approve_button.setToolTip(str(error))
        else:
            self.approve_button.setToolTip("Confirmar os recortes revisados e abrir a preparação de imagens.")
        self.save_button.setText("Salvar alterações dos recortes" if self.saved_name else "Salvar para revisar depois")
        self.save_button.setEnabled(editable and not busy and valid_name and bool(self.regions))
        self.approve_button.setEnabled(editable and not busy and bool(self.saved_name) and valid)

    def save_draft(self):
        if self.is_busy() or not self.analysis or self.approved:
            return
        if self.saved_name:
            self._start("update", {"name": self.saved_name, "regions": deepcopy(self.regions)})
        else:
            self._start("save", {"name": self.name_input.text().strip(), "source": self.analysis["source"],
                                  "regions": deepcopy(self.regions), "expected_hash": self.analysis["sha256"]})

    def approve(self):
        if self.saved_name and not self.is_busy() and not self.approved:
            self._start("approve", {"name": self.saved_name, "regions": deepcopy(self.regions)})
