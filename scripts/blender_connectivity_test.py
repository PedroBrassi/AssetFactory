
import bpy
import bmesh
import json
import sys

from pathlib import Path


def components(bm):
    visited = set()
    sizes = []

    for vertex in bm.verts:
        if vertex in visited:
            continue

        stack = [vertex]
        visited.add(vertex)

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


def measure(bm):
    sizes = components(bm)

    return {
        "vertices": len(bm.verts),
        "edges": len(bm.edges),
        "faces": len(bm.faces),
        "components": len(sizes),
        "largest_components": sizes[:10],
        "boundary_edges": sum(
            edge.is_boundary for edge in bm.edges
        ),
        "nonmanifold_edges": sum(
            not edge.is_manifold for edge in bm.edges
        ),
    }


def main():
    if "--" not in sys.argv:
        raise ValueError(
            "Informe GLB e JSON após --"
        )

    args = sys.argv[
        sys.argv.index("--") + 1:
    ]

    if len(args) != 2:
        raise ValueError(
            "Uso: modelo.glb relatorio.json"
        )

    source = Path(args[0]).resolve()
    destination = Path(args[1]).resolve()

    if not source.is_file():
        raise FileNotFoundError(source)

    if source.suffix.lower() != ".glb":
        raise ValueError("O modelo deve ser GLB.")

    if source == destination:
        raise ValueError(
            "O relatório não pode sobrescrever o modelo."
        )

    bpy.ops.object.select_all(
        action="SELECT"
    )

    bpy.ops.object.delete(
        use_global=False
    )

    bpy.ops.import_scene.gltf(
        filepath=str(source)
    )

    meshes = [
        obj
        for obj in bpy.data.objects
        if obj.type == "MESH"
    ]

    results = []

    for obj in meshes:
        bm = bmesh.new()

        try:
            bm.from_mesh(obj.data)

            before = measure(bm)

            original_vertices = len(bm.verts)

            # Operação somente em memória.
            bmesh.ops.remove_doubles(
                bm,
                verts=list(bm.verts),
                dist=0.000001,
            )

            bm.normal_update()

            after = measure(bm)

            results.append({
                "name": obj.name,
                "before": before,
                "after": after,
                "merged_vertices": (
                    original_vertices
                    - len(bm.verts)
                ),
            })

        finally:
            bm.free()

    report = {
        "source": str(source),
        "weld_distance": 0.000001,
        "saved_mesh_changes": False,
        "meshes": results,
    }

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    destination.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n=== CONECTIVIDADE 3D ===")

    for result in results:
        print(
            "Malha:",
            result["name"]
        )

        print(
            "Componentes antes:",
            result["before"]["components"]
        )

        print(
            "Componentes depois:",
            result["after"]["components"]
        )

        print(
            "Vértices unidos:",
            result["merged_vertices"]
        )

        print(
            "Não manifold antes:",
            result["before"]["nonmanifold_edges"]
        )

        print(
            "Não manifold depois:",
            result["after"]["nonmanifold_edges"]
        )

    print("\nRelatório:", destination)


if __name__ == "__main__":
    main()
