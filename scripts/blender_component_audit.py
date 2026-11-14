import bpy
import bmesh
import json
import sys

model = sys.argv[sys.argv.index("--") + 1]

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)

bpy.ops.import_scene.gltf(filepath=model)

obj = next(
    o for o in bpy.data.objects
    if o.type == "MESH"
)

bm = bmesh.new()
bm.from_mesh(obj.data)

bmesh.ops.remove_doubles(
    bm,
    verts=list(bm.verts),
    dist=0.000001
)

visited = set()
components = []

for start in bm.verts:
    if start in visited:
        continue

    stack = [start]
    visited.add(start)
    vertices = []

    while stack:
        vertex = stack.pop()
        vertices.append(vertex)

        for edge in vertex.link_edges:
            other = edge.other_vert(vertex)

            if other not in visited:
                visited.add(other)
                stack.append(other)

    components.append(vertices)

components.sort(key=len, reverse=True)

report = []

for component in components:
    xs = [v.co.x for v in component]
    ys = [v.co.y for v in component]
    zs = [v.co.z for v in component]

    faces = {
        face
        for vertex in component
        for face in vertex.link_faces
    }

    report.append({
        "vertices": len(component),
        "faces": len(faces),
        "center": [
            round((min(axis) + max(axis)) / 2, 6)
            for axis in (xs, ys, zs)
        ],
        "dimensions": [
            round(max(axis) - min(axis), 6)
            for axis in (xs, ys, zs)
        ]
    })

print("\n=== COMPONENTES GEOMETRICOS ===")
print(json.dumps(report, indent=2))

bm.free()

print("\n[OK] Auditoria concluida.")
print("[OK] Nenhum arquivo foi modificado.")
