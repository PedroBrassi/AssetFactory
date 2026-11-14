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
forearms = [{old_groups[g.group]:g.weight for g in v.groups if old_groups[g.group].startswith(("forearm.","hand."))} for v in obj.data.vertices]
bpy.ops.wm.open_mainfile(filepath=str(result))
obj = next(o for o in bpy.context.scene.objects if o.type=="MESH")
rig = bpy.data.objects["Afrodite_TestRig"]
assert original==[tuple(v.co) for v in obj.data.vertices]
assert faces==[tuple(p.vertices) for p in obj.data.polygons]
assert uv==[tuple(v.uv) for v in obj.data.uv_layers.active.data]
names = {g.index:g.name for g in obj.vertex_groups}
for v in obj.data.vertices:
    assert abs(sum(g.weight for g in v.groups)-1)<1e-5
    current = {names[g.group]:g.weight for g in v.groups if names[g.group].startswith(("forearm.","hand."))}
    assert all(abs(current.get(k,0)-forearms[v.index].get(k,0))<1e-6 for k in set(current)|set(forearms[v.index]))
bpy.context.scene.frame_set(1)
assert rig.animation_data and rig.animation_data.action
rig.animation_data.action = None
points = [obj.matrix_world @ v.co for v in obj.data.vertices]
lo,hi = min(p.z for p in points),max(p.z for p in points)
h = hi-lo
cx = (min(p.x for p in points)+max(p.x for p in points))/2
protected = [i for i,p in enumerate(points) if (abs(p.x-cx)<h*.08 and (p.z-lo)/h<.68) or (p.y/h>.09 and (p.z-lo)/h>.57)]
worst,cases = 0,0
for side,sign in (("L",-1),("R",1)):
    for angle in (0,15,30,45,60):
        for pb in rig.pose.bones:
            pb.rotation_quaternion = Quaternion()
        pb = rig.pose.bones["upper_arm."+side]
        axis = pb.bone.matrix_local.to_3x3().inverted() @ Vector((0,1,0))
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
print("SHOULDER_VALIDATION "+json.dumps({"cases":cases,"worst_edge_ratio":worst,"geometry_uv_weights_and_source_verified":True}))
