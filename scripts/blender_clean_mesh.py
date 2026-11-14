import bpy
import bmesh
import json
import sys
from pathlib import Path
from mathutils.kdtree import KDTree

source, destination = map(
    Path, sys.argv[sys.argv.index("--") + 1:]
)

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
bpy.ops.import_scene.gltf(filepath=str(source))

objects = [o for o in bpy.data.objects if o.type == "MESH"]

if len(objects) != 1:
    raise RuntimeError("Esperada exatamente uma malha.")

obj = objects[0]

original_faces = len(obj.data.polygons)
original_uvs = len(obj.data.uv_layers)
original_materials = len(obj.data.materials)

# Cria uma copia topologica temporaria.
audit = bmesh.new()
audit.from_mesh(obj.data)

bmesh.ops.remove_doubles(
    audit,
    verts=list(audit.verts),
    dist=0.000001
)

visited = set()
components = []

for start in audit.verts:
    if start in visited:
        continue

    stack = [start]
    visited.add(start)
    component = []

    while stack:
        vertex = stack.pop()
        component.append(vertex)

        for edge in vertex.link_edges:
            other = edge.other_vert(vertex)

            if other not in visited:
                visited.add(other)
                stack.append(other)

    components.append(component)

components.sort(key=len, reverse=True)

sizes = [len(c) for c in components]

if sizes != [112297, 10]:
    audit.free()
    raise RuntimeError(
        f"Topologia inesperada: {sizes[:10]}"
    )

small = components[1]

small_faces = {
    face
    for vertex in small
    for face in vertex.link_faces
}

if len(small_faces) != 16:
    audit.free()
    raise RuntimeError("Fragmento nao possui 16 faces.")

# Busca as coordenadas do fragmento na malha original,
# preservando as duplicacoes de UV.
tree = KDTree(len(small))

for index, vertex in enumerate(small):
    tree.insert(vertex.co.copy(), index)

tree.balance()

bm = bmesh.new()
bm.from_mesh(obj.data)

to_remove = [
    v for v in bm.verts
    if tree.find_range(v.co, 0.000001)
]

affected_faces = {
    face
    for vertex in to_remove
    for face in vertex.link_faces
}

# Interrompe caso o mapeamento inclua partes extras.
if len(affected_faces) != 16:
    bm.free()
    audit.free()
    raise RuntimeError(
        f"Remocao insegura: {len(affected_faces)} faces."
    )

removed_vertices = len(to_remove)

bmesh.ops.delete(
    bm,
    geom=to_remove,
    context="VERTS"
)

bm.to_mesh(obj.data)
bm.free()
audit.free()

obj.data.update()

final_faces = len(obj.data.polygons)

if final_faces != original_faces - 16:
    raise RuntimeError("Contagem de faces inesperada.")

if len(obj.data.uv_layers) != original_uvs:
    raise RuntimeError("Camadas UV alteradas.")

if len(obj.data.materials) != original_materials:
    raise RuntimeError("Materiais alterados.")

bpy.ops.object.select_all(action="DESELECT")
obj.select_set(True)
bpy.context.view_layer.objects.active = obj

# Exporta uma COPIA, preservando o GLB original.
bpy.ops.export_scene.gltf(
    filepath=str(destination),
    export_format="GLB",
    use_selection=True
)

if not destination.is_file():
    raise RuntimeError("GLB nao foi gerado.")

print("\n=== CORRECAO CONCLUIDA ===")
print(json.dumps({
    "faces_originais": original_faces,
    "faces_finais": final_faces,
    "faces_removidas": 16,
    "vertices_removidos": removed_vertices,
    "uv_layers": len(obj.data.uv_layers),
    "materiais": len(obj.data.materials),
    "arquivo": str(destination)
}, indent=2, ensure_ascii=False))
