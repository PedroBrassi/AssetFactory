"""Validate experimental thigh weight refinement; collision is not approved."""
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
assert report["status"]=="EXPERIMENTAL_THIGH_REFINEMENT"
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
assert before[:3]==after[:3], "Geometria e UVs devem permanecer intactas."
for old,new in zip(before[3],after[3]):
    fixed={name for name in set(old)|set(new) if name.startswith(("upper_arm.","forearm.","hand.","shin.","foot."))}
    assert all(abs(old.get(name,0)-new.get(name,0))<1e-6 for name in fixed)
    assert abs(sum(new.values())-1)<1e-5
assert max(case["max_edge_ratio"] for case in report["cases"])<3
assert max(case["upper_body_max_displacement"] for case in report["cases"])<1e-5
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
        assert sum(r>3 for r in ratios)==case["edges_over_3x"]==0
        floor=min(p.z for p in points)
        height=max(p.z for p in points)-floor
        protected=[i for i,p in enumerate(points) if p.z>floor+height*.60]
        assert max((moved[i]-points[i]).length for i in protected)<height*1e-5
        if case["side"]:
            cx=(min(p.x for p in points)+max(p.x for p in points))/2
            sign=1 if case["side"]=="L" else -1
            core=[i for i,p in enumerate(points) if .04<sign*(p.x-cx)/height<.08 and .08<(p.z-floor)/height<.20 and -.03<p.y/height<.01]
            assert len(core)>10
            assert sum((moved[i]-points[i]).length for i in core)/len(core)>height*.025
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
print("THIGH_REFINEMENT_VALIDATION "+json.dumps({"cases":len(report["cases"]),"source_geometry_uv_and_fixed_weights_preserved":True,"model_approved":False}))
