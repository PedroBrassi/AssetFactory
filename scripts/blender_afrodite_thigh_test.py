"""Diagnostic thigh poses and lower-leg/skirt intersection samples; not a walk cycle."""
import json
import math
from pathlib import Path
import sys
import bpy
import bmesh
from mathutils import Vector, Quaternion
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

sys.path.insert(0,str(Path(__file__).resolve().parent))
from blender_animation_audit import sha256


def lower_leg_labels(obj,points):
    low = min(p.z for p in points)
    h = max(p.z for p in points)-low
    cx = (min(p.x for p in points)+max(p.x for p in points))/2
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        bm.transform(obj.matrix_world)
        bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=1e-6)
        bm.verts.ensure_lookup_table()
        bm.verts.index_update()
        allowed = {v for v in bm.verts if v.co.z<low+h*.31}
        seen,parts = set(),[]
        for start in allowed:
            if start in seen: continue
            stack,part = [start],[]
            seen.add(start)
            while stack:
                v = stack.pop(); part.append(v)
                for edge in v.link_edges:
                    other = edge.other_vert(v)
                    if other in allowed and other not in seen:
                        seen.add(other); stack.append(other)
            parts.append(part)
        labels = {}
        for side,sign in (("L",1),("R",-1)):
            candidates = [p for p in parts if len(p)>200 and min(v.co.z for v in p)<low+h*.01
                          and max(v.co.z for v in p)>low+h*.28 and min(sign*(v.co.x-cx) for v in p)>0]
            if len(candidates)!=1:
                raise RuntimeError("Identificação das pernas ambígua.")
            labels.update({v.index:side for v in candidates[0]})
        tree = KDTree(len(bm.verts))
        for v in bm.verts: tree.insert(v.co,v.index)
        tree.balance()
        result = []
        for p in points:
            _,index,distance = tree.find(p)
            if distance>2e-6: raise RuntimeError("Mapeamento da malha inválido.")
            result.append(labels.get(index))
        return result
    finally:
        bm.free()


def main():
    args = sys.argv[sys.argv.index("--")+1:]
    if len(args)!=2: raise ValueError("Informe o blend corrigido e uma pasta nova.")
    source,target = (Path(value).resolve() for value in args)
    digest = sha256(source)
    target.mkdir(parents=True,exist_ok=False)
    bpy.ops.wm.open_mainfile(filepath=str(source))
    scene = bpy.context.scene
    scene.frame_set(1)
    obj = next(o for o in scene.objects if o.type=="MESH")
    rig = bpy.data.objects["Afrodite_TestRig"]
    points = [obj.matrix_world @ v.co for v in obj.data.vertices]
    low = min(p.z for p in points); h = max(p.z for p in points)-low
    cx = (min(p.x for p in points)+max(p.x for p in points))/2
    labels = lower_leg_labels(obj,points)
    leg_faces = [tuple(p.vertices) for p in obj.data.polygons if all(labels[i] is not None for i in p.vertices)]
    cloth_faces = [tuple(p.vertices) for p in obj.data.polygons if all(labels[i] is None for i in p.vertices)
                   and max(points[i].z for i in p.vertices)<low+h*.45 and min(points[i].z for i in p.vertices)>low+h*.02]
    protected = [i for i,p in enumerate(points) if (p.z-low)/h>.60]
    rest_edges = [(points[e.vertices[0]]-points[e.vertices[1]]).length for e in obj.data.edges]
    camera = scene.camera
    front_pos,front_rot = camera.location.copy(),camera.rotation_euler.copy()
    center = Vector((cx,(min(p.y for p in points)+max(p.y for p in points))/2,low+h/2))
    cases = [(1,"rest",None,0,0),(150,"left_forward","L",-20,0),(180,"left_back","L",15,0),
             (210,"right_forward","R",-20,0),(240,"right_back","R",15,0),
             (270,"left_step","L",-20,40),(300,"right_step","R",-20,40),(330,"rest_end",None,0,0)]
    records = []
    for frame,label,side,thigh_angle,knee_angle in cases:
        scene.frame_set(frame)
        for pb in rig.pose.bones:
            pb.rotation_mode = "QUATERNION"; pb.rotation_quaternion = Quaternion()
        if side:
            for part,angle in (("thigh",thigh_angle),("shin",knee_angle)):
                pb = rig.pose.bones[part+"."+side]
                axis = pb.bone.matrix_local.to_3x3().inverted() @ Vector((1,0,0))
                pb.rotation_quaternion = Quaternion(axis.normalized(),math.radians(angle))
        # Leave original joint test keys intact; extend only the range after frame 120.
        if frame>120:
            for pb in rig.pose.bones: pb.keyframe_insert(data_path="rotation_quaternion",frame=frame)
            scene.timeline_markers.new(label,frame=frame)
        bpy.context.view_layer.update()
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()); mesh = evaluated.to_mesh()
        try:
            moved = [evaluated.matrix_world @ v.co for v in mesh.vertices]
            ratios = [(moved[e.vertices[0]]-moved[e.vertices[1]]).length/rest_edges[i] for i,e in enumerate(obj.data.edges) if rest_edges[i]>1e-8]
            legs = BVHTree.FromPolygons(moved,leg_faces,all_triangles=True)
            cloth = BVHTree.FromPolygons(moved,cloth_faces,all_triangles=True)
            overlaps = legs.overlap(cloth)
            records.append({"frame":frame,"name":label,"side":side,"thigh_degrees":thigh_angle,"knee_degrees":knee_angle,
                            "max_edge_ratio":max(ratios),"edges_over_3x":sum(r>3 for r in ratios),
                            "lower_leg_skirt_intersection_pairs":len(overlaps),
                            "upper_body_max_displacement":max((moved[i]-points[i]).length for i in protected)})
        finally:
            evaluated.to_mesh_clear()
        if frame!=330:
            for view in ("front","side"):
                if view=="side":
                    camera.location = center+Vector((h*3,0,0))
                    camera.rotation_euler = (center-camera.location).to_track_quat("-Z","Y").to_euler()
                else: camera.location,camera.rotation_euler = front_pos,front_rot
                scene.render.filepath = str(target/(label+"_"+view+".png"))
                bpy.ops.render.render(write_still=True)
    scene.frame_end = 330; scene.frame_set(1)
    camera.location,camera.rotation_euler = front_pos,front_rot
    bpy.ops.wm.save_as_mainfile(filepath=str(target/"thigh_test.blend"))
    if sha256(source)!=digest: raise RuntimeError("Arquivo anterior alterado.")
    report = {"source":str(source),"source_sha256":digest,"status":"DIAGNOSTIC_NOT_GAME_READY","cases":records,
              "sampled_faces":{"lower_legs":len(leg_faces),"skirt_candidates":len(cloth_faces)},
              "limitations":["Nenhum peso ou geometria foi corrigido nesta etapa; somente poses foram acrescentadas.",
                              "Interseções são pares de triângulos nas superfícies amostradas, não volume penetrado nem teste completo de colisão.",
                              "A amostra de roupa usa componentes e altura; não é segmentação semântica e não cobre toda a coxa.",
                              "Não é uma caminhada: sem IK, contato dos pés, deslocamento do corpo ou simulação de tecido."]}
    (target/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    print("THIGH_TEST "+json.dumps(report))


if __name__=="__main__": main()
