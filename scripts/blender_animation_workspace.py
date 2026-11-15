"""Local Blender/Rigify workflow. Manual guide points are bound to the model hash."""
import json
import math
from pathlib import Path
import sys
import uuid
from datetime import datetime
import bpy
import addon_utils
from mathutils import Vector, Quaternion
from mathutils.kdtree import KDTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from services.animation_workspace import load_project,load_landmarks,validate_landmarks,write_json,digest


def enable_rigify():
    # Session only: never call save_userpref.
    addon_utils.enable("rigify",default_set=True,persistent=False)
    if "rigify" not in bpy.context.preferences.addons: raise RuntimeError("Rigify não está disponível neste Blender.")


def meshes():
    return [o for o in bpy.context.scene.objects if o.type=="MESH"]


def points_of(objects):
    return [o.matrix_world @ v.co for o in objects for v in o.data.vertices]


def fresh_scene(folder):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    enable_rigify()
    bpy.ops.import_scene.gltf(filepath=str(folder/"model.glb"))
    if any(o.type=="ARMATURE" for o in bpy.context.scene.objects): raise ValueError("Use o GLB estático, sem esqueleto existente.")
    objects=meshes()
    if not objects: raise ValueError("Modelo sem malhas.")
    points=points_of(objects)
    low=Vector(tuple(min(p[i] for p in points) for i in range(3)))
    high=Vector(tuple(max(p[i] for p in points) for i in range(3)))
    if high.z-low.z<1e-6: raise ValueError("Modelo sem altura válida no eixo Z do Blender.")
    bpy.ops.object.armature_basic_human_metarig_add()
    meta=bpy.context.object; meta.name="AssetFactory_Guide"; meta.show_in_front=True
    max_z=max(max(b.head_local.z,b.tail_local.z) for b in meta.data.bones)
    scale=(high.z-low.z)/max_z
    center=(low+high)/2
    bpy.ops.object.mode_set(mode="EDIT")
    # Connected endpoints share a position. Snapshot before changing parents,
    # otherwise a child's head receives the translation/scale a second time.
    original={b.name:(b.head.copy(),b.tail.copy(),b.use_connect) for b in meta.data.edit_bones}
    for b in meta.data.edit_bones: b.use_connect=False
    for b in meta.data.edit_bones:
        head,tail,_=original[b.name]
        b.head=head*scale+Vector((center.x,center.y,low.z))
        b.tail=tail*scale+Vector((center.x,center.y,low.z))
    for b in meta.data.edit_bones: b.use_connect=original[b.name][2]
    bpy.ops.object.mode_set(mode="OBJECT")
    return objects,meta


def capture(meta,project,approved):
    bpy.ops.object.select_all(action="DESELECT")
    meta.select_set(True)
    bpy.context.view_layer.objects.active=meta
    bpy.ops.object.transform_apply(location=True,rotation=True,scale=True)
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        bones={b.name:{"head":list(meta.matrix_world @ b.head),"tail":list(meta.matrix_world @ b.tail),"roll":b.roll} for b in meta.data.edit_bones}
    finally: bpy.ops.object.mode_set(mode="OBJECT")
    return {"schema_version":1,"model_sha256":project["model_sha256"],"space":"BLENDER_WORLD",
            "backend":"rigify_basic_human","approved":approved,"revision":uuid.uuid4().hex,
            "bones":bones}


def apply_points(meta,data):
    if set(data["bones"])!={b.name for b in meta.data.bones}: raise ValueError("O conjunto de articulações é incompatível com este guia Rigify.")
    bpy.context.view_layer.objects.active=meta
    bpy.ops.object.mode_set(mode="EDIT")
    connected={b.name:b.use_connect for b in meta.data.edit_bones}
    for b in meta.data.edit_bones: b.use_connect=False
    for b in meta.data.edit_bones:
        values=data["bones"][b.name]
        b.head=Vector(values["head"]); b.tail=Vector(values["tail"])
        b.roll=values.get("roll",b.roll)
    for b in meta.data.edit_bones: b.use_connect=connected[b.name]
    bpy.ops.object.mode_set(mode="OBJECT")
    for b in meta.data.bones:
        if (b.head_local-Vector(data["bones"][b.name]["head"])).length>1e-4 or (b.tail_local-Vector(data["bones"][b.name]["tail"])).length>1e-4:
            raise ValueError("Pontos conectados inconsistentes. Corrija e salve pelo editor do Blender.")


class AF_OT_save_points(bpy.types.Operator):
    bl_idname="assetfactory.save_points"
    bl_label="Salvar e confirmar pontos"
    bl_description="Salva uma revisão dos pontos deste modelo para gerar o rig"
    def execute(self,context):
        try:
            folder=Path(context.scene["assetfactory_workspace"])
            project=load_project(folder)
            meta=bpy.data.objects.get("AssetFactory_Guide")
            if not meta: raise ValueError("Guia não encontrado.")
            if context.object and context.object.mode!="OBJECT": bpy.ops.object.mode_set(mode="OBJECT")
            data=capture(meta,project,True)
            validate_landmarks(data,project["model_sha256"])
            history=folder/"landmarks_versions"; history.mkdir(exist_ok=True)
            write_json(history/(data["revision"]+".json"),data)
            write_json(folder/"landmarks.json",data)
            bpy.ops.wm.save_as_mainfile(filepath=str(folder/"editor.blend"))
            self.report({"INFO"},"Pontos confirmados. Volte ao AssetFactory e clique Atualizar.")
            return {"FINISHED"}
        except Exception as error:
            self.report({"ERROR"},str(error)); return {"CANCELLED"}


class AF_PT_points(bpy.types.Panel):
    bl_label="AssetFactory — pontos"
    bl_idname="AF_PT_points"
    bl_space_type="VIEW_3D"
    bl_region_type="UI"
    bl_category="AssetFactory"
    def draw(self,context):
        layout=self.layout
        for line in ("Selecione AssetFactory_Guide.","Tab: ajuste as pontas dos ossos.","Confira frente e lateral.","O guia inicial é uma sugestão."):
            layout.label(text=line)
        layout.operator("assetfactory.save_points")


def coverage(objects,rig):
    names={b.name for b in rig.data.bones if b.use_deform}
    missing=0; total=0
    for obj in objects:
        groups={g.index:g.name for g in obj.vertex_groups}
        for v in obj.data.vertices:
            total+=1
            if sum(g.weight for g in v.groups if groups[g.group] in names)<1e-6: missing+=1
    return missing,total


def heat(objects,rig):
    if bpy.context.object and bpy.context.object.mode!="OBJECT": bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects: obj.select_set(True)
    rig.select_set(True); bpy.context.view_layer.objects.active=rig
    try: bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    except RuntimeError: pass
    return coverage(objects,rig)


def normalize_weights(objects,rig):
    deform={b.name for b in rig.data.bones if b.use_deform}
    for obj in objects:
        groups={g.index:g for g in obj.vertex_groups if g.name in deform}
        for vertex in obj.data.vertices:
            entries=[(g.group,g.weight) for g in vertex.groups if g.group in groups]
            strongest=sorted(((i,w) for i,w in entries if w>1e-8),key=lambda pair:pair[1],reverse=True)[:4]
            total=sum(w for _,w in strongest)
            if total<=0: raise RuntimeError("Um vértice ficou sem pesos de deformação.")
            for index,_ in entries: groups[index].remove([vertex.index])
            for index,weight in strongest: groups[index].add([vertex.index],weight/total,"REPLACE")


def bind(objects,rig):
    missing,total=heat(objects,rig)
    if missing==0: return {"method":"blender_heat","unweighted":0,"vertices":total}
    # A closed voxel proxy can solve heat failures on open or disconnected surfaces.
    coords=[]; faces=[]
    for obj in objects:
        offset=len(coords)
        coords += [obj.matrix_world @ v.co for v in obj.data.vertices]
        faces += [tuple(offset+i for i in p.vertices) for p in obj.data.polygons]
    mesh=bpy.data.meshes.new("AF_WeightProxy"); mesh.from_pydata(coords,[],faces); mesh.update()
    proxy=bpy.data.objects.new("AF_WeightProxy",mesh); bpy.context.scene.collection.objects.link(proxy)
    try:
        bpy.ops.object.select_all(action="DESELECT"); proxy.select_set(True); bpy.context.view_layer.objects.active=proxy
        height=max(p.z for p in coords)-min(p.z for p in coords)
        mesh.remesh_voxel_size=height/96
        bpy.ops.object.voxel_remesh()
        proxy_missing,_=heat([proxy],rig)
        if proxy_missing: raise RuntimeError("Os pesos automáticos falharam também na cópia voxel. Revise os pontos ou a malha.")
        bone_names={b.name for b in rig.data.bones if b.use_deform}
        proxy_groups={g.index:g.name for g in proxy.vertex_groups if g.name in bone_names}
        tree=KDTree(len(proxy.data.vertices))
        for v in proxy.data.vertices: tree.insert(proxy.matrix_world @ v.co,v.index)
        tree.balance()
        for obj in objects:
            for group in list(obj.vertex_groups):
                if group.name in bone_names: obj.vertex_groups.remove(group)
            groups={name:obj.vertex_groups.new(name=name) for name in proxy_groups.values()}
            for vertex in obj.data.vertices:
                combined={}
                for _,index,distance in tree.find_n(obj.matrix_world @ vertex.co,4):
                    factor=1/max(distance,height*1e-5)**2
                    for g in proxy.data.vertices[index].groups:
                        if g.group in proxy_groups:
                            name=proxy_groups[g.group]; combined[name]=combined.get(name,0)+factor*g.weight
                strongest=sorted(combined.items(),key=lambda p:p[1],reverse=True)[:4]
                norm=sum(w for _,w in strongest)
                if norm<=0: raise RuntimeError("Não foi possível transferir pesos para um vértice.")
                for name,w in strongest: groups[name].add([vertex.index],w/norm,"REPLACE")
        missing,total=coverage(objects,rig)
        if missing: raise RuntimeError("Restaram vértices sem pesos.")
        return {"method":"voxel_proxy_transfer","unweighted":missing,"vertices":total,"approximate":True}
    finally:
        bpy.data.objects.remove(proxy,do_unlink=True)


def preview_motion(rig):
    # Rigify's IK_FK=1 selects FK (the IK constraint influence is 1-IK_FK).
    for pb in rig.pose.bones:
        if "IK_FK" in pb: pb["IK_FK"]=1.0
    for collection in rig.data.collections_all:
        if "(FK)" in collection.name: collection.is_visible=True
        elif "(IK)" in collection.name: collection.is_visible=False
    scene=bpy.context.scene; scene.frame_start=1; scene.frame_end=61; scene.render.fps=30
    controls=["thigh_fk.L","thigh_fk.R","shin_fk.L","shin_fk.R","upper_arm_fk.L","upper_arm_fk.R"]
    for frame in range(1,62,5):
        scene.frame_set(frame)
        phase=(frame-1)/60*math.tau
        for name in controls:
            pb=rig.pose.bones.get(name)
            if not pb: raise RuntimeError("Rigify gerou controles incompatíveis.")
            sign=1 if name.endswith(".L") else -1
            angle=math.sin(phase)*sign*.24
            if name.startswith("shin"): angle=max(0,math.sin(phase)*sign)*.40
            if name.startswith("upper_arm"): angle=-angle*.6
            world_axis=Vector((1,0,0))
            axis=(rig.matrix_world.to_3x3() @ pb.bone.matrix_local.to_3x3()).inverted() @ world_axis
            pb.rotation_mode="QUATERNION"; pb.rotation_quaternion=Quaternion(axis.normalized(),angle)
            pb.keyframe_insert(data_path="rotation_quaternion",frame=frame)
    if rig.animation_data and rig.animation_data.action: rig.animation_data.action.name="AF_MovementPreview"
    scene.frame_set(1)


def generate(folder):
    project=load_project(folder); data=load_landmarks(folder)
    run=folder/("rig_"+datetime.now().strftime("%Y%m%d_%H%M%S_")+uuid.uuid4().hex[:6]); run.mkdir()
    write_json(run/"points_used.json",data)
    objects,meta=fresh_scene(folder); apply_points(meta,data)
    bpy.context.view_layer.objects.active=meta; bpy.ops.pose.rigify_generate()
    rig=bpy.context.object
    report={"status":"NEEDS_REVIEW","backend":"blender_rigify","model_sha256":project["model_sha256"],"points_revision":data["revision"]}
    try:
        report["binding"]=bind(objects,rig)
        normalize_weights(objects,rig)
        report["binding"].update(normalized=True,maximum_influences=4)
        preview_motion(rig)
        meta.hide_set(True); meta.hide_render=True
        bpy.ops.object.select_all(action="DESELECT")
        for obj in objects: obj.select_set(True)
        rig.select_set(True); bpy.context.view_layer.objects.active=rig
        bpy.ops.export_scene.gltf(filepath=str(run/"model.glb"),export_format="GLB",use_selection=True,
            export_animations=True,export_animation_mode="ACTIVE_ACTIONS",export_force_sampling=True,export_def_bones=True,export_all_influences=True)
        report["glb"]=str(run/"model.glb")
        report["status"]="READY_FOR_VISUAL_REVIEW"
    except Exception as error:
        report["status"]="NEEDS_WEIGHT_REVIEW"; report["error"]=str(error)
    bpy.ops.file.pack_all(); bpy.ops.wm.save_as_mainfile(filepath=str(run/"rig.blend"))
    report["blend"]=str(run/"rig.blend")
    report["limitations"]="Prévia em espaço fixo, sem contato dos pés, validação de colisão, dedos ou simulação de roupa. Revise pesos e articulações antes do jogo."
    write_json(run/"report.json",report); write_json(folder/"latest_run.json",{"report":str(run/"report.json")})
    print("AF_RESULT "+json.dumps({"workspace":str(folder),"report":str(run/"report.json"),"status":report["status"]}))


def main():
    mode,raw=sys.argv[sys.argv.index("--")+1:]
    folder=Path(raw).resolve(); project=load_project(folder)
    if mode=="prepare":
        if (folder/"landmarks.json").exists() or (folder/"editor.blend").exists(): raise FileExistsError("O projeto já foi preparado; use o editor para ajustar os pontos.")
        objects,meta=fresh_scene(folder)
        write_json(folder/"landmarks.json",capture(meta,project,False))
        bpy.context.scene["assetfactory_workspace"]=str(folder)
        points=points_of(objects); low=min(p.z for p in points); height=max(p.z for p in points)-low
        center=Vector(((min(p.x for p in points)+max(p.x for p in points))/2,(min(p.y for p in points)+max(p.y for p in points))/2,low+height/2))
        for area in bpy.context.screen.areas:
            if area.type=="VIEW_3D":
                area.spaces.active.show_region_ui=True
                region=area.spaces.active.region_3d
                region.view_location=center; region.view_distance=height*1.8
                region.view_rotation=Quaternion((1,0,0),math.pi/2); region.view_perspective="ORTHO"
        bpy.ops.wm.save_as_mainfile(filepath=str(folder/"editor.blend"))
    elif mode=="edit":
        enable_rigify(); bpy.ops.wm.open_mainfile(filepath=str(folder/"editor.blend"))
        bpy.utils.register_class(AF_OT_save_points); bpy.utils.register_class(AF_PT_points)
        bpy.context.scene["assetfactory_workspace"]=str(folder)
    elif mode=="generate": generate(folder)
    elif mode=="view":
        pointer=json.loads((folder/"latest_run.json").read_text(encoding="utf-8"))
        report=json.loads(Path(pointer["report"]).read_text(encoding="utf-8"))
        enable_rigify(); bpy.ops.wm.open_mainfile(filepath=report["blend"])
    else: raise ValueError("Operação desconhecida.")


if __name__=="__main__": main()
