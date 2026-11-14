import bpy
import bmesh
import json
import sys

model_path = sys.argv[sys.argv.index("--") + 1]

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
bpy.ops.import_scene.gltf(filepath=model_path)

results = []

for obj in bpy.data.objects:
    if obj.type != "MESH":
        continue

    bm = bmesh.new()
    bm.from_mesh(obj.data)

    boundary = sum(e.is_boundary for e in bm.edges)
    nonmanifold = sum(not e.is_manifold for e in bm.edges)
    loose = sum(e.is_wire for e in bm.edges)
    degenerate = sum(f.calc_area() < 1e-12 for f in bm.faces)

    visited = set()
    components = []

    for vertex in bm.verts:
        if vertex in visited:
            continue

        stack = [vertex]
        visited.add(vertex)
        count = 0

        while stack:
            current = stack.pop()
            count += 1

            for edge in current.link_edges:
                neighbor = edge.other_vert(current)

                if neighbor not in visited:
                    visited.add(neighbor)
                    stack.append(neighbor)

        components.append(count)

    components.sort(reverse=True)

    results.append({
        "object": obj.name,
        "vertices": len(bm.verts),
        "faces": len(bm.faces),
        "boundary_edges": boundary,
        "nonmanifold_edges": nonmanifold,
        "loose_edges": loose,
        "degenerate_faces": degenerate,
        "connected_components": len(components),
        "largest_components_vertices": components[:10],
        "uv_layers": len(obj.data.uv_layers),
        "materials": len(obj.data.materials),
    })

    bm.free()

print("\n=== DIAGNOSTICO DE TOPOLOGIA ===")
print(json.dumps(results, indent=2, ensure_ascii=False))
