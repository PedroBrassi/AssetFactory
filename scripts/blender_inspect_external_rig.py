"""Inspect an external FBX rig using isolated input copies and immutable reports."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import bpy
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from blender_animation_audit import sha256


def geometry():
    result = []
    for obj in bpy.context.scene.objects:
        if obj.type!="MESH": continue
        points = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
        result.append({"name":obj.name,"vertices":len(obj.data.vertices),"faces":len(obj.data.polygons),
                       "triangles":sum(len(p.vertices)-2 for p in obj.data.polygons),
                       "uv_layers":len(obj.data.uv_layers),"materials":len(obj.data.materials),
                       "dimensions_world":[max(p[i] for p in points)-min(p[i] for p in points) for i in range(3)]})
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("destination",type=Path)
    parser.add_argument("--reference",type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    source,target = args.source.resolve(),args.destination.resolve()
    reference = args.reference.resolve() if args.reference else None
    inputs = [p for p in (source,reference) if p]
    for p in inputs:
        if not p.is_file() or p.suffix.lower()!=".fbx": raise ValueError("É necessário um FBX existente.")
    hashes = {str(p):sha256(p) for p in inputs}
    target.mkdir(parents=True,exist_ok=False)
    copied = target/"input"; copied.mkdir()
    for p in inputs:
        output = copied/p.name
        if output.exists() and sha256(output)!=hashes[str(p)]: raise ValueError("Nomes de entrada conflitantes.")
        shutil.copy2(p,output)
        for folder in (p.parent/(p.stem+".fbm"),p.parent/"textures"):
            if folder.is_dir() and not (copied/folder.name).exists():
                shutil.copytree(folder,copied/folder.name)
    report = {"source":str(source),"source_sha256":hashes[str(source)],"status":"STRUCTURAL_REVIEW_ONLY"}
    if reference:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.fbx(filepath=str(copied/reference.name),use_image_search=False)
        report["reference"] = {"source":str(reference),"sha256":hashes[str(reference)],"meshes":geometry()}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(copied/source.name),use_image_search=False)
    scene = bpy.context.scene
    report["meshes"] = geometry()
    report["armatures"] = [{"name":o.name,"bones":len(o.data.bones),
                            "bone_names":[b.name for b in o.data.bones],
                            "root_bones":[b.name for b in o.data.bones if b.parent is None]} for o in scene.objects if o.type=="ARMATURE"]
    report["actions"] = [{"name":a.name,"frames":list(a.frame_range),"slots":len(a.slots)} for a in bpy.data.actions]
    report["fps"] = scene.render.fps/scene.render.fps_base
    report["skinning"] = []
    for obj in scene.objects:
        if obj.type!="MESH": continue
        rig = obj.find_armature()
        bone_names = {b.name for b in rig.data.bones if b.use_deform} if rig else set()
        groups = {g.index:g.name for g in obj.vertex_groups}
        sums,influences = [],[]
        for v in obj.data.vertices:
            weights = [g.weight for g in v.groups if groups[g.group] in bone_names and g.weight>1e-8]
            sums.append(sum(weights)); influences.append(len(weights))
        report["skinning"].append({"mesh":obj.name,"armature":rig.name if rig else None,
                                    "weighted_vertices":sum(s>1e-8 for s in sums),"unweighted_vertices":sum(s<=1e-8 for s in sums),
                                    "min_weight_sum":min(sums,default=0),"max_weight_sum":max(sums,default=0),
                                    "vertices_not_normalized_1e_4":sum(abs(s-1)>1e-4 for s in sums),
                                    "maximum_influences":max(influences,default=0)})
    report["images"] = [{"name":i.name,"size":list(i.size),"has_data":i.has_data,"packed":bool(i.packed_file)} for i in bpy.data.images if i.source=="FILE"]
    rigs = [o for o in scene.objects if o.type=="ARMATURE"]
    active = rigs[0].animation_data.action if rigs and rigs[0].animation_data else None
    report["active_action"] = active.name if active else None
    if active: scene.frame_set(int(active.frame_range[0]))
    points = [o.matrix_world @ Vector(p) for o in scene.objects if o.type=="MESH" for p in o.bound_box]
    if not points: raise ValueError("Nenhuma malha importada.")
    low = Vector(tuple(min(p[i] for p in points) for i in range(3)))
    high = Vector(tuple(max(p[i] for p in points) for i in range(3)))
    center,span = (low+high)/2,max(high-low)
    data = bpy.data.cameras.new("ExternalRigReview")
    camera = bpy.data.objects.new("ExternalRigReview",data); scene.collection.objects.link(camera); scene.camera=camera
    data.type="ORTHO"; data.ortho_scale=span*1.25; data.clip_end=max(100,span*20)
    data.clip_start=max(.0001,span/10000)
    scene.render.engine="BLENDER_WORKBENCH"; scene.display.shading.color_type="MATERIAL"
    scene.display.shading.show_cavity=True; scene.display.shading.background_type="WORLD"
    scene.world=bpy.data.worlds.new("ReviewWorld"); scene.world.color=(.06,.06,.06)
    scene.render.resolution_x=scene.render.resolution_y=640; scene.render.resolution_percentage=100
    for label,axis in (("front",(0,-1,0)),("side",(1,0,0))):
        camera.location=center+Vector(axis)*span*3; camera.rotation_euler=(center-camera.location).to_track_quat("-Z","Y").to_euler()
        scene.render.filepath=str(target/(label+".png")); bpy.ops.render.render(write_still=True)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(target/"review.blend"))
    for p,digest in hashes.items():
        if sha256(Path(p))!=digest: raise RuntimeError("Um FBX de origem mudou durante a revisão.")
    report["limitations"]=["Cobertura de pesos não garante deformação correta, colisão ou qualidade artística.",
                            "A comparação geométrica registra contagens, não prova equivalência exata entre formatos ou poses.",
                            "As prévias usam material neutro; não aprovam aparência de texturas no Godot."]
    (target/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    print("EXTERNAL_RIG_REVIEW "+json.dumps({"armatures":[{"name":r["name"],"bones":r["bones"]} for r in report["armatures"]],
          "actions":report["actions"],"skinning":report["skinning"],"images":report["images"],"meshes":report["meshes"]}))


if __name__=="__main__": main()
