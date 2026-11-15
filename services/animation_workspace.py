"""Persistent, model-bound Rigify projects. No Blender or UI imports."""
import hashlib
import json
import math
from pathlib import Path
import shutil
import uuid
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024),b""): result.update(chunk)
    return result.hexdigest()


def write_json(path,data):
    path=Path(path); temporary=path.with_name(path.name+"."+uuid.uuid4().hex+".tmp")
    try:
        temporary.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf-8")
        temporary.replace(path)
    finally: temporary.unlink(missing_ok=True)


def create_workspace(source,asset_name,output_root=None):
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-]+",asset_name or ""): raise ValueError("Nome de ativo inválido.")
    source=Path(source).resolve()
    if not source.is_file() or source.suffix.lower()!=".glb": raise ValueError("Escolha um modelo estático GLB.")
    before=digest(source)
    folder=Path(output_root or ROOT/"output").resolve()/asset_name/"animation"/("work_"+datetime.now().strftime("%Y%m%d_%H%M%S_")+uuid.uuid4().hex[:8])
    folder.mkdir(parents=True,exist_ok=False)
    shutil.copy2(source,folder/"model.glb")
    if digest(folder/"model.glb")!=before or digest(source)!=before: raise ValueError("A origem mudou durante a cópia.")
    write_json(folder/"project.json",{"schema_version":1,"backend":"blender_rigify","asset_name":asset_name,"source":str(source),"model_sha256":before})
    return folder


def load_project(folder):
    folder=Path(folder).resolve()
    data=json.loads((folder/"project.json").read_text(encoding="utf-8"))
    if data.get("schema_version")!=1 or data.get("backend")!="blender_rigify": raise ValueError("Projeto de animação incompatível.")
    if digest(folder/"model.glb")!=data.get("model_sha256"): raise ValueError("O modelo do projeto mudou. Crie outro projeto de pontos.")
    return data


def validate_landmarks(data,model_hash,require_approved=True):
    if data.get("schema_version")!=1 or data.get("model_sha256")!=model_hash or data.get("space")!="BLENDER_WORLD":
        raise ValueError("Os pontos não pertencem a este modelo.")
    if require_approved and data.get("approved") is not True: raise ValueError("Ajuste e confirme os pontos no Blender antes de gerar o rig.")
    if not isinstance(data.get("revision"),str) or not data["revision"]: raise ValueError("Revisão dos pontos ausente.")
    bones=data.get("bones")
    if not isinstance(bones,dict) or not bones or len(bones)>300: raise ValueError("Pontos de articulação inválidos.")
    for name,values in bones.items():
        if not isinstance(name,str) or not isinstance(values,dict): raise ValueError("Articulação inválida.")
        for key in ("head","tail"):
            point=values.get(key)
            if not isinstance(point,list) or len(point)!=3 or any(type(v) not in (int,float) or not math.isfinite(v) for v in point):
                raise ValueError(f"Coordenada inválida em {name}.")
        if sum((a-b)**2 for a,b in zip(values["head"],values["tail"]))<1e-12: raise ValueError(f"Osso sem comprimento: {name}.")
        roll=values.get("roll",0)
        if type(roll) not in (int,float) or not math.isfinite(roll): raise ValueError(f"Orientação inválida em {name}.")
    return data


def load_landmarks(folder,require_approved=True):
    project=load_project(folder)
    data=json.loads((Path(folder)/"landmarks.json").read_text(encoding="utf-8"))
    return validate_landmarks(data,project["model_sha256"],require_approved)


def backend_command(blender,mode,folder):
    if mode not in ("prepare","edit","generate","view"): raise ValueError("Operação inválida.")
    result=[str(blender)]
    if mode not in ("edit","view"): result += ["--background"]
    result += ["--factory-startup","--python-exit-code","1","--python",str(ROOT/"scripts/blender_animation_workspace.py"),"--",mode,str(Path(folder).resolve())]
    return result
