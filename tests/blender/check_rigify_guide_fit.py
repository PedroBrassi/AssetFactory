"""Blender regression for connected-guide affine fitting, including negative Z."""
from pathlib import Path
import sys
import bpy
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts"))
import blender_animation_workspace as backend

args=sys.argv[sys.argv.index("--")+1:]
if len(args)!=1: raise ValueError("Informe um projeto de pontos com model.glb.")
folder=Path(args[0]).resolve()
bpy.ops.wm.read_factory_settings(use_empty=True)
backend.enable_rigify(); bpy.ops.object.armature_basic_human_metarig_add()
template={b.name:(b.head_local.copy(),b.tail_local.copy()) for b in bpy.context.object.data.bones}
top=max(max(head.z,tail.z) for head,tail in template.values())
objects,guide=backend.fresh_scene(folder)
points=backend.points_of(objects)
low=Vector(tuple(min(p[i] for p in points) for i in range(3)))
high=Vector(tuple(max(p[i] for p in points) for i in range(3)))
scale=(high.z-low.z)/top
offset=Vector(((low.x+high.x)/2,(low.y+high.y)/2,low.z))
error=0
for bone in guide.data.bones:
    head,tail=template[bone.name]
    error=max(error,(bone.head_local-(head*scale+offset)).length,(bone.tail_local-(tail*scale+offset)).length)
    if bone.use_connect:
        assert bone.parent and (bone.head_local-bone.parent.tail_local).length<1e-6
assert error<1e-6, error
assert max(b.tail_local.z for b in guide.data.bones)<=high.z+1e-6
assert min(min(b.head_local.z,b.tail_local.z) for b in guide.data.bones)>=low.z-1e-6
print("GUIDE_AFFINE_FIT_OK",len(template),"bones; max error",error,"model ground",low.z)
