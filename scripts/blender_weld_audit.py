import bpy
import bmesh
import json
import sys

model = sys.argv[sys.argv.index("--") + 1]

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
bpy.ops.import_scene.gltf(filepath=model)

def diagnose(bm):
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    visited = set()
    components = []

    for start in bm.verts:
        if start in visited:
            continue

        stack = [start]
        visited.add(start)
        count = 0

        while stack:
            vert = stack.pop()
            count += 1

            for edge in vert.link_edges:
                other = edge.other_vert(vert)
                if other not in visited:
                    visited.add(other)
                    stack.append(other)

        components.append(count)

    components.sort(reverse=True)

    return {
        "vertices": len(bm.verts),
        "faces": len(bm.faces),
        "components": len(components),
        "largest_components": components[:10],
        "boundary_edges": sum(e.is_boundary for e in bm.edges),
        "nonmanifold_edges": sum(not e.is_manifold for e in bm.edges),
    }

for obj in bpy.data.objects:
    if obj.type != "MESH":
        continue

    bm = bmesh.new()
    bm.from_mesh(obj.data)

    before = diagnose(bm)

    # TESTE TEMPORARIO: nao modifica o objeto original.
    bmesh.ops.remove_doubles(
        bm,
        verts=list(bm.verts),
        dist=0.000001
    )

    after = diagnose(bm)

    print("\n=== DIAGNOSTICO DE VERTICES COINCIDENTES ===")
    print(json.dumps({
        "before": before,
        "after_temporary_weld": after,
        "vertices_merged": (
            before["vertices"] - after["vertices"]
        ),
        "note": "Apenas diagnostico. Nenhum GLB foi alterado."
    }, indent=2, ensure_ascii=False))

    bm.free()
