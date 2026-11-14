
import bpy
import bmesh
import json
import math
import sys

from datetime import datetime
from pathlib import Path


def arguments():
    if "--" not in sys.argv:
        raise ValueError(
            "Uso: blender --background --python "
            "blender_validate_asset.py -- modelo.glb relatorio.json"
        )

    args = sys.argv[sys.argv.index("--") + 1:]

    if len(args) != 2:
        raise ValueError(
            "Informe o GLB e o caminho do relatório."
        )

    source = Path(args[0]).resolve()
    report_path = Path(args[1]).resolve()

    if not source.is_file():
        raise FileNotFoundError(source)

    if source.suffix.lower() != ".glb":
        raise ValueError("O modelo deve ser .glb.")

    if source == report_path:
        raise ValueError(
            "O relatório não pode sobrescrever o GLB."
        )

    return source, report_path


def triangle_count(mesh):
    return sum(
        max(0, len(face.vertices) - 2)
        for face in mesh.polygons
    )


def connected_components(bm):
    visited = set()
    sizes = []

    for start in bm.verts:
        if start in visited:
            continue

        stack = [start]
        visited.add(start)
        size = 0

        while stack:
            vertex = stack.pop()
            size += 1

            for edge in vertex.link_edges:
                other = edge.other_vert(vertex)

                if other not in visited:
                    visited.add(other)
                    stack.append(other)

        sizes.append(size)

    return sorted(sizes, reverse=True)


def inspect_mesh(obj):
    mesh = obj.data

    bm = bmesh.new()

    try:
        bm.from_mesh(mesh)
        bm.normal_update()

        components = connected_components(bm)

        boundary_edges = sum(
            edge.is_boundary for edge in bm.edges
        )

        nonmanifold_edges = sum(
            not edge.is_manifold for edge in bm.edges
        )

        loose_edges = sum(
            edge.is_wire for edge in bm.edges
        )

        degenerate_faces = sum(
            face.calc_area() < 1e-12
            for face in bm.faces
        )

        # Diagnóstico em cópia temporária.
        before_weld = len(bm.verts)

        bmesh.ops.remove_doubles(
            bm,
            verts=list(bm.verts),
            dist=0.000001,
        )

        coincident_vertices = (
            before_weld - len(bm.verts)
        )

    finally:
        bm.free()

    materials = []

    for material in mesh.materials:
        materials.append(
            material.name if material else None
        )

    uv_layers = [
        layer.name
        for layer in mesh.uv_layers
    ]

    modifiers = [
        modifier.type
        for modifier in obj.modifiers
    ]

    return {
        "name": obj.name,
        "vertices": len(mesh.vertices),
        "faces": len(mesh.polygons),
        "triangles": triangle_count(mesh),
        "boundary_edges": boundary_edges,
        "nonmanifold_edges": nonmanifold_edges,
        "loose_edges": loose_edges,
        "degenerate_faces": degenerate_faces,
        "connected_components": len(components),
        "largest_components": components[:10],
        "potential_coincident_vertices": coincident_vertices,
        "uv_layers": uv_layers,
        "materials": materials,
        "modifiers": modifiers,
        "armature": (
            obj.find_armature().name
            if obj.find_armature()
            else None
        ),
        "shape_keys": (
            list(mesh.shape_keys.key_blocks.keys())
            if mesh.shape_keys
            else []
        ),
    }


def inspect_transforms(obj):
    values = (
        list(obj.location)
        + list(obj.rotation_euler)
        + list(obj.scale)
    )

    return {
        "name": obj.name,
        "location": list(obj.location),
        "rotation_euler": list(obj.rotation_euler),
        "scale": list(obj.scale),
        "finite": all(
            math.isfinite(float(value))
            for value in values
        ),
    }


def main():
    source, report_path = arguments()

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    bpy.ops.import_scene.gltf(
        filepath=str(source)
    )

    objects = list(bpy.data.objects)

    meshes = [
        obj for obj in objects
        if obj.type == "MESH"
    ]

    armatures = [
        obj.name for obj in objects
        if obj.type == "ARMATURE"
    ]

    actions = [
        action.name
        for action in bpy.data.actions
    ]

    errors = []
    warnings = []
    info = []

    mesh_results = [
        inspect_mesh(obj)
        for obj in meshes
    ]

    transforms = [
        inspect_transforms(obj)
        for obj in objects
    ]

    if not meshes:
        errors.append(
            "Nenhuma malha encontrada."
        )

    total_triangles = sum(
        result["triangles"]
        for result in mesh_results
    )

    total_vertices = sum(
        result["vertices"]
        for result in mesh_results
    )

    if total_triangles == 0:
        errors.append(
            "Modelo sem triângulos renderizáveis."
        )

    for result in mesh_results:
        name = result["name"]

        if result["degenerate_faces"] > 0:
            warnings.append(
                f"{name}: faces degeneradas detectadas."
            )

        if result["loose_edges"] > 0:
            warnings.append(
                f"{name}: arestas soltas detectadas."
            )

        if result["nonmanifold_edges"] > 0:
            warnings.append(
                f"{name}: topologia não manifold."
            )

        if result["connected_components"] > 1:
            warnings.append(
                f"{name}: componentes desconectados."
            )

        if result["potential_coincident_vertices"] > 0:
            info.append(
                f"{name}: vértices potencialmente coincidentes; "
                "podem representar separações legítimas de UV."
            )

        if not result["uv_layers"]:
            warnings.append(
                f"{name}: nenhuma camada UV."
            )

        if not result["materials"]:
            warnings.append(
                f"{name}: nenhum material."
            )

    for transform in transforms:
        if not transform["finite"]:
            errors.append(
                f"{transform['name']}: transformação inválida."
            )

    if not armatures:
        info.append(
            "Modelo estático: nenhuma armature encontrada."
        )

    if not actions:
        info.append(
            "Nenhuma ação de animação encontrada."
        )

    if errors:
        status = "FAIL"
    elif warnings:
        status = "WARNING"
    else:
        status = "PASS"

    report = {
        "source": str(source),
        "created_at": datetime.now().isoformat(),
        "status": status,
        "summary": {
            "mesh_objects": len(meshes),
            "total_vertices": total_vertices,
            "total_triangles": total_triangles,
            "armatures": len(armatures),
            "actions": len(actions),
            "source_size_mb": round(
                source.stat().st_size / (1024 ** 2),
                2,
            ),
        },
        "meshes": mesh_results,
        "transforms": transforms,
        "armatures": armatures,
        "actions": actions,
        "errors": errors,
        "warnings": warnings,
        "info": info,
    }

    report_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    report_path.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
            default=str,
        ),
        encoding="utf-8",
    )

    print(
        "\n=== ASSETFACTORY - VALIDAÇÃO 3D ===",
        flush=True,
    )

    print(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
            default=str,
        ),
        flush=True,
    )

    print(
        f"\n[VALIDATION_STATUS] {status}",
        flush=True,
    )


if __name__ == "__main__":
    main()
