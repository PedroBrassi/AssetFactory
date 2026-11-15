import json
from pathlib import Path
import subprocess
from PySide6.QtCore import QThread,Signal
from services.animation_workspace import create_workspace,backend_command,load_landmarks
from services.settings import find_blender


class AnimationWorker(QThread):
    completed=Signal(str)
    failed=Signal(str)

    def __init__(self,mode,folder=None,source=None,name=None,output_root=None,parent=None):
        super().__init__(parent)
        self.mode,self.folder,self.source,self.name,self.output_root=mode,folder,source,name,output_root

    def run(self):
        try:
            blender=find_blender()
            folder=Path(self.folder) if self.folder else create_workspace(self.source,self.name,self.output_root)
            if self.mode=="generate": load_landmarks(folder)
            log=folder/(self.mode+".log")
            with log.open("wb") as stream:
                result=subprocess.run(backend_command(blender,self.mode,folder),stdout=stream,stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,timeout=1800,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            if result.returncode:
                tail=log.read_text(encoding="utf-8",errors="replace")[-1800:]
                raise RuntimeError(f"Blender não concluiu a operação. Log: {log}\n{tail}")
            if self.mode=="prepare":
                if not (folder/"editor.blend").is_file(): raise RuntimeError("Editor não foi criado.")
            else:
                pointer=json.loads((folder/"latest_run.json").read_text(encoding="utf-8"))
                if not Path(pointer["report"]).is_file(): raise RuntimeError("Relatório não foi criado.")
            self.completed.emit(str(folder))
        except Exception as error:
            self.failed.emit(str(error))
