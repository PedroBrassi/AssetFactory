"""Blender integration check: --python this_file -- before.blend after.blend."""
import json
import math
from pathlib import Path
import sys
import bpy
from mathutils import Vector, Quaternion

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts"))
from blender_animation_audit import sha256

args = sys.argv[sys.argv.index("--")+1:]
if len(args)!=2:
    raise ValueError("Informe os blends anterior e corrigido.")
source,result = (Path(value).resolve() for value in args)
report = json.loads((result.parent/"report.json").read_text(encoding="utf-8"))
assert sha256(source)==report["source_sha256"]
bpy.ops.wm.open_mainfile(filepath=str(source))
obj = next(o for o in bpy.context.scene.objects if o.type=="MESH")
original = [tuple(v.co) for v in obj.data.vertices]
faces = [tuple(p.vertices) for p in obj.data.polygons]
uv = [tuple(v.uv) for v in obj.data.uv_layers.active.data]
old_groups = {g.index:g.name for g in obj.vertex_groups}
arms = [{old_groups[g.group]:g.weight for g in v.groups if old_groups[g.group].startswith(("upper_arm.","forearm.","hand."))} for v in obj.data.vertices]
bpy.ops.wm.open_mainfile(filepath=str(result))
obj = next(o for o in bpy.context.scene.objects if o.type=="MESH")
rig = bpy.data.objects["Afrodite_TestRig"]
assert original==[tuple(v.co) for v in obj.data.vertices]
assert faces==[tuple(p.vertices) for p in obj.data.polygons]
assert uv==[tuple(v.uv) for v in obj.data.uv_layers.active.data]
names = {g.index:g.name for g in obj.vertex_groups}
for v in obj.data.vertices:
    assert abs(sum(g.weight for g in v.groups)-1)<1e-5
    current = {names[g.group]:g.weight for g in v.groups if names[g.group].startswith(("upper_arm.","forearm.","hand."))}
    assert all(abs(current.get(k,0)-arms[v.index].get(k,0))<1e-6 for k in set(current)|set(arms[v.index]))
bpy.context.scene.frame_set(1)
assert rig.animation_data and rig.animation_data.action
rig.animation_data.action = None
points = [obj.matrix_world @ v.co for v in obj.data.vertices]
lo,hi = min(p.z for p in points),max(p.z for p in points)
h = hi-lo
cx = (min(p.x for p in points)+max(p.x for p in points))/2
protected = [i for i,p in enumerate(points) if (p.z-lo)/h>.33 or (p.y/h>.04 and .05<(p.z-lo)/h<.31) or (p.y/h<-.10 and .20<(p.z-lo)/h<.31)]
worst,cases = 0,0
for side,sign in (("L",1),("R",1)):
    for angle in (0,30,45,60,90):
        for pb in rig.pose.bones:
            pb.rotation_quaternion = Quaternion()
        pb = rig.pose.bones["shin."+side]
        axis = pb.bone.matrix_local.to_3x3().inverted() @ Vector((1,0,0))
        pb.rotation_quaternion = Quaternion(axis.normalized(),math.radians(sign*angle))
        bpy.context.view_layer.update()
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        try:
            moved = [evaluated.matrix_world @ v.co for v in mesh.vertices]
            ratios = [(moved[e.vertices[0]]-moved[e.vertices[1]]).length/(points[e.vertices[0]]-points[e.vertices[1]]).length for e in obj.data.edges if (points[e.vertices[0]]-points[e.vertices[1]]).length>1e-8]
            assert max(ratios)<3, (side,angle,max(ratios))
            assert max((moved[i]-points[i]).length for i in protected)<h*1e-5
            worst = max(worst,max(ratios))
            own = [i for i,p in enumerate(points) if .08<(p.z-lo)/h<.20 and .04<((p.x-cx)/h if side=="L" else (cx-p.x)/h)<.08 and -.03<p.y/h<.01]
            opposite = [i for i,p in enumerate(points) if .08<(p.z-lo)/h<.20 and -.08<((p.x-cx)/h if side=="L" else (cx-p.x)/h)<-.04 and -.03<p.y/h<.01]
            assert len(own)>10 and len(opposite)>10
            assert max((moved[i]-points[i]).length for i in opposite)<h*1e-5
            if angle>=30:
                assert sum((moved[i]-points[i]).length for i in own)/len(own)>h*.025
            cases += 1
        finally:
            evaluated.to_mesh_clear()
# Follow and verify the immutable source chain down to the exported GLB.
path = source
for _ in range(8):
    parent_report = json.loads((path.parent/"report.json").read_text(encoding="utf-8"))
    path = Path(parent_report["source"])
    assert sha256(path)==parent_report["source_sha256"]
    if path.suffix.lower()==".glb":
        break
else:
    raise AssertionError("GLB de origem não encontrado.")
print("KNEE_VALIDATION "+json.dumps({"cases":cases,"worst_edge_ratio":worst,"geometry_uv_weights_and_source_verified":True}))
