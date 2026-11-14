import bpy
import json
import sys
from pathlib import Path

args = sys.argv[sys.argv.index("--") + 1:]
model_path = Path(args[0])

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)

bpy.ops.import_scene.gltf(filepath=str(model_path))

results = {
    "model": str(model_path),
    "objects": [],
    "total_vertices": 0,
    "total_faces": 0,
    "total_materials": 0,
}

for obj in bpy.data.objects:
    if obj.type != "MESH":
        continue

    mesh = obj.data

    info = {
        "name": obj.name,
        "vertices": len(mesh.vertices),
        "faces": len(mesh.polygons),
        "materials": len(mesh.materials),
        "dimensions": list(obj.dimensions),
    }

    results["objects"].append(info)
    results["total_vertices"] += info["vertices"]
    results["total_faces"] += info["faces"]
    results["total_materials"] += info["materials"]

print("\n=== ASSET FACTORY - DIAGNOSTICO DA MALHA ===")
print(json.dumps(results, indent=2, ensure_ascii=False))
