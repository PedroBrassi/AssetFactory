
import bpy
import json
import sys

from datetime import datetime
from pathlib import Path
from mathutils import Vector


def get_arguments():
    if "--" not in sys.argv:
        raise ValueError(
            "Informe o GLB e a pasta de saída após --."
        )

    args = sys.argv[sys.argv.index("--") + 1:]

    if len(args) != 2:
        raise ValueError(
            "Uso: entrada.glb pasta_saida"
        )

    source = Path(args[0]).resolve()
    output = Path(args[1]).resolve()

    if not source.is_file():
        raise FileNotFoundError(source)

    if source.suffix.lower() != ".glb":
        raise ValueError("A entrada deve ser GLB.")

    if output.exists() and any(output.iterdir()):
        raise FileExistsError(
            "A pasta de saída já contém arquivos: "
            f"{output}"
        )

    return source, output


def load_model(source):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    bpy.ops.import_scene.gltf(
        filepath=str(source)
    )

    meshes = [
        obj for obj in bpy.data.objects
        if obj.type == "MESH"
    ]

    if not meshes:
        raise RuntimeError(
            "Nenhuma malha encontrada no GLB."
        )

    bpy.context.view_layer.update()

    return meshes


def world_vertices(meshes):
    return [
        obj.matrix_world @ vertex.co
        for obj in meshes
        for vertex in obj.data.vertices
    ]


def get_geometry_bounds(meshes):
    points = world_vertices(meshes)

    minimum = Vector((
        min(v.x for v in points),
        min(v.y for v in points),
        min(v.z for v in points),
    ))

    maximum = Vector((
        max(v.x for v in points),
        max(v.y for v in points),
        max(v.z for v in points),
    ))

    return minimum, maximum


def compute_face_region(meshes, bounds):
    minimum, maximum = bounds

    height = maximum.z - minimum.z

    if height <= 0:
        raise ValueError(
            "Altura inválida para o personagem."
        )

    # Região superior usada para estimar
    # a largura da cabeça.
    head_points = [
        p for p in world_vertices(meshes)
        if p.z >= maximum.z - height * 0.22
    ]

    if not head_points:
        raise RuntimeError(
            "Não foi possível localizar a cabeça."
        )

    head_left = min(p.x for p in head_points)
    head_right = max(p.x for p in head_points)

    head_width = head_right - head_left

    center_x = (head_left + head_right) / 2

    # Região facial estimada geometricamente.
    # São parâmetros iniciais, não uma
    # detecção semântica do rosto.
    half_face_width = head_width * 0.15

    return {
        "x_min": center_x - half_face_width,
        "x_max": center_x + half_face_width,
        "z_min": maximum.z - height * 0.205,
        "z_max": maximum.z - height * 0.115,
        "head_width": head_width,
        "character_height": height,
        "center_x": center_x,
    }


def select_visible_faces(
    meshes,
    bounds,
    region,
    side,
    samples_x=80,
    samples_z=100,
):
    """
    Lança raios ortográficos sobre a região
    estimada do rosto.

    Seleciona polígonos visíveis a partir
    da direção avaliada.

    Isso não identifica semanticamente olhos,
    nariz ou boca.
    """
    minimum, maximum = bounds

    depth = max(
        maximum.y - minimum.y,
        region["character_height"] * 0.2,
    )

    margin = depth * 2 + 1.0

    if side == "minus_y":
        origin_y = minimum.y - margin
        direction = Vector((0, 1, 0))
    else:
        origin_y = maximum.y + margin
        direction = Vector((0, -1, 0))

    selections = {
        obj.name: set()
        for obj in meshes
    }

    for iz in range(samples_z):
        z = (
            region["z_min"]
            + (
                (iz + 0.5) / samples_z
            ) * (
                region["z_max"]
                - region["z_min"]
            )
        )

        for ix in range(samples_x):
            x = (
                region["x_min"]
                + (
                    (ix + 0.5) / samples_x
                ) * (
                    region["x_max"]
                    - region["x_min"]
                )
            )

            origin = Vector((x, origin_y, z))

            closest = None

            for obj in meshes:
                inverse = obj.matrix_world.inverted()

                local_origin = inverse @ origin

                local_direction = (
                    inverse.to_3x3() @ direction
                ).normalized()

                hit, location, normal, face_index = (
                    obj.ray_cast(
                        local_origin,
                        local_direction,
                    )
                )

                if not hit or face_index < 0:
                    continue

                world_hit = (
                    obj.matrix_world @ location
                )

                distance = (
                    world_hit - origin
                ).length

                if (
                    closest is None
                    or distance < closest[0]
                ):
                    closest = (
                        distance,
                        obj.name,
                        face_index,
                    )

            if closest is not None:
                selections[
                    closest[1]
                ].add(closest[2])

    return selections


def create_material(name, color):
    material = bpy.data.materials.new(name)
    material.diffuse_color = (*color, 1.0)
    return material


def apply_visual_highlight(
    meshes,
    selections,
    base_material,
    highlight_material,
):
    for obj in meshes:
        mesh = obj.data

        mesh.materials.clear()
        mesh.materials.append(base_material)
        mesh.materials.append(highlight_material)

        selected_faces = selections.get(
            obj.name, set()
        )

        for polygon in mesh.polygons:
            polygon.material_index = (
                1 if polygon.index in selected_faces
                else 0
            )


def render_selection(
    meshes,
    bounds,
    region,
    side,
    output_path,
):
    minimum, maximum = bounds
    height = region["character_height"]

    # Cena temporária apenas para o diagnóstico.
    camera_data = bpy.data.cameras.new(
        "FaceDiagnosticCamera"
    )

    camera = bpy.data.objects.new(
        "FaceDiagnosticCamera",
        camera_data,
    )

    bpy.context.collection.objects.link(
        camera
    )

    target = Vector((
        region["center_x"],
        (minimum.y + maximum.y) / 2,
        maximum.z - height * 0.17,
    ))

    distance = max(height * 2, 2.0)

    if side == "minus_y":
        camera.location = target + Vector(
            (0, -distance, 0)
        )
    else:
        camera.location = target + Vector(
            (0, distance, 0)
        )

    camera.rotation_euler = (
        target - camera.location
    ).to_track_quat(
        "-Z", "Y"
    ).to_euler()

    camera_data.type = "ORTHO"
    camera_data.ortho_scale = height * 0.42
    camera_data.clip_end = distance * 5

    scene = bpy.context.scene
    scene.camera = camera

    scene.render.engine = "BLENDER_WORKBENCH"

    shading = scene.display.shading
    shading.light = "STUDIO"
    shading.color_type = "MATERIAL"
    shading.show_shadows = False
    shading.show_cavity = True

    scene.render.resolution_x = 1000
    scene.render.resolution_y = 1000
    scene.render.resolution_percentage = 100

    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(output_path)

    bpy.ops.render.render(write_still=True)

    bpy.data.objects.remove(
        camera,
        do_unlink=True,
    )


def main():
    source, output = get_arguments()

    print("=== ASSETFACTORY FACE SELECTION ===")

    print("[1/4] Importando GLB")
    meshes = load_model(source)

    bounds = get_geometry_bounds(meshes)

    print("[2/4] Estimando região facial")
    region = compute_face_region(
        meshes, bounds
    )

    output.mkdir(
        parents=True,
        exist_ok=True,
    )

    base_material = create_material(
        "AF_Diagnostic_Base",
        (0.55, 0.57, 0.60),
    )

    highlight_material = create_material(
        "AF_Diagnostic_FaceCandidate",
        (1.0, 0.12, 0.08),
    )

    results = {}

    print("[3/4] Testando direções de observação")

    for side in ("minus_y", "plus_y"):
        selections = select_visible_faces(
            meshes,
            bounds,
            region,
            side,
        )

        apply_visual_highlight(
            meshes,
            selections,
            base_material,
            highlight_material,
        )

        image_path = (
            output / f"face_selection_{side}.png"
        )

        render_selection(
            meshes,
            bounds,
            region,
            side,
            image_path,
        )

        counts = {
            name: len(indices)
            for name, indices in selections.items()
        }

        results[side] = {
            "selected_polygons": counts,
            "total_selected": sum(counts.values()),
            "preview": str(image_path),
        }

        print(
            f"[OK] {side}: "
            f"{results[side]['total_selected']} "
            "polígonos selecionados"
        )

    print("[4/4] Gerando relatório")

    report = {
        "source": str(source),
        "created_at": datetime.now().isoformat(),
        "method": "orthographic_raycast_roi",
        "region": region,
        "directions": results,
        "status": "PENDING_VISUAL_APPROVAL",
        "note": (
            "Seleção preliminar geométrica. "
            "Pode incluir cabelo ou excluir "
            "partes do rosto. "
            "Nenhuma alteração foi salva no GLB."
        ),
    }

    report_path = output / "report.json"

    report_path.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n=== RESULTADO ===")
    print("Pasta:", output)
    print("Relatório:", report_path)


if __name__ == "__main__":
    main()
