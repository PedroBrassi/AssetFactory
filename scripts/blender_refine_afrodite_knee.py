"""Experimental knee/foot isolation from the Afrodite skirt, in a new copy."""
import json
from pathlib import Path
import sys
import bpy
import bmesh
from mathutils import Vector
from mathutils.kdtree import KDTree

sys.path.insert(0,str(Path(__file__).resolve().parent))
from blender_animation_audit import sha256
from blender_refine_afrodite_elbow import smooth


def main():
    args = sys.argv[sys.argv.index("--")+1:]
    if len(args)!=2:
        raise ValueError("Informe o blend com ombros corrigidos e uma pasta nova.")
    source,target = (Path(value).resolve() for value in args)
    digest = sha256(source)
    target.mkdir(parents=True,exist_ok=False)
    bpy.ops.wm.open_mainfile(filepath=str(source))
    scene = bpy.context.scene
    scene.frame_set(1)
    obj = next(o for o in scene.objects if o.type=="MESH")
    points = [obj.matrix_world @ v.co for v in obj.data.vertices]
    low = min(p.z for p in points)
    height = max(p.z for p in points)-low
    cx = (min(p.x for p in points)+max(p.x for p in points))/2
    names = {g.index:g.name for g in obj.vertex_groups}
    groups = {g.name:g for g in obj.vertex_groups}
    old_weights = [{names[g.group]:g.weight for g in v.groups} for v in obj.data.vertices]
    fixed = {part+"."+side for part in ("upper_arm","forearm","hand") for side in ("L","R")}
    lower = {part+"."+side for part in ("shin","foot") for side in ("L","R")}
    # Join UV seam positions only in a temporary diagnostic graph, never in obj.data.
    bm = bmesh.new()
    labels = [None]*len(points)
    component_sizes = {}
    try:
        bm.from_mesh(obj.data)
        bm.transform(obj.matrix_world)
        bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=1e-6)
        bm.verts.ensure_lookup_table()
        bm.verts.index_update()
        allowed = {v for v in bm.verts if v.co.z<low+height*.31}
        seen,parts = set(),[]
        for start in allowed:
            if start in seen:
                continue
            seen.add(start)
            stack,part = [start],[]
            while stack:
                v = stack.pop()
                part.append(v)
                for edge in v.link_edges:
                    other = edge.other_vert(v)
                    if other in allowed and other not in seen:
                        seen.add(other)
                        stack.append(other)
            parts.append(part)
        vertex_sides = {}
        for side,sign in (("L",1),("R",-1)):
            candidates = [part for part in parts if len(part)>200
                          and min(v.co.z for v in part)<low+height*.01
                          and max(v.co.z for v in part)>low+height*.28
                          and min(sign*(v.co.x-cx) for v in part)>0]
            if len(candidates)!=1:
                raise RuntimeError(f"Perna {side} ambígua na análise de conectividade; revisão manual necessária.")
            component_sizes[side] = len(candidates[0])
            vertex_sides.update({v.index:side for v in candidates[0]})
        tree = KDTree(len(bm.verts))
        for v in bm.verts:
            tree.insert(v.co,v.index)
        tree.balance()
        for index,p in enumerate(points):
            _,nearest,distance = tree.find(p)
            if distance>2e-6:
                raise RuntimeError("Não foi possível mapear a cópia de diagnóstico à malha original.")
            labels[index] = vertex_sides.get(nearest)
    finally:
        bm.free()
    protected = [i for i,label in enumerate(labels) if label is None]
    def measure(frame):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        try:
            moved = [evaluated.matrix_world @ v.co for v in mesh.vertices]
            ratios = [(moved[e.vertices[0]]-moved[e.vertices[1]]).length/(points[e.vertices[0]]-points[e.vertices[1]]).length for e in obj.data.edges if (points[e.vertices[0]]-points[e.vertices[1]]).length>1e-8]
            return {"edges_over_3x":sum(r>3 for r in ratios),"max_edge_ratio":max(ratios),
                    "protected_max_displacement":max((moved[i]-points[i]).length for i in protected)}
        finally:
            evaluated.to_mesh_clear()
    before = measure(30)
    arms_before = {str(frame):measure(frame) for frame in (60,90)}
    scene.frame_set(1)
    changed = 0
    for index,p in enumerate(points):
        old = old_weights[index]
        x,y,z = (p.x-cx)/height,p.y/height,(p.z-low)/height
        side = labels[index] or ("L" if x>=0 else "R")
        knee = 1-smooth((z-.21)/.08)
        ankle = 1-smooth((z-.04)/.04)
        leg_mask = 1 if labels[index] else 0
        arm_weights = {name:w for name,w in old.items() if name in fixed}
        available = max(0,1-sum(arm_weights.values()))
        knee_mass = available*knee*leg_mask
        new = dict(arm_weights)
        new["shin."+side] = knee_mass*(1-ankle)
        new["foot."+side] = knee_mass*ankle
        body = {name:w for name,w in old.items() if name not in fixed|lower}
        total = sum(body.values())
        remaining = max(0,available-knee_mass)
        if total>1e-8:
            for name,w in body.items():
                new[name] = remaining*w/total
        else:
            new["thigh."+side if leg_mask>.5 else "pelvis"] = remaining
        if any(abs(old.get(name,0)-new.get(name,0))>1e-7 for name in set(old)|set(new)):
            changed += 1
            for name in old:
                groups[name].remove([index])
            for name,w in new.items():
                if w>1e-8:
                    groups[name].add([index],w,"REPLACE")
    obj.data.update()
    after = measure(30)
    arms_after = {str(frame):measure(frame) for frame in (60,90)}
    if after["edges_over_3x"]>=before["edges_over_3x"] or after["max_edge_ratio"]>=before["max_edge_ratio"]:
        raise RuntimeError("O teste do joelho não melhorou; revisar pesos antes de salvar.")
    if after["protected_max_displacement"]>height*1e-5:
        raise RuntimeError("A saia protegida ou o tronco ainda acompanha o joelho.")
    for frame in ("60","90"):
        if abs(arms_before[frame]["max_edge_ratio"]-arms_after[frame]["max_edge_ratio"])>1e-4:
            raise RuntimeError("A correção alterou o teste do braço.")
    camera = scene.camera
    front_pos,front_rot = camera.location.copy(),camera.rotation_euler.copy()
    center = Vector((cx,(min(p.y for p in points)+max(p.y for p in points))/2,low+height/2))
    for frame,label,lateral in ((1,"rest",False),(30,"knee_60_side",True),(30,"knee_60_front",False),(60,"elbow_75",False),(90,"shoulder_45",False)):
        scene.frame_set(frame)
        if lateral:
            camera.location = center+Vector((height*3,0,0))
            camera.rotation_euler = (center-camera.location).to_track_quat("-Z","Y").to_euler()
        else:
            camera.location,camera.rotation_euler = front_pos,front_rot
        scene.render.filepath = str(target/(label+".png"))
        bpy.ops.render.render(write_still=True)
    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(target/"pose_test.blend"))
    if sha256(source)!=digest:
        raise RuntimeError("O blend anterior mudou.")
    report = {"source":str(source),"source_sha256":digest,"status":"EXPERIMENTAL_KNEE_REFINEMENT",
              "changed_vertices":changed,"protected_vertices":len(protected),"leg_component_sizes":component_sizes,
              "leg_vertices":{side:labels.count(side) for side in ("L","R")},"knee_before":before,
              "knee_after":after,"arms_before":arms_before,"arms_after":arms_after,
              "limitations":["Componentes identificados abaixo de 31% da altura por conectividade e presença do pé; procedimento específico desta Afrodite.",
                              "A saia é protegida da flexão isolada do joelho; não há simulação de tecido ou colisão com a perna.",
                              "Movimento da coxa, caminhada e uso no jogo ainda não foram validados."]}
    (target/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    print("KNEE_REFINEMENT "+json.dumps(report))


if __name__=="__main__":
    main()
