"""Blender integration check: --python this_file -- animation/work_... ."""
import json
from pathlib import Path
import sys
import bpy

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from services.animation_workspace import load_project,validate_landmarks,digest

args=sys.argv[sys.argv.index("--")+1:]
if len(args)!=1: raise ValueError("Informe um projeto Rigify que tenha gerado um GLB.")
folder=Path(args[0]).resolve()
project=load_project(folder)
pointer=json.loads((folder/"latest_run.json").read_text(encoding="utf-8"))
report_path=Path(pointer["report"]); report=json.loads(report_path.read_text(encoding="utf-8"))
assert report["status"]=="READY_FOR_VISUAL_REVIEW"
marks=json.loads((report_path.parent/"points_used.json").read_text(encoding="utf-8"))
validate_landmarks(marks,project["model_sha256"])
assert marks["revision"]==report["points_revision"]
def positions(obj,frame):
    bpy.context.scene.frame_set(frame); bpy.context.view_layer.update()
    evaluated=obj.evaluated_get(bpy.context.evaluated_depsgraph_get()); mesh=evaluated.to_mesh()
    try: return [evaluated.matrix_world @ v.co for v in mesh.vertices]
    finally: evaluated.to_mesh_clear()
def movement(objects,start,end):
    return max(max((a-b).length for a,b in zip(positions(o,start),positions(o,end))) for o in objects)
bpy.ops.wm.open_mainfile(filepath=report["blend"])
rigs=[o for o in bpy.context.scene.objects if o.type=="ARMATURE" and o.name!="AssetFactory_Guide"]
assert len(rigs)==1
objects=[o for o in bpy.context.scene.objects if o.type=="MESH" and o.find_armature()==rigs[0]]
assert objects and movement(objects,1,16)>1e-4
for obj in objects:
    names={g.index:g.name for g in obj.vertex_groups}
    deform={b.name for b in rigs[0].data.bones if b.use_deform}
    for vertex in obj.data.vertices:
        total=sum(g.weight for g in vertex.groups if names[g.group] in deform)
        assert abs(total-1)<1e-4
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=report["glb"])
objects=[o for o in bpy.context.scene.objects if o.type=="MESH"]
rig=objects[0].find_armature()
assert rig and rig.animation_data and rig.animation_data.action
start,end=rig.animation_data.action.frame_range
assert end>start
assert movement(objects,int(start),round(start+(end-start)/4))>1e-4
assert digest(folder/"model.glb")==project["model_sha256"]
print("RIGIFY_WORKSPACE_CHECK_OK: pontos vinculados, pesos completos e movimento preservado no GLB; qualidade artística não avaliada.")
