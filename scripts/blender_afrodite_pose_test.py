"""Experimental Afrodite A-pose rig. Never replaces the source or exports a game rig."""
import json
import math
from pathlib import Path
import sys
import bpy
import bmesh
from mathutils import Vector, Quaternion
from mathutils.kdtree import KDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_animation_audit import sha256


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    if len(args) != 2:
        raise ValueError("Informe o GLB da Afrodite e uma pasta nova.")
    source, target = (Path(value).resolve() for value in args)
    if source.suffix.lower() != ".glb" or not source.is_file():
        raise ValueError("GLB de origem inválido.")
    digest = sha256(source)
    target.mkdir(parents=True, exist_ok=False)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(source))
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if len(meshes) != 1:
        raise ValueError("Este experimento espera a malha única da Afrodite.")
    obj = meshes[0]
    points = [obj.matrix_world @ v.co for v in obj.data.vertices]
    low = Vector(tuple(min(p[i] for p in points) for i in range(3)))
    high = Vector(tuple(max(p[i] for p in points) for i in range(3)))
    height = high.z - low.z
    center_x = (low.x + high.x) / 2
    def point(x, y, z):
        return (center_x + x * height, y * height, low.z + z * height)
    rig_data = bpy.data.armatures.new("ExperimentalSkeleton")
    rig = bpy.data.objects.new("Afrodite_TestRig", rig_data)
    bpy.context.scene.collection.objects.link(rig)
    rig.show_in_front = True
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    def bone(name, head, tail, parent=None):
        result = rig_data.edit_bones.new(name)
        result.head, result.tail = point(*head), point(*tail)
        if parent:
            result.parent = rig_data.edit_bones[parent]
        return result
    bone("pelvis", (0,0,.44), (0,0,.52))
    bone("spine", (0,0,.52), (0,0,.72), "pelvis")
    bone("neck", (0,0,.72), (0,0,.80), "spine")
    bone("head", (0,0,.80), (0,0,.94), "neck")
    for side, sign in (("L", 1), ("R", -1)):
        bone("upper_arm."+side, (sign*.13,-.03,.71), (sign*.225,-.02,.56), "spine")
        bone("forearm."+side, (sign*.225,-.02,.56), (sign*.29,-.02,.46), "upper_arm."+side)
        bone("hand."+side, (sign*.29,-.02,.46), (sign*.31,-.02,.435), "forearm."+side)
        bone("thigh."+side, (sign*.07,.015,.46), (sign*.075,-.02,.25), "pelvis")
        bone("shin."+side, (sign*.075,-.02,.25), (sign*.075,.01,.055), "thigh."+side)
        bone("foot."+side, (sign*.075,.01,.055), (sign*.075,-.075,.025), "shin."+side)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.select_set(True)
    weighting_error = None
    try:
        bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    except RuntimeError as error:
        weighting_error = str(error)
    bone_groups = {group.index for group in obj.vertex_groups if group.name in rig_data.bones}
    unweighted = sum(not any(g.group in bone_groups and g.weight > 1e-6 for g in v.groups) for v in obj.data.vertices)
    weighted_fraction = 1 - unweighted / len(obj.data.vertices)
    attempts = [{"method": "original_heat", "unweighted_vertices": unweighted, "error": weighting_error}]
    weighting = "Blender automatic heat weights"
    if unweighted:
        helper = obj.copy()
        helper.data = obj.data.copy()
        helper.name = "TemporaryWeldedWeightSource"
        bpy.context.scene.collection.objects.link(helper)
        helper.modifiers.clear()
        helper.vertex_groups.clear()
        bm = bmesh.new()
        try:
            bm.from_mesh(helper.data)
            bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=1e-6)
            bm.to_mesh(helper.data)
        finally:
            bm.free()
        bpy.ops.object.select_all(action="DESELECT")
        helper.select_set(True)
        rig.select_set(True)
        bpy.context.view_layer.objects.active = rig
        helper_error = None
        try:
            bpy.ops.object.parent_set(type="ARMATURE_AUTO")
        except RuntimeError as error:
            helper_error = str(error)
        groups = {g.index: g.name for g in helper.vertex_groups if g.name in rig_data.bones}
        missing = sum(not any(g.group in groups and g.weight > 1e-6 for g in v.groups) for v in helper.data.vertices)
        attempts.append({"method": "welded_copy_heat", "unweighted_vertices": missing, "error": helper_error})
        if missing == 0:
            obj.vertex_groups.clear()
            dest_groups = {name: obj.vertex_groups.new(name=name) for name in groups.values()}
            tree = KDTree(len(helper.data.vertices))
            for v in helper.data.vertices:
                tree.insert(v.co, v.index)
            tree.balance()
            for v in obj.data.vertices:
                _, index, _ = tree.find(v.co)
                for group in helper.data.vertices[index].groups:
                    if group.group in groups:
                        dest_groups[groups[group.group]].add([v.index], group.weight, "REPLACE")
            weighting = "Blender heat weights transferred from a temporary position-welded copy"
        bpy.data.objects.remove(helper, do_unlink=True)
        bone_groups = {g.index for g in obj.vertex_groups if g.name in rig_data.bones}
        unweighted = sum(not any(g.group in bone_groups and g.weight > 1e-6 for g in v.groups) for v in obj.data.vertices)
    if unweighted:
        # Explicit experimental fallback; not an anatomically validated skin.
        obj.vertex_groups.clear()
        dest_groups = {b.name: obj.vertex_groups.new(name=b.name) for b in rig_data.bones}
        segments = [(b.name, b.head_local, b.tail_local) for b in rig_data.bones]
        for vertex in obj.data.vertices:
            position = rig.matrix_world.inverted() @ (obj.matrix_world @ vertex.co)
            distances = []
            for name, head, tail in segments:
                direction = tail-head
                t = max(0, min(1, (position-head).dot(direction)/direction.length_squared))
                distances.append(((position-(head+t*direction)).length, name))
            nearest = sorted(distances)[:4]
            weights = [(1/max(distance, height*.015)**4, name) for distance,name in nearest]
            total = sum(w for w,_ in weights)
            for weight,name in weights:
                dest_groups[name].add([vertex.index], weight/total, "REPLACE")
        weighting = "EXPERIMENTAL distance-to-bone fallback; requires manual correction"
        unweighted = 0
    weighted_fraction = 1 - unweighted / len(obj.data.vertices)
    report = {"source": str(source), "source_sha256": digest, "bones": len(rig_data.bones),
              "weighting": weighting, "heat_attempts": attempts,
              "unweighted_vertices": unweighted, "weighted_fraction": weighted_fraction,
              "status": "EXPERIMENTAL_NOT_GAME_READY", "poses": [],
              "limitations": ["Posições de ossos aproximadas para esta Afrodite em A-pose, não um autorig genérico.",
                               "Pesos de ensaio não foram corrigidos manualmente. Defeitos podem vir dos pesos ou da posição dos ossos, além da geometria.",
                               "Roupas e cabelo compartilham a malha; não há controles próprios, dedos ou animação de caminhada."]}
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.display.shading.show_cavity = True
    scene.display.shading.background_type = "WORLD"
    scene.world = bpy.data.worlds.new("PoseReviewWorld")
    scene.world.color = (.06, .06, .06)
    scene.render.resolution_x = scene.render.resolution_y = 640
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    camera_data = bpy.data.cameras.new("PoseReviewCamera")
    camera = bpy.data.objects.new("PoseReviewCamera", camera_data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = height * 1.4
    camera_data.clip_end = 100
    center = (low + high) / 2
    cases = [(1, "rest", None, (1,0,0), 0, (0,-1,0)),
             (30, "knee_60", "shin.L", (1,0,0), 60, (1,0,0)),
             (60, "elbow_75", "forearm.L", (0,1,0), -75, (0,-1,0)),
             (90, "shoulder_45", "upper_arm.L", (0,1,0), -45, (0,-1,0)),
             (120, "rest_end", None, (1,0,0), 0, (0,-1,0))]
    rest_edges = [(points[e.vertices[0]]-points[e.vertices[1]]).length for e in obj.data.edges]
    if weighted_fraction < .99:
        report["status"] = "WEIGHTING_FAILED_REQUIRES_REVIEW"
        cases = cases[:1]
    for frame, label, changed, axis, angle, view in cases:
        scene.frame_set(frame)
        for pb in rig.pose.bones:
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = Quaternion()
        if changed:
            pb = rig.pose.bones[changed]
            local_axis = pb.bone.matrix_local.to_3x3().inverted() @ Vector(axis)
            pb.rotation_quaternion = Quaternion(local_axis.normalized(), math.radians(angle))
        for pb in rig.pose.bones:
            pb.keyframe_insert(data_path="rotation_quaternion", frame=frame)
        scene.timeline_markers.new(label, frame=frame)
        bpy.context.view_layer.update()
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        try:
            moved = [evaluated.matrix_world @ v.co for v in mesh.vertices]
            ratios = [(moved[e.vertices[0]]-moved[e.vertices[1]]).length/rest_edges[i]
                      for i,e in enumerate(obj.data.edges) if rest_edges[i] > 1e-8]
            report["poses"].append({"frame": frame, "name": label, "bone": changed,
                "angle_degrees": angle, "max_edge_ratio": max(ratios),
                "edges_over_3x": sum(r > 3 for r in ratios), "edges_under_0_2x": sum(r < .2 for r in ratios),
                "max_displacement": max((a-b).length for a,b in zip(points,moved))})
        finally:
            evaluated.to_mesh_clear()
        camera.location = center + Vector(view)*height*3
        camera.rotation_euler = (center-camera.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(target/(label+".png"))
        bpy.ops.render.render(write_still=True)
    scene.frame_start, scene.frame_end = 1, 120
    scene.frame_set(1)
    camera.location = center + Vector((0,-1,0))*height*3
    camera.rotation_euler = (center-camera.location).to_track_quat("-Z", "Y").to_euler()
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(target/"pose_test.blend"))
    if sha256(source) != digest:
        raise RuntimeError("Hash da origem mudou durante o teste.")
    (target/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    print("POSE_TEST " + json.dumps(report))


if __name__ == "__main__":
    main()
