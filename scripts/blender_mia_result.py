"""Validate MIA's GLB and save an openable project without touching the source."""
import json
from pathlib import Path
import sys
import bpy
from mathutils import Vector


def main(folder):
    folder = Path(folder)
    report = json.loads((folder/"report.json").read_text(encoding="utf-8"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(folder/"model.glb"))
    rigs = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    if len(rigs) != 1: raise ValueError("MIA não entregou um esqueleto único.")
    rig = rigs[0]
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH" and any(m.type == "ARMATURE" and m.object == rig for m in o.modifiers)]
    if not meshes: raise ValueError("Nenhuma malha vinculada ao esqueleto.")
    bone_names = {b.name for b in rig.data.bones}
    unweighted = 0; max_error = 0
    for obj in meshes:
        groups = {g.index for g in obj.vertex_groups if g.name in bone_names}
        for vertex in obj.data.vertices:
            total = sum(g.weight for g in vertex.groups if g.group in groups)
            unweighted += total < 1e-6
            max_error = max(max_error, abs(total-1))
    if unweighted or max_error > .001: raise ValueError("Há vértices sem pesos válidos no resultado MIA.")
    scene = bpy.context.scene
    action = rig.animation_data.action if rig.animation_data else None
    movement = 0
    if report["animation"] != "none":
        if action is None: raise ValueError("A animação solicitada não foi exportada.")
        start, end = map(int, action.frame_range)
        if end <= start: raise ValueError("A animação não contém movimento.")
        scene.frame_start, scene.frame_end = start, end
        scene.frame_set(start)
        def vertices():
            graph = bpy.context.evaluated_depsgraph_get()
            return [(o.matrix_world @ v.co).copy() for o in meshes for v in o.evaluated_get(graph).data.vertices]
        initial = vertices(); scene.frame_set(start+max(1,(end-start)//3))
        movement = max((a-b).length for a,b in zip(initial, vertices()))
        if movement < 1e-6: raise ValueError("A animação não deforma a personagem.")
    scene.frame_set(scene.frame_start)
    scene.render.fps = 30
    points = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    low = Vector([min(p[i] for p in points) for i in range(3)])
    high = Vector([max(p[i] for p in points) for i in range(3)])
    center = (low+high)/2; span = max(high-low)
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes: o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    rig.show_in_front = False
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.region_3d.view_location = center
                area.spaces.active.region_3d.view_distance = span*1.8
                area.spaces.active.shading.type = "MATERIAL"
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/"review.blend"))
    report.update(status="READY_FOR_VISUAL_REVIEW", bones=len(rig.data.bones),
        vertices=sum(len(o.data.vertices) for o in meshes), unweighted_vertices=unweighted,
        weight_sum_max_error=max_error, animated_vertex_max_displacement=movement,
        frame_start=scene.frame_start, frame_end=scene.frame_end,
        blend=str(folder/"review.blend"), glb=str(folder/"model.glb"), fbx=str(folder/"model.fbx"),
        limitations="Rig automático para revisão. Roupas, cabelo, fragmentos, pés e colisões ainda podem exigir ajustes. Não é aprovação para uso final no jogo.")
    (folder/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")


if __name__ == "__main__": main(sys.argv[sys.argv.index("--")+1])
