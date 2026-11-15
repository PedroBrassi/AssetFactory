import json
from pathlib import Path
import subprocess
from PySide6.QtWidgets import QWidget,QLabel,QPushButton,QLineEdit,QComboBox,QFileDialog,QProgressBar
from services.pipeline_manager import PipelineManager
from services.animation_workspace import ROOT,load_landmarks,backend_command
from services.settings import find_blender
from ui.workers.animation_worker import AnimationWorker
from ui.widgets.page_layout import scrollable_layout,AdaptiveRow
from ui.theme import action


class AnimationPage(QWidget):
    def __init__(self,parent=None,output_root=None):
        super().__init__(parent)
        self.output_root=Path(output_root or ROOT/"output")
        self.asset_name=None; self.worker=None; self._pending=None; self._editors=[]
        layout,content=scrollable_layout(self)
        title=QLabel("Animação gratuita · Blender + Rigify"); title.setObjectName("pageTitle"); layout.addWidget(title)
        description=QLabel("1. Crie um projeto a partir do GLB estático.\n2. Ajuste as pontas dos ossos no Blender e confirme os pontos na aba AssetFactory (tecla N).\n3. Volte aqui, atualize e gere o rig e a prévia. Os pontos ficam salvos para reutilização neste modelo.")
        description.setWordWrap(True); layout.addWidget(description)
        self.asset_label=QLabel("Selecione um ativo."); layout.addWidget(self.asset_label)
        row=AdaptiveRow(content); self.source=QLineEdit(); self.source.setPlaceholderText("Modelo estático GLB")
        self.choose_button=QPushButton("Escolher GLB"); self.choose_button.clicked.connect(self.choose_source)
        row.addWidget(self.source); row.addWidget(self.choose_button); layout.addLayout(row)
        self.workspaces=QComboBox(); self.workspaces.currentIndexChanged.connect(self.refresh_status); layout.addWidget(self.workspaces)
        controls=AdaptiveRow(content)
        self.create_button=QPushButton("1 · Criar projeto de pontos")
        self.edit_button=QPushButton("2 · Ajustar pontos no Blender")
        self.refresh_button=QPushButton("Atualizar pontos salvos")
        self.generate_button=QPushButton("3 · Gerar rig e prévia")
        self.view_button=QPushButton("Abrir resultado no Blender")
        for b in (self.create_button,self.edit_button,self.refresh_button,self.generate_button,self.view_button): controls.addWidget(b)
        action(self.generate_button); layout.addLayout(controls)
        self.progress=QProgressBar(); self.progress.setRange(0,1); layout.addWidget(self.progress)
        self.status=QLabel("Aguardando projeto."); self.status.setWordWrap(True); layout.addWidget(self.status)
        note=QLabel("O guia inicial é uma sugestão para humanoides, não detecção de anatomia. Revise frente e lateral. A prévia não é uma caminhada final: roupas, cabelo, contato dos pés e colisões precisam de avaliação. Os resultados são versionados e não substituem as exportações existentes.")
        note.setWordWrap(True); layout.addWidget(note); layout.addStretch()
        self.create_button.clicked.connect(self.create)
        self.edit_button.clicked.connect(lambda:self.open_blender("edit"))
        self.view_button.clicked.connect(lambda:self.open_blender("view"))
        self.refresh_button.clicked.connect(self.refresh_status)
        self.generate_button.clicked.connect(self.generate)
        self.refresh_status()

    def is_busy(self): return self.worker is not None

    def folder(self):
        value=self.workspaces.currentData()
        return Path(value) if value else None

    def set_asset(self,name):
        if self.is_busy(): return False
        self.asset_name=name; self.asset_label.setText(f"Ativo: {name or 'nenhum'}"); self.source.clear()
        if name:
            try:
                state=PipelineManager(self.output_root).load_asset(name)
                for stage in ("export","optimization","reconstruction"):
                    path=state["stages"][stage].get("files",{}).get("model")
                    if path and Path(path).suffix.lower()==".glb" and Path(path).is_file(): self.source.setText(path); break
            except (OSError,ValueError,KeyError): pass
        self.reload(); return True

    def reload(self,select=None):
        self.workspaces.blockSignals(True); self.workspaces.clear()
        if self.asset_name:
            for path in sorted((self.output_root/self.asset_name/"animation").glob("work_*/project.json"),reverse=True):
                self.workspaces.addItem(path.parent.name,str(path.parent))
        index=self.workspaces.findData(str(select)) if select else 0
        self.workspaces.setCurrentIndex(max(0,index) if self.workspaces.count() else -1)
        self.workspaces.blockSignals(False); self.refresh_status()

    def choose_source(self):
        value,_=QFileDialog.getOpenFileName(self,"Modelo estático",self.source.text(),"GLB (*.glb)")
        if value: self.source.setText(value)

    def refresh_status(self,*_):
        busy=self.is_busy(); folder=self.folder(); approved=False; has_result=False
        message="Crie um projeto para começar."
        if folder:
            try:
                marks=load_landmarks(folder,False); approved=marks.get("approved") is True
                message="Pontos confirmados. Você pode gerar o rig." if approved else "Ajuste os pontos e use ‘Salvar e confirmar pontos’ na aba AssetFactory do Blender."
                if (folder/"latest_run.json").is_file():
                    pointer=json.loads((folder/"latest_run.json").read_text(encoding="utf-8"))
                    report=json.loads(Path(pointer["report"]).read_text(encoding="utf-8"))
                    has_result=Path(report.get("blend","")).is_file()
                    if report.get("points_revision")!=marks.get("revision"): message="Os pontos mudaram desde a última geração. Gere outra versão; o resultado anterior foi preservado."
                    elif report["status"]=="READY_FOR_VISUAL_REVIEW": message="Rig e prévia disponíveis para revisão. GLB: "+report["glb"]
                    else: message="Rig criado; pesos precisam de revisão: "+report.get("error","")
            except (OSError,ValueError,KeyError) as error: message=str(error)
        for control in (self.source,self.workspaces,self.refresh_button,self.choose_button): control.setEnabled(not busy)
        self.create_button.setEnabled(bool(self.asset_name) and not busy)
        self.edit_button.setEnabled(bool(folder and (folder/"editor.blend").is_file()) and not busy)
        self.generate_button.setEnabled(approved and not busy)
        self.view_button.setEnabled(has_result and not busy)
        if not busy: self.status.setText(message)

    def start(self,mode):
        if self.is_busy(): return
        self._pending=None
        self.worker=AnimationWorker(mode,folder=self.folder() if mode=="generate" else None,source=self.source.text(),
            name=self.asset_name,output_root=self.output_root,parent=self)
        self.worker.completed.connect(lambda folder:setattr(self,"_pending",("ok",folder)))
        self.worker.failed.connect(lambda error:setattr(self,"_pending",("error",error)))
        self.worker.finished.connect(self.finished)
        self.progress.setRange(0,0); self.status.setText("Processando no Blender em segundo plano…")
        self.refresh_status(); self.worker.start()

    def create(self): self.start("prepare")
    def generate(self):
        if self.generate_button.isEnabled(): self.start("generate")

    def finished(self):
        worker,self.worker=self.worker,None
        if worker: worker.deleteLater()
        self.progress.setRange(0,1); self.progress.setValue(1)
        result,self._pending=self._pending,None
        if result and result[0]=="ok": self.reload(result[1])
        else:
            self.refresh_status()
            if result: self.status.setText(result[1])

    def open_blender(self,mode):
        if self.is_busy() or not self.folder(): return
        try:
            self._editors=[p for p in self._editors if p.poll() is None]
            if self._editors:
                self.status.setText("Já há uma janela aberta por esta página. Salve os pontos e feche-a antes de abrir outra."); return
            self._editors.append(subprocess.Popen(backend_command(find_blender(),mode,self.folder())))
        except (OSError,ValueError) as error: self.status.setText(str(error))
