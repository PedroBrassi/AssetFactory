"""Refine experimental Afrodite elbow weights in a new Blender copy."""
import json
from pathlib import Path
import sys
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_animation_audit import sha256


def smooth(value):
    value = max(0.0, min(1.0, value))
    return value * value * (3 - 2 * value)


def closest(point, head, tail):
    axis = tail - head
    t = max(0.0, min(1.0, (point-head).dot(axis)/axis.length_squared))
    return (point-head-t*axis).length, t


def main():
    args = sys.argv[sys.argv.index("--")+1:]
    if len(args) != 2:
        raise ValueError("Informe pose_test.blend e uma pasta nova.")
    source, target = (Path(value).resolve() for value in args)
    digest = sha256(source)
    target.mkdir(parents=True, exist_ok=False)
    bpy.ops.wm.open_mainfile(filepath=str(source))
    rig = bpy.data.objects["Afrodite_TestRig"]
    obj = next(o for o in bpy.context.scene.objects if o.type == "MESH")
    scene = bpy.context.scene
    scene.frame_set(1)
    points = [obj.matrix_world @ v.co for v in obj.data.vertices]
    zmin, zmax = min(p.z for p in points), max(p.z for p in points)
    height = zmax-zmin
    center_x = (min(p.x for p in points)+max(p.x for p in points))/2
    names = {g.index:g.name for g in obj.vertex_groups}
    weights = [{names[g.group]:g.weight for g in v.groups} for v in obj.data.vertices]
    chains = {}
    for side, sign in (("L",1),("R",-1)):
        chain = []
        offset = 0
        for part in ("upper_arm", "forearm", "hand"):
            bone = rig.data.bones[part+"."+side]
            head, tail = rig.matrix_world @ bone.head_local, rig.matrix_world @ bone.tail_local
            chain.append((head,tail,offset))
            offset += (tail-head).length
        chains[side] = (sign, chain)
    protected = []
    selected = {"L":[],"R":[]}
    groups = {g.name:g for g in obj.vertex_groups}
    def measure():
        scene.frame_set(60)
        bpy.context.view_layer.update()
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        try:
            moved = [evaluated.matrix_world @ v.co for v in mesh.vertices]
            ratios = [(moved[e.vertices[0]]-moved[e.vertices[1]]).length/(points[e.vertices[0]]-points[e.vertices[1]]).length
                      for e in obj.data.edges if (points[e.vertices[0]]-points[e.vertices[1]]).length>1e-8]
            return {"edges_over_3x":sum(r>3 for r in ratios), "max_edge_ratio":max(ratios),
                    "protected_max_displacement": max(((moved[i]-points[i]).length for i in protected),default=0)}
        finally:
            evaluated.to_mesh_clear()
    # Geometry gates are specific to this A-pose, not semantic body segmentation.
    assignments = []
    for index,point in enumerate(points):
        zr = (point.z-zmin)/height
        choice = None
        for side,(sign,chain) in chains.items():
            candidates = []
            for head,tail,offset in chain:
                # The generated arm is offset in depth from the approximate bones.
                # Use the A-pose outline in XZ plus an explicit depth corridor.
                distance,t = closest(Vector((point.x,0,point.z)), Vector((head.x,0,head.z)), Vector((tail.x,0,tail.z)))
                candidates.append((distance,offset+t*(tail-head).length))
            distance,along = min(candidates)
            min_x = .075 + .60*(.71-zr)
            if .40 < zr < .76 and sign*(point.x-center_x)/height > min_x and -.14 < point.y/height < .06 and distance < height*.055:
                choice = (side,along)
                break
        assignments.append(choice)
        if choice:
            selected[choice[0]].append(index)
        else:
            protected.append(index)
    before = measure()
    scene.frame_set(1)
    forearm_names = {part+"."+side for part in ("forearm","hand") for side in ("L","R")}
    changed = 0
    for index,choice in enumerate(assignments):
        old = weights[index]
        if choice:
            side,along = choice
            chain = chains[side][1]
            elbow, wrist = chain[1][2], chain[2][2]
            fore = smooth((along-elbow+height*.04)/(height*.08))
            hand = smooth((along-wrist+height*.018)/(height*.036))
            arm = smooth(along/(height*.06))
            new = {"upper_arm."+side:arm*(1-fore), "forearm."+side:arm*fore*(1-hand),
                   "hand."+side:arm*fore*hand, "spine":1-arm}
        else:
            new = {name:value for name,value in old.items() if name not in forearm_names}
        total = sum(new.values())
        if total <= 1e-8:
            new, total = {"spine" if (points[index].z-zmin)/height>.52 else "pelvis":1}, 1
        new = {name:value/total for name,value in new.items() if value>1e-8}
        if any(abs(new.get(name,0)-old.get(name,0))>1e-6 for name in set(old)|set(new)):
            changed += 1
        for group in obj.vertex_groups:
            if group.name in old:
                group.remove([index])
        for name,value in new.items():
            groups[name].add([index],value,"REPLACE")
    obj.data.update()
    after = measure()
    if after["protected_max_displacement"] > height*1e-5:
        raise RuntimeError("Região protegida ainda acompanha o cotovelo.")
    if after["edges_over_3x"] >= before["edges_over_3x"]:
        raise RuntimeError("O alongamento extremo não melhorou; revisar os pesos antes de salvar.")
    if after["max_edge_ratio"] > before["max_edge_ratio"]*1.05:
        raise RuntimeError("A pior aresta piorou; revisar a máscara antes de salvar.")
    for frame,label in ((1,"rest"),(60,"elbow_75"),(90,"shoulder_45")):
        scene.frame_set(frame)
        scene.render.filepath = str(target/(label+".png"))
        bpy.ops.render.render(write_still=True)
    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(target/"pose_test.blend"))
    if sha256(source) != digest:
        raise RuntimeError("O arquivo de teste de origem mudou.")
    report = {"source":str(source),"source_sha256":digest,"status":"EXPERIMENTAL_ELBOW_REFINEMENT",
              "changed_vertices":changed,"arm_regions":{k:len(v) for k,v in selected.items()},
              "protected_vertices":len(protected),"elbow_before":before,"elbow_after":after,
              "limitations":["Máscaras geométricas específicas da Afrodite, sem separação semântica de roupa e cabelo.",
                              "A correção mira cotovelo e mão. Joelho e ombro ainda precisam de revisão própria.",
                              "O rig não está aprovado para o jogo."]}
    (target/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    print("ELBOW_REFINEMENT "+json.dumps(report))


if __name__ == "__main__":
    main()
