
import bpy
import bmesh
import json
import math
import sys

from datetime import datetime
from pathlib import Path


WELD_DISTANCE = 0.000001
AREA_EPSILON = 1e-12


def get_arguments():
    if "--" not in sys.argv:
        raise ValueError(
            "Uso: blender --background --python "
            "blender_repair_mesh.py -- entrada.glb saida.glb"
        )

    args = sys.argv[sys.argv.index("--") + 1:]

    if len(args) != 2:
        raise ValueError(
            "Informe o GLB de entrada e o GLB de saída."
        )

    source = Path(args[0]).resolve()
    destination = Path(args[1]).resolve()

    if not source.is_file():
        raise FileNotFoundError(source)

    if source.suffix.lower() != ".glb":
        raise ValueError("A entrada deve ser um GLB.")

    if destination.suffix.lower() != ".glb":
        raise ValueError("A saída deve ser um GLB.")

    if source == destination:
        raise ValueError(
            "A saída não pode sobrescrever o modelo original."
        )

    if destination.exists():
        raise FileExistsError(
            f"Arquivo de saída já existe: {destination}"
        )

    return source, destination


def get_mesh_objects():
    return [
        obj for obj in bpy.data.objects
        if obj.type == "MESH"
    ]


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
            current = stack.pop()
            size += 1

            for edge in current.link_edges:
                other = edge.other_vert(current)

                if other not in visited:
                    visited.add(other)
                    stack.append(other)

        sizes.append(size)

    return sorted(sizes, reverse=True)


def inspect_bmesh(bm):
    sizes = connected_components(bm)

    return {
        "vertices": len(bm.verts),
        "edges": len(bm.edges),
        "faces": len(bm.faces),
        "components": len(sizes),
        "largest_components": sizes[:10],
        "boundary_edges": sum(
            edge.is_boundary
            for edge in bm.edges
        ),
        "nonmanifold_edges": sum(
            not edge.is_manifold
            for edge in bm.edges
        ),
        "degenerate_faces": sum(
            face.calc_area() < AREA_EPSILON
            for face in bm.faces
        ),
        "loose_edges": sum(
            edge.is_wire
            for edge in bm.edges
        ),
    }


def inspect_object(obj):
    bm = bmesh.new()

    try:
        bm.from_mesh(obj.data)
        bm.normal_update()
        return inspect_bmesh(bm)
    finally:
        bm.free()


def geometry_metrics(obj):
    mesh = obj.data

    return {
        "triangles": sum(
            max(0, len(face.vertices) - 2)
            for face in mesh.polygons
        ),
        "uv_layers": [
            layer.name for layer in mesh.uv_layers
        ],
        "materials": [
            material.name if material else None
            for material in mesh.materials
        ],
        "dimensions": [
            float(value) for value in obj.dimensions
        ],
    }


def weld_object(obj):
    mesh = obj.data

    # Evita modificar outra malha que compartilhe
    # o mesmo datablock.
    if mesh.users > 1:
        obj.data = mesh.copy()
        mesh = obj.data

    before = inspect_object(obj)
    visual_before = geometry_metrics(obj)

    bm = bmesh.new()

    try:
        bm.from_mesh(mesh)

        bmesh.ops.remove_doubles(
            bm,
            verts=list(bm.verts),
            dist=WELD_DISTANCE,
        )

        bm.normal_update()

        after = inspect_bmesh(bm)

        if after["faces"] != before["faces"]:
            raise RuntimeError(
                f"{obj.name}: a soldagem mudou "
                "a quantidade de faces."
            )

        if after["degenerate_faces"] > before["degenerate_faces"]:
            raise RuntimeError(
                f"{obj.name}: surgiram faces degeneradas."
            )

        if after["nonmanifold_edges"] > before["nonmanifold_edges"]:
            raise RuntimeError(
                f"{obj.name}: aumentaram as arestas "
                "não manifold."
            )

        # Só aplica a alteração em memória
        # depois de passar pelos testes.
        bm.to_mesh(mesh)
        mesh.update()

    finally:
        bm.free()

    visual_after = geometry_metrics(obj)

    if visual_before["triangles"] != visual_after["triangles"]:
        raise RuntimeError(
            f"{obj.name}: contagem de triângulos alterada."
        )

    if len(visual_before["uv_layers"]) != len(
        visual_after["uv_layers"]
    ):
        raise RuntimeError(
            f"{obj.name}: quantidade de camadas UV alterada."
        )

    if len(visual_before["materials"]) != len(
        visual_after["materials"]
    ):
        raise RuntimeError(
            f"{obj.name}: quantidade de materiais alterada."
        )

    return {
        "name": obj.name,
        "before": before,
        "after": after,
        "vertices_merged": (
            before["vertices"] - after["vertices"]
        ),
        "visual_data_before": visual_before,
        "visual_data_after": visual_after,
    }


def import_glb(path):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    bpy.ops.import_scene.gltf(
        filepath=str(path)
    )

    meshes = get_mesh_objects()

    if not meshes:
        raise RuntimeError(
            f"Nenhuma malha encontrada em: {path}"
        )

    return meshes


def inspect_exported_meshes(path):
    meshes = import_glb(path)
    results = []

    for obj in meshes:
        before = inspect_object(obj)
        visual = geometry_metrics(obj)

        bm = bmesh.new()

        try:
            bm.from_mesh(obj.data)

            bmesh.ops.remove_doubles(
                bm,
                verts=list(bm.verts),
                dist=WELD_DISTANCE,
            )

            bm.normal_update()

            welded = inspect_bmesh(bm)

        finally:
            bm.free()

        results.append({
            "name": obj.name,
            "imported_topology": before,
            "topology_after_temporary_weld": welded,
            "visual_data": visual,
        })

    return results


def main():
    source, destination = get_arguments()

    print("\n=== ASSETFACTORY MESH REPAIR ===")

    print("[1/5] Importando modelo original")

    meshes = import_glb(source)

    print("[2/5] Aplicando soldagem controlada")

    repairs = []

    for obj in meshes:
        result = weld_object(obj)
        repairs.append(result)

        print(
            f"[OK] {obj.name}: "
            f"{result['vertices_merged']} vértices unidos"
        )

        print(
            "  Componentes:",
            result["before"]["components"],
            "->",
            result["after"]["components"],
        )

        print(
            "  Não manifold:",
            result["before"]["nonmanifold_edges"],
            "->",
            result["after"]["nonmanifold_edges"],
        )

    print("[3/5] Exportando GLB reparado")

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    bpy.ops.export_scene.gltf(
        filepath=str(destination),
        export_format="GLB",
        use_selection=False,
    )

    if (
        not destination.is_file()
        or destination.stat().st_size == 0
    ):
        raise RuntimeError(
            "Exportação não produziu um GLB válido."
        )

    print("[4/5] Reimportando para validação")

    exported = inspect_exported_meshes(destination)

    original_faces = sum(
        item["after"]["faces"]
        for item in repairs
    )

    exported_faces = sum(
        item["imported_topology"]["faces"]
        for item in exported
    )

    original_triangles = sum(
        item["visual_data_after"]["triangles"]
        for item in repairs
    )

    exported_triangles = sum(
        item["visual_data"]["triangles"]
        for item in exported
    )

    original_materials = sum(
        len(item["visual_data_after"]["materials"])
        for item in repairs
    )

    exported_materials = sum(
        len(item["visual_data"]["materials"])
        for item in exported
    )

    original_uvs = sum(
        len(item["visual_data_after"]["uv_layers"])
        for item in repairs
    )

    exported_uvs = sum(
        len(item["visual_data"]["uv_layers"])
        for item in exported
    )

    checks = {
        "faces_preserved": (
            original_faces == exported_faces
        ),
        "triangles_preserved": (
            original_triangles == exported_triangles
        ),
        "material_slots_preserved": (
            original_materials == exported_materials
        ),
        "uv_layer_counts_preserved": (
            original_uvs == exported_uvs
        ),
        "export_exists": destination.is_file(),
    }

    warnings = []

    for name, passed in checks.items():
        if not passed:
            warnings.append(
                f"Verificação não atendida: {name}"
            )

    # A exportação GLB pode reintroduzir separações
    # em vértices nas costuras UV.
    for item in exported:
        raw_topology = item["imported_topology"]
        welded_topology = item[
            "topology_after_temporary_weld"
        ]

        print(
            f"  {item['name']}: "
            f"{raw_topology['components']} componentes "
            "após importação; "
            f"{welded_topology['components']} "
            "após soldagem temporária"
        )

        if welded_topology["nonmanifold_edges"] > 0:
            warnings.append(
                f"{item['name']}: persistem arestas "
                "não manifold após soldagem temporária."
            )

        if welded_topology["degenerate_faces"] > 0:
            warnings.append(
                f"{item['name']}: existem faces degeneradas."
            )

    status = (
        "PENDING_VISUAL_APPROVAL"
        if not warnings
        else "REVIEW_REQUIRED"
    )

    report = {
        "source": str(source),
        "destination": str(destination),
        "created_at": datetime.now().isoformat(),
        "weld_distance": WELD_DISTANCE,
        "original_preserved": True,
        "repairs": repairs,
        "export_validation": exported,
        "checks": checks,
        "warnings": warnings,
        "status": status,
    }

    report_path = (
        destination.parent / "repair_report.json"
    )

    print("[5/5] Salvando relatório")

    report_path.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n=== RESULTADO ===")
    print("Status:", status)
    print("GLB:", destination)
    print("Relatório:", report_path)

    if warnings:
        for warning in warnings:
            print("[AVISO]", warning)


if __name__ == "__main__":
    main()
