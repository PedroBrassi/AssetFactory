"""Preliminary animation audit. Does not rig, deform or overwrite the source GLB."""
import hashlib
import json
from pathlib import Path
import sys

import bpy
import bmesh
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_validate_asset import inspect_mesh, connected_components


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    if len(args) != 2:
        raise ValueError("Informe modelo.glb e uma pasta nova para a auditoria.")
    source, target = (Path(value).resolve() for value in args)
    if not source.is_file() or source.suffix.lower() != ".glb":
        raise ValueError("É necessário um GLB existente.")
    digest = sha256(source)
    target.mkdir(parents=True, exist_ok=False)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(source))
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if not meshes:
        raise ValueError("Nenhuma malha encontrada.")
    records = []
    for obj in meshes:
        record = inspect_mesh(obj)
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=1e-6)
            parts = connected_components(bm)
            record["positional_weld_diagnostic"] = {
                "local_tolerance": 1e-6, "vertices": len(bm.verts),
                "components": len(parts), "largest_components": parts[:10],
                "boundary_edges": sum(edge.is_boundary for edge in bm.edges),
                "nonmanifold_edges": sum(not edge.is_manifold for edge in bm.edges),
            }
        finally:
            bm.free()
        record["face_types"] = {"triangles": sum(len(p.vertices) == 3 for p in obj.data.polygons),
                                "quads": sum(len(p.vertices) == 4 for p in obj.data.polygons)}
        records.append(record)
    report = {"source": str(source), "source_sha256": digest,
              "status": "PRELIMINARY_ONLY", "meshes": records,
              "armatures": sum(o.type == "ARMATURE" for o in bpy.context.scene.objects),
              "actions": len(bpy.data.actions),
              "limitations": ["Não é um teste de deformação: esqueleto e pesos ainda precisam ser preparados.",
                               "Costuras UV podem separar vértices no GLB. A união posicional foi feita somente numa cópia de diagnóstico.",
                               "Proximidade de vértices não prova continuidade anatômica nem topologia adequada nas articulações."]}
    scene = bpy.context.scene
    points = [obj.matrix_world @ Vector(corner) for obj in meshes for corner in obj.bound_box]
    low = Vector(tuple(min(p[i] for p in points) for i in range(3)))
    high = Vector(tuple(max(p[i] for p in points) for i in range(3)))
    center, span = (low + high) / 2, max(high - low)
    camera_data = bpy.data.cameras.new("AuditCamera")
    camera = bpy.data.objects.new("AuditCamera", camera_data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = span * 1.25
    camera_data.clip_start = max(span / 10000, .0001)
    camera_data.clip_end = max(span * 20, 100)
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.display.shading.show_cavity = True
    scene.display.shading.background_type = "WORLD"
    scene.world = bpy.data.worlds.new("AuditWorld")
    scene.world.color = (.06, .06, .06)
    scene.render.resolution_x = scene.render.resolution_y = 640
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    for label, direction in (("front", (0, -1, 0)), ("side", (1, 0, 0)), ("back", (0, 1, 0))):
        camera.location = center + Vector(direction) * span * 3
        camera.rotation_euler = (center - camera.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(target / f"{label}.png")
        bpy.ops.render.render(write_still=True)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(target / "review.blend"))
    if sha256(source) != digest:
        raise RuntimeError("O hash do arquivo de origem mudou durante a auditoria.")
    (target / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print("ANIMATION_AUDIT " + json.dumps({"output": str(target), "armatures": report["armatures"], "actions": report["actions"]}))


if __name__ == "__main__":
    main()
