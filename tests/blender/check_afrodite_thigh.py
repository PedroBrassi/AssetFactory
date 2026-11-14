"""Validate diagnostic pose artifacts, not the artistic quality of the rig."""
import json
import math
from pathlib import Path
import sys
import bpy

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts"))
from blender_animation_audit import sha256

args = sys.argv[sys.argv.index("--")+1:]
if len(args)!=2: raise ValueError("Informe o blend anterior e o teste de coxa.")
source,result = (Path(value).resolve() for value in args)
report = json.loads((result.parent/"report.json").read_text(encoding="utf-8"))
assert sha256(source)==report["source_sha256"]
assert report["status"]=="DIAGNOSTIC_NOT_GAME_READY"
def mesh_snapshot():
    obj = next(o for o in bpy.context.scene.objects if o.type=="MESH")
    names = {g.index:g.name for g in obj.vertex_groups}
    return obj,([tuple(v.co) for v in obj.data.vertices], [tuple(p.vertices) for p in obj.data.polygons],
                [tuple(v.uv) for v in obj.data.uv_layers.active.data],
                [{names[g.group]:g.weight for g in v.groups} for v in obj.data.vertices])
bpy.ops.wm.open_mainfile(filepath=str(source))
_,before = mesh_snapshot()
bpy.ops.wm.open_mainfile(filepath=str(result))
obj,after = mesh_snapshot()
assert before==after, "A etapa diagnóstica não deve mudar geometria, UVs ou pesos."
rig = bpy.data.objects["Afrodite_TestRig"]
assert rig.animation_data and rig.animation_data.action
points = [obj.matrix_world @ v.co for v in obj.data.vertices]
rest_edges = [(points[e.vertices[0]]-points[e.vertices[1]]).length for e in obj.data.edges]
for case in report["cases"]:
    bpy.context.scene.frame_set(case["frame"])
    bpy.context.view_layer.update()
    for pb in rig.pose.bones:
        angle = case["thigh_degrees"] if case["side"] and pb.name=="thigh."+case["side"] else case["knee_degrees"] if case["side"] and pb.name=="shin."+case["side"] else 0
        assert abs(pb.rotation_quaternion.angle-math.radians(abs(angle)))<1e-4
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        moved = [evaluated.matrix_world @ v.co for v in mesh.vertices]
        ratios = [(moved[e.vertices[0]]-moved[e.vertices[1]]).length/rest_edges[i] for i,e in enumerate(obj.data.edges) if rest_edges[i]>1e-8]
        assert abs(max(ratios)-case["max_edge_ratio"])<1e-4
        assert sum(r>3 for r in ratios)==case["edges_over_3x"]
    finally:
        evaluated.to_mesh_clear()
    if case["frame"] not in (1,330):
        assert any(marker.frame==case["frame"] and marker.name==case["name"] for marker in bpy.context.scene.timeline_markers)
    if case["frame"]!=330:
        assert all((result.parent/(case["name"]+"_"+view+".png")).is_file() for view in ("front","side"))
path = source
for _ in range(8):
    previous = json.loads((path.parent/"report.json").read_text(encoding="utf-8"))
    path = Path(previous["source"])
    assert sha256(path)==previous["source_sha256"]
    if path.suffix.lower()==".glb": break
else: raise AssertionError("GLB de origem não encontrado.")
print("THIGH_DIAGNOSTIC_VALIDATION "+json.dumps({"cases":len(report["cases"]),"source_geometry_uv_weights_preserved":True,"model_approved":False}))
