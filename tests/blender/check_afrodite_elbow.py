"""Run with Blender: --background --python-exit-code 1 --python this_file -- old.blend new.blend."""
import bpy,sys,json,math
from pathlib import Path
from mathutils import Quaternion,Vector
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'scripts'))
from blender_animation_audit import sha256
args=sys.argv[sys.argv.index('--')+1:]
if len(args)!=2: raise ValueError('Informe o blend anterior e o blend corrigido.')
source,result=(Path(value).resolve() for value in args)
base_report=json.loads((source.parent/'report.json').read_text(encoding='utf-8'))
report=json.loads((result.parent/'report.json').read_text(encoding='utf-8'))
assert sha256(source)==report['source_sha256']
bpy.ops.wm.open_mainfile(filepath=str(source)); o=next(o for o in bpy.context.scene.objects if o.type=='MESH')
original=[v.co.copy() for v in o.data.vertices]; uv=[tuple(v.uv) for v in o.data.uv_layers.active.data]
bpy.ops.wm.open_mainfile(filepath=str(result)); o=next(o for o in bpy.context.scene.objects if o.type=='MESH'); rig=bpy.data.objects['Afrodite_TestRig']
assert all((v.co-original[v.index]).length<1e-8 for v in o.data.vertices)
assert uv==[tuple(v.uv) for v in o.data.uv_layers.active.data]
assert all(abs(sum(g.weight for g in v.groups)-1)<1e-5 for v in o.data.vertices)
bpy.context.scene.frame_set(1); rig.animation_data.action=None
points=[o.matrix_world @ v.co for v in o.data.vertices]; lo=min(p.z for p in points); h=max(p.z for p in points)-lo; cx=(max(p.x for p in points)+min(p.x for p in points))/2
protected=[i for i,p in enumerate(points) if abs(p.x-cx)<h*.16 and (p.z-lo)/h<.65]
worst=0; cases=0
for side,sign in [('L',-1),('R',1)]:
 for angle in (0,30,60,75,90):
  for pb in rig.pose.bones: pb.rotation_quaternion=Quaternion()
  pb=rig.pose.bones['forearm.'+side]; axis=pb.bone.matrix_local.to_3x3().inverted() @ Vector((0,1,0)); pb.rotation_quaternion=Quaternion(axis.normalized(),math.radians(angle*sign))
  bpy.context.view_layer.update(); e=o.evaluated_get(bpy.context.evaluated_depsgraph_get()); m=e.to_mesh()
  try:
   moved=[e.matrix_world @ v.co for v in m.vertices]
   ratios=[(moved[edge.vertices[0]]-moved[edge.vertices[1]]).length/(points[edge.vertices[0]]-points[edge.vertices[1]]).length for edge in o.data.edges if (points[edge.vertices[0]]-points[edge.vertices[1]]).length>1e-8]
   assert max(ratios)<3, (side,angle,max(ratios))
   assert max((moved[i]-points[i]).length for i in protected)<h*1e-5
   worst=max(worst,max(ratios)); cases+=1
  finally: e.to_mesh_clear()
assert sha256(Path(base_report['source']))==base_report['source_sha256']
print('ELBOW_VALIDATION',json.dumps({'cases':cases,'sides':['L','R'],'angles':[0,30,60,75,90],'worst_edge_ratio':worst,'protected_central_vertices':len(protected),'geometry_uv_and_original_preserved':True}))
