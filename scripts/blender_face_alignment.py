
import bpy
import json
import sys
from pathlib import Path
from mathutils import Vector


def main():
    if "--" not in sys.argv:
        raise ValueError("Informe GLB e pasta de saída após --")

    args = sys.argv[sys.argv.index("--") + 1:]

    if len(args) != 2:
        raise ValueError("Uso: entrada.glb pasta_saida")

    source = Path(args[0]).resolve()
    output = Path(args[1]).resolve()

    if not source.is_file():
        raise FileNotFoundError(source)

    if output.exists() and any(output.iterdir()):
        raise FileExistsError(
            f"A pasta de saída não está vazia: {output}"
        )

    output.mkdir(parents=True, exist_ok=True)

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    bpy.ops.import_scene.gltf(filepath=str(source))
    bpy.context.view_layer.update()

    meshes = [
        obj for obj in bpy.data.objects
        if obj.type == "MESH"
    ]

    if not meshes:
        raise RuntimeError("Nenhuma malha encontrada")

    points = [
        obj.matrix_world @ vertex.co
        for obj in meshes
        for vertex in obj.data.vertices
    ]

    x_min = min(p.x for p in points)
    x_max = max(p.x for p in points)
    y_min = min(p.y for p in points)
    y_max = max(p.y for p in points)
    z_min = min(p.z for p in points)
    z_max = max(p.z for p in points)

    height = z_max - z_min

    if height <= 0:
        raise ValueError("Altura inválida")

    # Enquadramento inicial da cabeça, pescoço
    # e parte dos ombros.
    center = Vector((
        (x_min + x_max) / 2,
        (y_min + y_max) / 2,
        z_max - height * 0.185,
    ))

    camera_data = bpy.data.cameras.new(
        "AF_FaceAlignmentCamera"
    )

    camera = bpy.data.objects.new(
        "AF_FaceAlignmentCamera",
        camera_data,
    )

    bpy.context.collection.objects.link(camera)

    # Frente confirmada no teste anterior: -Y.
    distance = max(height * 2, 2.0)

    camera.location = center + Vector(
        (0, -distance, 0)
    )

    camera.rotation_euler = (
        center - camera.location
    ).to_track_quat("-Z", "Y").to_euler()

    camera_data.type = "ORTHO"
    camera_data.ortho_scale = height * 0.39
    camera_data.clip_end = distance * 5

    scene = bpy.context.scene
    scene.camera = camera

    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.film_transparent = True

    shading = scene.display.shading
    shading.light = "STUDIO"
    shading.color_type = "SINGLE"
    shading.single_color = (0.72, 0.75, 0.79)
    shading.show_cavity = True
    shading.show_shadows = False

    scene.render.resolution_x = 1024
    scene.render.resolution_y = 1024
    scene.render.resolution_percentage = 100

    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"

    render_path = output / "mesh_face_front.png"
    scene.render.filepath = str(render_path)

    print("[1/2] Renderizando rosto em vista ortográfica")
    bpy.ops.render.render(write_still=True)

    report = {
        "source": str(source),
        "render": str(render_path),
        "front_direction": "-Y",
        "camera_type": "ORTHO",
        "camera_ortho_scale": camera_data.ortho_scale,
        "character_height": height,
        "camera_target": list(center),
        "render_resolution": [1024, 1024],
        "status": "PENDING_ALIGNMENT_REVIEW",
        "mesh_modified": False,
    }

    report_path = output / "alignment_camera.json"

    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print("[2/2] Metadados salvos")
    print("[OK] Render:", render_path)
    print("[OK] Relatório:", report_path)


if __name__ == "__main__":
    main()
