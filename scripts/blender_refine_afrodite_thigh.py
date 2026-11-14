"""Experimental connectivity-smoothed thigh weights; no cloth collision solver."""
import json
from pathlib import Path
import sys
import bpy
import bmesh
import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree
from mathutils.bvhtree import BVHTree

sys.path.insert(0,str(Path(__file__).resolve().parent))
from blender_animation_audit import sha256
from blender_afrodite_thigh_test import lower_leg_labels


def main():
    args = sys.argv[sys.argv.index("--")+1:]
    if len(args)!=2: raise ValueError("Informe o diagnóstico de coxa e uma pasta nova.")
    source,target = (Path(value).resolve() for value in args)
    digest = sha256(source)
    baseline = json.loads((source.parent/"report.json").read_text(encoding="utf-8"))
    target.mkdir(parents=True,exist_ok=False)
    bpy.ops.wm.open_mainfile(filepath=str(source))
    scene = bpy.context.scene; scene.frame_set(1)
    obj = next(o for o in scene.objects if o.type=="MESH")
    points = [obj.matrix_world @ v.co for v in obj.data.vertices]
    low = min(p.z for p in points); h = max(p.z for p in points)-low
    cx = (min(p.x for p in points)+max(p.x for p in points))/2
    labels = lower_leg_labels(obj,points)
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data); bm.transform(obj.matrix_world)
        bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=1e-6)
        bm.verts.ensure_lookup_table(); bm.verts.index_update()
        coordinates = np.array([tuple(v.co) for v in bm.verts])
        edges = np.array([(e.verts[0].index,e.verts[1].index) for e in bm.edges],dtype=int)
        tree = KDTree(len(bm.verts))
        for v in bm.verts: tree.insert(v.co,v.index)
        tree.balance()
        mapping = np.array([tree.find(p)[1] for p in points],dtype=int)
    finally: bm.free()
    z = (coordinates[:,2]-low)/h
    values = np.zeros((len(coordinates),2))
    for i,side in enumerate(labels):
        if side: values[mapping[i],0 if side=="L" else 1] = 1
    unknown = (z>=.31)&(z<.48)&(np.abs(coordinates[:,0]-cx)<h*.22)
    a,b = edges[:,0],edges[:,1]
    lengths = np.linalg.norm(coordinates[a]-coordinates[b],axis=1)
    conductance = 1/np.maximum(lengths,h*1e-4)
    degree = np.bincount(a,weights=conductance,minlength=len(values))+np.bincount(b,weights=conductance,minlength=len(values))
    if np.any(degree[unknown]<=0): raise RuntimeError("Vértice isolado na região de transição.")
    delta = 1
    for iteration in range(4000):
        updated = np.zeros_like(values)
        for column in range(2):
            total = np.bincount(a,weights=conductance*values[b,column],minlength=len(values))+np.bincount(b,weights=conductance*values[a,column],minlength=len(values))
            updated[unknown,column] = total[unknown]/degree[unknown]
        delta = float(np.max(np.abs(updated[unknown]-values[unknown])))
        values[unknown] = updated[unknown]
        if delta<1e-6: break
    if delta>=1e-5: raise RuntimeError("A suavização não convergiu; não salvar pesos instáveis.")
    groups = {g.name:g for g in obj.vertex_groups}; names = {g.index:g.name for g in obj.vertex_groups}
    fixed = {part+"."+side for part in ("upper_arm","forearm","hand","shin","foot") for side in ("L","R")}
    thighs = {"thigh.L","thigh.R"}
    changed = 0
    for v in obj.data.vertices:
        old = {names[g.group]:g.weight for g in v.groups}
        new = {name:w for name,w in old.items() if name in fixed}
        available = max(0,1-sum(new.values()))
        left,right = values[mapping[v.index]]
        new["thigh.L"],new["thigh.R"] = available*left,available*right
        remaining = available*max(0,1-left-right)
        body = {name:w for name,w in old.items() if name not in fixed|thighs}
        total = sum(body.values())
        if total>1e-8:
            for name,w in body.items(): new[name] = remaining*w/total
        else: new["pelvis"] = remaining
        if any(abs(old.get(name,0)-new.get(name,0))>1e-7 for name in set(old)|set(new)):
            changed += 1
            for name in old: groups[name].remove([v.index])
            for name,w in new.items():
                if w>1e-8: groups[name].add([v.index],float(w),"REPLACE")
    obj.data.update()
    leg_faces = [tuple(p.vertices) for p in obj.data.polygons if all(labels[i] for i in p.vertices)]
    cloth_faces = [tuple(p.vertices) for p in obj.data.polygons if all(labels[i] is None for i in p.vertices)
                   and max(points[i].z for i in p.vertices)<low+h*.45 and min(points[i].z for i in p.vertices)>low+h*.02]
    rest_edges = [(points[e.vertices[0]]-points[e.vertices[1]]).length for e in obj.data.edges]
    protected = [i for i,p in enumerate(points) if (p.z-low)/h>.60]
    camera = scene.camera; front_pos,front_rot = camera.location.copy(),camera.rotation_euler.copy()
    center = Vector((cx,(min(p.y for p in points)+max(p.y for p in points))/2,low+h/2))
    records = []
    for case in baseline["cases"]:
        scene.frame_set(case["frame"]); bpy.context.view_layer.update()
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()); mesh = evaluated.to_mesh()
        try:
            moved = [evaluated.matrix_world @ v.co for v in mesh.vertices]
            ratios = [(moved[e.vertices[0]]-moved[e.vertices[1]]).length/rest_edges[i] for i,e in enumerate(obj.data.edges) if rest_edges[i]>1e-8]
            overlap = BVHTree.FromPolygons(moved,leg_faces,all_triangles=True).overlap(BVHTree.FromPolygons(moved,cloth_faces,all_triangles=True))
            result = {key:case[key] for key in ("frame","name","side","thigh_degrees","knee_degrees")}
            result.update(max_edge_ratio=max(ratios),edges_over_3x=sum(r>3 for r in ratios),lower_leg_skirt_intersection_pairs=len(overlap),
                          upper_body_max_displacement=max((moved[i]-points[i]).length for i in protected))
            records.append(result)
        finally: evaluated.to_mesh_clear()
        if case["frame"]!=330:
            for view in ("front","side"):
                if view=="side":
                    camera.location = center+Vector((h*3,0,0)); camera.rotation_euler = (center-camera.location).to_track_quat("-Z","Y").to_euler()
                else: camera.location,camera.rotation_euler = front_pos,front_rot
                scene.render.filepath = str(target/(case["name"]+"_"+view+".png")); bpy.ops.render.render(write_still=True)
    if max(c["max_edge_ratio"] for c in records)>=max(c["max_edge_ratio"] for c in baseline["cases"]):
        raise RuntimeError("O balanço da coxa não melhorou.")
    if max(c["upper_body_max_displacement"] for c in records)>h*1e-5:
        raise RuntimeError("A coxa ainda influencia a região superior do corpo.")
    scene.frame_set(1); camera.location,camera.rotation_euler = front_pos,front_rot
    bpy.ops.wm.save_as_mainfile(filepath=str(target/"thigh_test.blend"))
    if sha256(source)!=digest: raise RuntimeError("O arquivo anterior mudou.")
    report = {"source":str(source),"source_sha256":digest,"status":"EXPERIMENTAL_THIGH_REFINEMENT","cases":records,
              "changed_vertices":changed,"solver_iterations":iteration+1,"solver_delta":delta,
              "before_cases":baseline["cases"],"limitations":["Suavização harmônica específica para esta malha, não autorig geral.",
              "As interseções são amostradas como no diagnóstico anterior; não há solução de colisão de tecido.",
              "Não é uma caminhada aprovada para o jogo."]}
    (target/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    print("THIGH_REFINEMENT "+json.dumps(report))


if __name__=="__main__": main()
