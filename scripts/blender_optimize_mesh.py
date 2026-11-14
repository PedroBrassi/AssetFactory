
import bpy
import json
import sys

from pathlib import Path


# ==========================================
# Argumentos
# ==========================================

def read_arguments():
    if "--" not in sys.argv:
        raise ValueError(
            "Uso: blender --background --python "
            "blender_optimize_mesh.py -- "
            "origem.glb destino.glb relatorio.json ratio"
        )

    args = sys.argv[sys.argv.index("--") + 1:]

    if len(args) != 4:
        raise ValueError(
            "Esperados: origem, destino, relatório e ratio."
        )

    source = Path(args[0]).resolve()
    destination = Path(args[1]).resolve()
    report_path = Path(args[2]).resolve()
    ratio = float(args[3])

    if not source.is_file():
        raise FileNotFoundError(source)

    if source.suffix.lower() != ".glb":
        raise ValueError("A origem deve ser um GLB.")

    if destination.suffix.lower() != ".glb":
        raise ValueError("O destino deve ser um GLB.")

    if source == destination:
        raise ValueError(
            "O arquivo original não pode ser sobrescrito."
        )

    if destination.exists():
        raise FileExistsError(
            f"Destino já existe: {destination}"
        )

    if report_path.exists():
        raise FileExistsError(
            f"Relatório já existe: {report_path}"
        )

    if not 0.1 <= ratio <= 1.0:
        raise ValueError(
            "O ratio deve estar entre 0.1 e 1.0."
        )

    return source, destination, report_path, ratio


def count_triangles(mesh):
    return sum(
        max(0, len(poly.vertices) - 2)
        for poly in mesh.polygons
    )


def mesh_stats(obj):
    mesh = obj.data

    return {
        "vertices": len(mesh.vertices),
        "faces": len(mesh.polygons),
        "triangles": count_triangles(mesh),
        "uv_layers": len(mesh.uv_layers),
        "materials": len(mesh.materials),
    }


def select_only(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


# ==========================================
# Execução
# ==========================================

def main():
    source, destination, report_path, ratio = (
        read_arguments()
    )

    print("\n=== ASSETFACTORY OPTIMIZER ===", flush=True)
    print("Origem:", source, flush=True)
    print("Destino:", destination, flush=True)
    print("Ratio:", ratio, flush=True)

    # Cena limpa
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
            "Nenhum objeto MESH encontrado."
        )

    # Não modificar modelos já preparados
    # para animação nesta primeira versão.
    for obj in meshes:
        if obj.find_armature() is not None:
            raise RuntimeError(
                f"Modelo com armature detectado: {obj.name}. "
                "Otimização automática cancelada."
            )

        if obj.data.shape_keys is not None:
            raise RuntimeError(
                f"Shape keys detectadas em {obj.name}. "
                "Otimização automática cancelada."
            )

    original_stats = {
        obj.name: mesh_stats(obj)
        for obj in meshes
    }

    original_triangles = sum(
        stats["triangles"]
        for stats in original_stats.values()
    )

    if original_triangles == 0:
        raise RuntimeError(
            "Modelo sem triângulos."
        )

    processed = []

    for obj in meshes:
        before = original_stats[obj.name]

        # Objetos muito pequenos são preservados.
        if before["triangles"] < 500:
            processed.append({
                "name": obj.name,
                "action": "preserved_small_mesh",
                "before": before,
                "after": mesh_stats(obj),
            })
            continue

        if ratio >= 1.0:
            processed.append({
                "name": obj.name,
                "action": "preserved",
                "before": before,
                "after": mesh_stats(obj),
            })
            continue

        select_only(obj)

        modifier = obj.modifiers.new(
            name="AssetFactory_Decimate",
            type="DECIMATE",
        )

        modifier.decimate_type = "COLLAPSE"
        modifier.ratio = ratio
        modifier.use_collapse_triangulate = False

        bpy.ops.object.modifier_apply(
            modifier=modifier.name
        )

        after = mesh_stats(obj)

        if after["uv_layers"] != before["uv_layers"]:
            raise RuntimeError(
                f"Camadas UV alteradas: {obj.name}"
            )

        if after["materials"] != before["materials"]:
            raise RuntimeError(
                f"Quantidade de materiais alterada: {obj.name}"
            )

        if after["triangles"] > before["triangles"]:
            raise RuntimeError(
                f"Triângulos aumentaram: {obj.name}"
            )

        processed.append({
            "name": obj.name,
            "action": "decimated",
            "before": before,
            "after": after,
        })

    optimized_triangles = sum(
        count_triangles(obj.data)
        for obj in meshes
    )

    reduction = round(
        100 * (
            1 - optimized_triangles / original_triangles
        ),
        2,
    )

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    report_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    # Exportar a cena para preservar os objetos
    # e suas transformações.
    bpy.ops.object.select_all(action="DESELECT")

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
            "Falha ao exportar GLB otimizado."
        )

    with destination.open("rb") as file:
        if file.read(4) != b"glTF":
            raise RuntimeError(
                "GLB exportado possui cabeçalho inválido."
            )

    report = {
        "source": str(source),
        "output": str(destination),
        "ratio_requested": ratio,
        "original_triangles": original_triangles,
        "optimized_triangles": optimized_triangles,
        "reduction_percent": reduction,
        "original_size_mb": round(
            source.stat().st_size / (1024 ** 2),
            2,
        ),
        "optimized_size_mb": round(
            destination.stat().st_size / (1024 ** 2),
            2,
        ),
        "objects": processed,
        "status": "PENDING_VISUAL_APPROVAL",
    }

    report_path.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n=== RESULTADO ===", flush=True)
    print(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
        ),
        flush=True,
    )

    print(
        "\n[OK] Otimização concluída. "
        "Aguardando aprovação visual.",
        flush=True,
    )


if __name__ == "__main__":
    main()
