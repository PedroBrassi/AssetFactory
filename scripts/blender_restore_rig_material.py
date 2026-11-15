"""Restore a single-material rig from its original GLB and add controlled test poses."""
import json
import math
from pathlib import Path
import sys
import bpy
from mathutils import Vector,Quaternion

sys.path.insert(0,str(Path(__file__).resolve().parent))
from blender_animation_audit import sha256


def main():
    args=sys.argv[sys.argv.index("--")+1:]
    if len(args)!=3: raise ValueError("Informe rig.blend, original.glb e pasta nova.")
    source,original,target=(Path(p).resolve() for p in args)
    hashes={str(p):sha256(p) for p in (source,original)}
    target.mkdir(parents=True,exist_ok=False)
    bpy.ops.wm.open_mainfile(filepath=str(source))
    scene=bpy.context.scene; scene.frame_set(1)
    objects=[o for o in scene.objects if o.type=="MESH"]
    rigs=[o for o in scene.objects if o.type=="ARMATURE"]
    if len(objects)!=1 or len(rigs)!=1: raise ValueError("Esta recuperação espera uma malha e um esqueleto.")
    obj,rig=objects[0],rigs[0]
    before=set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(original))
    imported=set(bpy.data.objects)-before
    source_meshes=[o for o in imported if o.type=="MESH"]
    if len(source_meshes)!=1 or len(source_meshes[0].data.materials)!=1: raise ValueError("É necessário mapear os materiais manualmente para este modelo.")
    material=source_meshes[0].data.materials[0].copy(); material.name="AF_RestoredOriginal"
    textures=[n for n in material.node_tree.nodes if n.type=="TEX_IMAGE" and n.image]
    if not textures: raise ValueError("O GLB original não contém imagem de textura.")
    material.node_tree.nodes.active=textures[0]
    obj.data.materials.clear(); obj.data.materials.append(material)
    for o in imported: bpy.data.objects.remove(o,do_unlink=True)
    base={pb.name:pb.matrix_basis.copy() for pb in rig.pose.bones}
    rig.animation_data.action=None
    scene.frame_start=1; scene.frame_end=120; scene.render.fps=30
    cases=((1,"rest",None,(1,0,0),0),(30,"knee_60","calf_l",(1,0,0),60),
           (60,"elbow_75","lowerarm_l",(0,1,0),-75),(90,"shoulder_45","upperarm_l",(0,1,0),-45),
           (120,"rest_end",None,(1,0,0),0))
    scene.display.shading.color_type="TEXTURE"
    camera=scene.camera; front_pos,front_rot=camera.location.copy(),camera.rotation_euler.copy()
    points=[obj.matrix_world @ v.co for v in obj.data.vertices]
    low=Vector(tuple(min(p[i] for p in points) for i in range(3))); high=Vector(tuple(max(p[i] for p in points) for i in range(3)))
    center,h=(low+high)/2,max(high-low)
    # The previous review ends with a side camera; explicitly choose the front.
    front_pos=center+Vector((0,-1,0))*h*3; front_rot=(center-front_pos).to_track_quat("-Z","Y").to_euler()
    for frame,label,bone,axis,angle in cases:
        scene.frame_set(frame)
        for pb in rig.pose.bones:
            pb.matrix_basis=base[pb.name]; pb.rotation_mode="QUATERNION"
        if bone:
            pb=rig.pose.bones.get(bone)
            if not pb: raise ValueError("Mapeamento de ossos incompatível: "+bone)
            local_axis=(rig.matrix_world.to_3x3() @ pb.bone.matrix_local.to_3x3()).inverted() @ Vector(axis)
            pb.rotation_quaternion=pb.rotation_quaternion @ Quaternion(local_axis.normalized(),math.radians(angle))
        for pb in rig.pose.bones: pb.keyframe_insert(data_path="rotation_quaternion",frame=frame)
        scene.timeline_markers.new(label,frame=frame)
        if frame!=120:
            camera.location,camera.rotation_euler=front_pos,front_rot
            if frame==30:
                camera.location=center+Vector((1,0,0))*h*3
                camera.rotation_euler=(center-camera.location).to_track_quat("-Z","Y").to_euler()
            scene.render.filepath=str(target/(label+".png")); bpy.ops.render.render(write_still=True)
    rig.animation_data.action.name="AF_AccuRIG_ControlledChecks"
    scene.frame_set(1); camera.location,camera.rotation_euler=front_pos,front_rot
    bpy.ops.object.select_all(action="DESELECT"); obj.select_set(True); rig.select_set(True); bpy.context.view_layer.objects.active=rig
    bpy.ops.export_scene.gltf(filepath=str(target/"textured_rig.glb"),export_format="GLB",use_selection=True,
        export_animations=True,export_animation_mode="ACTIVE_ACTIONS",export_force_sampling=True,export_all_influences=True)
    bpy.ops.file.pack_all(); bpy.ops.wm.save_as_mainfile(filepath=str(target/"textured_rig.blend"))
    for path,digest in hashes.items():
        if sha256(Path(path))!=digest: raise RuntimeError("Origem modificada durante o teste.")
    report={"sources":hashes,"material":material.name,"textures":[{"name":n.image.name,"size":list(n.image.size)} for n in textures],
            "frames":{str(c[0]):c[1] for c in cases},"status":"CONTROLLED_REVIEW_NOT_GAME_APPROVED",
            "limitations":"Usa o rig externo já fornecido somente para comparação. O novo fluxo Rigify é independente deste arquivo."}
    (target/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    print("RESTORED_RIG "+json.dumps(report))


if __name__=="__main__": main()
