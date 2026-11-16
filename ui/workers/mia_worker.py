"""All WSL/network/Blender work runs off the Qt main thread."""
import json
from pathlib import Path
import subprocess
import tempfile
from PySide6.QtCore import QThread, Signal
from services.animation_workspace import ROOT, digest, write_json
from services.mia_animation import bridge_command, create_run, wsl_path, load_result
from services.settings import get_settings, find_blender


class MiaWorker(QThread):
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, mode, source="", name=None, output_root=None, pose="A-pose",
                 no_fingers=True, animation="none", parent=None):
        super().__init__(parent)
        self.mode, self.source, self.name = mode, source, name
        self.output_root, self.pose = output_root or ROOT/"output", pose
        self.no_fingers, self.animation = no_fingers, animation

    def execute(self, command, log, timeout):
        with Path(log).open("wb") as stream:
            result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, timeout=timeout, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if result.returncode:
            tail = Path(log).read_text(encoding="utf-8", errors="replace")[-2200:]
            raise RuntimeError(f"Operação não concluída. Log: {log}\n{tail}")

    def run(self):
        folder = None
        try:
            settings = get_settings()
            cfg = settings.data["mia"]
            with tempfile.TemporaryDirectory(prefix="assetfactory_mia_") as scratch:
                if self.mode == "check":
                    target = Path(scratch)
                elif self.mode == "generate":
                    folder = create_run(self.source, self.name, self.output_root, self.pose, self.no_fingers, self.animation)
                    target = folder
                else:
                    raise ValueError("Operação MIA inválida.")
                request = target/"request.json"
                payload = {"url": settings.service_url("mia"), "timeout": cfg["timeout_seconds"]}
                if folder:
                    payload.update(input=wsl_path(folder/"input.glb"), pose=self.pose,
                        no_fingers=self.no_fingers, animation=self.animation)
                write_json(request, payload)
                self.execute(bridge_command(settings, self.mode, request), target/"mia.log",
                    30 if self.mode == "check" else cfg["timeout_seconds"]+30)
                response = json.loads((target/"bridge_result.json").read_text(encoding="utf-8"))
                if response.get("ok") is not True: raise RuntimeError("Resposta MIA inválida.")
                if self.mode == "check":
                    self.completed.emit(response["message"])
                    return
                self.execute([str(find_blender()), "--background", "--factory-startup", "--python-exit-code", "1",
                    "--python", str(ROOT/"scripts/blender_mia_result.py"), "--", str(folder)], folder/"blender.log", 180)
                load_result(folder)
                report = json.loads((folder/"report.json").read_text(encoding="utf-8"))
                if digest(self.source) != report["source_sha256"] or digest(folder/"input.glb") != report["source_sha256"]:
                    raise ValueError("A origem mudou durante o processamento.")
                self.completed.emit(str(folder))
        except Exception as error:
            if folder:
                report = json.loads((folder/"report.json").read_text(encoding="utf-8"))
                report.update(status="FAILED", error=str(error))
                write_json(folder/"report.json", report)
            self.failed.emit("MIA: "+str(error)+"\nVerifique se o MIA local está iniciado e consulte GPU e VRAM.")
