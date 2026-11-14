"""Experimental shoulder weight correction for the Afrodite A-pose only."""
import json
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_animation_audit import sha256
from blender_refine_afrodite_elbow import smooth


def main():
    args = sys.argv[sys.argv.index("--")+1:]
    if len(args) != 2:
        raise ValueError("Informe o blend com cotovelos corrigidos e uma pasta nova.")
    source,target = (Path(value).resolve() for value in args)
    digest = sha256(source)
    target.mkdir(parents=True,exist_ok=False)
    bpy.ops.wm.open_mainfile(filepath=str(source))
    scene = bpy.context.scene
    scene.frame_set(1)
    obj = next(o for o in scene.objects if o.type == "MESH")
    points = [obj.matrix_world @ v.co for v in obj.data.vertices]
    zmin,zmax = min(p.z for p in points),max(p.z for p in points)
    height = zmax-zmin
    center_x = (max(p.x for p in points)+min(p.x for p in points))/2
    names = {g.index:g.name for g in obj.vertex_groups}
    weights = [{names[g.group]:g.weight for g in v.groups} for v in obj.data.vertices]
    groups = {g.name:g for g in obj.vertex_groups}
    protected = [i for i,p in enumerate(points)
                 if (abs(p.x-center_x)<height*.10 and (p.z-zmin)/height<.70)
                 or (p.y/height>.08 and (p.z-zmin)/height>.55)]
    def measure(frame):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        try:
            moved = [evaluated.matrix_world @ v.co for v in mesh.vertices]
            ratios = [(moved[e.vertices[0]]-moved[e.vertices[1]]).length/(points[e.vertices[0]]-points[e.vertices[1]]).length
                      for e in obj.data.edges if (points[e.vertices[0]]-points[e.vertices[1]]).length>1e-8]
            return {"edges_over_3x":sum(r>3 for r in ratios),"max_edge_ratio":max(ratios),
                    "protected_max_displacement":max((moved[i]-points[i]).length for i in protected)}
        finally:
            evaluated.to_mesh_clear()
    before = measure(90)
    elbow_before = measure(60)
    scene.frame_set(1)
    arms = {part+"."+side for part in ("upper_arm","forearm","hand") for side in ("L","R")}
    changed = 0
    for index,p in enumerate(points):
        old = weights[index]
        new = dict(old)
        z = (p.z-zmin)/height
        removed = 0.0
        for side,sign in (("L",1),("R",-1)):
            name = "upper_arm."+side
            if name not in old:
                continue
            x = sign*(p.x-center_x)/height
            y = p.y/height
            # Smooth geometric gates limit upper-arm influence on chest, skirt and rear hair.
            lateral = smooth((x-(.065+.60*(.71-z)))/.045)*smooth((x-.10)/.025)
            depth = smooth((y+.14)/.04)*smooth((.08-y)/.04)
            vertical = smooth((z-.38)/.06)*smooth((.78-z)/.06)
            influence = lateral*depth*vertical
            new[name] = old[name]*influence
            removed += old[name]-new[name]
        body = {name:w for name,w in old.items() if name not in arms}
        total = sum(body.values())
        if total>1e-8:
            for name,w in body.items():
                new[name] = new.get(name,0)+removed*w/total
        elif removed>0:
            anchor = "head" if z>.70 else "spine" if z>.52 else "pelvis"
            new[anchor] = new.get(anchor,0)+removed
        if removed>1e-7:
            changed += 1
            for name in old:
                groups[name].remove([index])
            for name,w in new.items():
                if w>1e-8:
                    groups[name].add([index],w,"REPLACE")
    obj.data.update()
    after = measure(90)
    elbow_after = measure(60)
    if after["edges_over_3x"]>before["edges_over_3x"] or after["max_edge_ratio"]>=before["max_edge_ratio"]:
        raise RuntimeError("A deformação do ombro não melhorou; revisar os pesos.")
    if after["protected_max_displacement"]>height*1e-5:
        raise RuntimeError("Tronco ou cabelo na região protegida ainda se movem com o ombro.")
    if abs(elbow_before["max_edge_ratio"]-elbow_after["max_edge_ratio"])>1e-4:
        raise RuntimeError("A correção alterou o teste do cotovelo.")
    for frame,label in ((1,"rest"),(60,"elbow_75"),(90,"shoulder_45")):
        scene.frame_set(frame)
        scene.render.filepath = str(target/(label+".png"))
        bpy.ops.render.render(write_still=True)
    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(target/"pose_test.blend"))
    if sha256(source)!=digest:
        raise RuntimeError("O blend anterior foi alterado.")
    report = {"source":str(source),"source_sha256":digest,"status":"EXPERIMENTAL_SHOULDER_REFINEMENT",
              "changed_vertices":changed,"protected_vertices":len(protected),"shoulder_before":before,
              "shoulder_after":after,"elbow_before":elbow_before,"elbow_after":elbow_after,
              "limitations":["Máscaras suaves específicas para a Afrodite em A-pose; não são segmentação semântica.",
                              "O teste não verifica auto-interseções ou aprova a qualidade artística.",
                              "Joelho, saia, controles de cabelo e caminhada continuam pendentes."]}
    (target/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    print("SHOULDER_REFINEMENT "+json.dumps(report))


if __name__ == "__main__":
    main()
