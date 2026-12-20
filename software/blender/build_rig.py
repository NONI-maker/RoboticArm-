"""Mode 2, step 1: build the rigged product in Blender.

One bone per joint, placed on the real servo axis and limited to the joint's range. Parts follow their bone.
The same rig is used to animate the product and to render it.

Two ways in:
  --rig rig.json            joints, ranges, servo data, poses, actions (see assets/rig.bunny-arm.json)
      --parts parts.json    the real assembled parts, one STL each at the zero pose (from viewer_to_parts.py).
                            Without it the rig uses the rig's own "parts" list, else labelled stand-in boxes.
  --from-concept model.blend   a concept-3d export: joint empties (custom props axis, range_deg) with parts parented
                               to them. Servo data can be added with --servo servo.json (same "servo" blocks by joint id).

Run:  python build_rig.py --rig rig.json --parts parts/parts.json --out arm_rig.blend [--preview preview.png --pose Bunny]
      blender -b -P build_rig.py -- --rig rig.json --out arm_rig.blend

Bone convention (export_anim.py relies on it): each bone points along its joint axis, so the joint angle is the
bone's local Y rotation. Bone names are <ID>_<Name>, e.g. J2_Shoulder, the same names concept-3d gives its empties.
A joint with "mirror_of" (the Bunny Arm's idler jaw) copies another joint's angle and is never keyed or exported.
Actions come from the rig's "actions" block: keys of [seconds, pose name or {"pose": name, "J1": deg, ...}].
"""
import argparse, json, math, os, sys

import bpy
from mathutils import Vector, Matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from meshio_mm import read_stl  # noqa: E402

AXES = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1), "-x": (-1, 0, 0), "-y": (0, -1, 0), "-z": (0, 0, -1)}


def args():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--rig"); g.add_argument("--from-concept")
    p.add_argument("--servo", help="servo blocks by joint id, for --from-concept")
    p.add_argument("--parts", help="parts.json from viewer_to_parts.py: real assembled parts")
    p.add_argument("--pose", default=None, help="pose shown in the preview (default: the first pose)")
    p.add_argument("--out", required=True)
    p.add_argument("--preview", help="render a preview PNG of the first pose")
    p.add_argument("--fps", type=int, default=30)
    return p.parse_args(a)


def mm_scene(fps):
    s = bpy.context.scene
    s.unit_settings.system = "METRIC"; s.unit_settings.scale_length = 0.001; s.unit_settings.length_unit = "MILLIMETERS"
    s.render.fps = fps


def coll(name):
    c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if c.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(c)
    return c


def bone_name(j):
    return f"{j['id']}_{j['name']}"


def make_armature(name, joints):
    arm_data = bpy.data.armatures.new(name)
    arm = bpy.data.objects.new(name, arm_data)
    coll("Rig").objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = {}
    for j in joints:
        b = arm_data.edit_bones.new(bone_name(j))
        o = Vector(j["origin"]); ax = Vector(AXES[j["axis"]])
        b.head = o; b.tail = o + ax * 25.0
        b.roll = 0.0
        if j.get("parent"):
            b.parent = eb[j["parent"]]; b.use_connect = False
        eb[j["id"]] = b
    bpy.ops.object.mode_set(mode="POSE")
    for j in joints:
        pb = arm.pose.bones[bone_name(j)]
        pb.rotation_mode = "XYZ"
        pb.lock_rotation = (True, False, True)
        pb.lock_location = (True, True, True); pb.lock_scale = (True, True, True)
        if j.get("mirror_of"):
            src = next(x for x in joints if x["id"] == j["mirror_of"])
            c = pb.constraints.new("COPY_ROTATION")
            c.target = arm; c.subtarget = bone_name(src)
            c.use_x = False; c.use_z = False; c.use_y = True
            c.target_space = "LOCAL"; c.owner_space = "LOCAL"
            pb.lock_rotation = (True, True, True)
            pb["mirror_of"] = j["mirror_of"]; pb["axis"] = j["axis"]
            continue
        lo, hi = j["range_deg"]
        c = pb.constraints.new("LIMIT_ROTATION")
        c.use_limit_y = True; c.min_y = math.radians(lo); c.max_y = math.radians(hi)
        c.owner_space = "LOCAL"; c.use_transform_limit = True
        pb["range_deg"] = [float(lo), float(hi)]
        pb["axis"] = j["axis"]
        if "servo" in j:
            pb["servo"] = json.dumps(j["servo"])
        if "head" in j:
            pb["head"] = json.dumps(j["head"])
    bpy.ops.object.mode_set(mode="OBJECT")
    return arm


def parent_to_bone(ob, arm, bone):
    """Parent to a bone without moving the object. Uses the rest pose, so it is safe before any pose is set."""
    m = ob.matrix_world.copy()
    b = arm.data.bones[bone]
    bone_space = arm.matrix_world @ b.matrix_local @ Matrix.Translation((0, b.length, 0))   # bone parents sit at the tail
    ob.parent = arm; ob.parent_type = "BONE"; ob.parent_bone = bone
    ob.matrix_parent_inverse = bone_space.inverted()
    ob.matrix_basis = m


def standin_mesh(s):
    if s["shape"] == "cyl":
        r, h, n = s["d"] / 2, s["h"], 48
        v = [(r * math.cos(2 * math.pi * k / n), r * math.sin(2 * math.pi * k / n), z) for z in (0, h) for k in range(n)]
        f = [tuple(range(n))[::-1], tuple(range(n, 2 * n))] + [(k, (k + 1) % n, n + (k + 1) % n, n + k) for k in range(n)]
    else:
        x, y, z = (q / 2 for q in s["size"])
        v = [(sx * x, sy * y, sz * z) for sz in (-1, 1) for sy in (-1, 1) for sx in (-1, 1)]
        f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    return v, f


# render colours for the material names concept-3d pages use (linear RGB, roughness, metallic, alpha)
MATS = {
    "white": ((0.92, 0.91, 0.87), 0.85, 0.0, 1), "grey": ((0.10, 0.11, 0.13), 0.7, 0.0, 1),
    "black": ((0.012, 0.013, 0.015), 0.8, 0.0, 1), "lgrey": ((0.26, 0.28, 0.30), 0.6, 0.0, 1),
    "clear": ((0.75, 0.86, 0.92), 0.08, 0.0, 0.25), "tpu": ((0.035, 0.038, 0.045), 0.85, 0.0, 1),
    "servo": ((0.012, 0.014, 0.017), 0.55, 0.1, 1), "horn": ((0.67, 0.69, 0.72), 0.35, 0.7, 1),
    "steel": ((0.50, 0.52, 0.55), 0.3, 0.85, 1), "pcb": ((0.008, 0.009, 0.011), 0.5, 0.2, 1),
    "glass": ((0.002, 0.002, 0.002), 0.15, 0.3, 1), "parts": ((0.05, 0.06, 0.07), 0.35, 0.6, 1),
}


def material(name):
    m = bpy.data.materials.get(name)
    if m:
        return m
    col, rough, metal, alpha = MATS.get(name, MATS["white"])
    m = bpy.data.materials.new(name); m.diffuse_color = (*col, alpha)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    if b:
        b.inputs["Base Color"].default_value = (*col, 1); b.inputs["Roughness"].default_value = rough
        b.inputs["Metallic"].default_value = metal; b.inputs["Alpha"].default_value = alpha
    return m


def add_real_parts(listing, arm, by_id, base_dir):
    n = 0
    for p in listing:                                    # real parts, one STL per part at the zero pose, mm
        path = os.path.join(base_dir, p["file"])
        if not os.path.exists(path):
            print(f"missing part file {p['file']}"); continue
        v, f = read_stl(path)
        me = bpy.data.meshes.new(p.get("name", os.path.basename(path))); me.from_pydata(v, [], f); me.update()
        for poly in me.polygons:
            poly.use_smooth = False
        ob = bpy.data.objects.new(me.name, me)
        coll("Hardware" if p.get("hw") else "Printed").objects.link(ob)
        ob.data.materials.append(material(p.get("material", "white")))
        ob["part"] = True
        if p.get("parent"):
            parent_to_bone(ob, arm, by_id[p["parent"]])
        n += 1
    return n


def add_parts(rig, arm, base_dir, parts_json=None):
    by_id = {j["id"]: bone_name(j) for j in rig["joints"]}
    if parts_json:
        pj = json.load(open(parts_json))
        n = add_real_parts(pj["parts"], arm, by_id, os.path.dirname(os.path.abspath(parts_json)))
        print(f"real parts: {n} from {pj.get('source', parts_json)}")
        if n:
            return
    if rig.get("parts"):
        if add_real_parts(rig["parts"], arm, by_id, base_dir):
            return
    mat = material("white")
    for s in rig.get("standins", []):
        v, f = standin_mesh(s)
        me = bpy.data.meshes.new("standin_" + s["name"]); me.from_pydata(v, [], f); me.update()
        ob = bpy.data.objects.new("standin_" + s["name"], me); coll("Stand-ins").objects.link(ob)
        ob.data.materials.append(mat)
        ob.name = "standin_" + s["name"] + " (stand-in)"
        at = Vector(s["at"])
        ob.location = at
        ob["standin"] = True
        bpy.context.view_layer.update()
        if s.get("parent"):
            parent_to_bone(ob, arm, by_id[s["parent"]])


def rig_from_concept(path, servo_path):
    """Read a concept-3d .blend: joint empties named like J1_Base_yaw with custom props axis, range_deg."""
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(path))
    servo = json.load(open(servo_path)) if servo_path else {}
    empties = [o for o in bpy.data.objects if o.type == "EMPTY" and "axis" in o.keys() and "range_deg" in o.keys()]
    if not empties:
        raise SystemExit("No joint empties with 'axis' and 'range_deg' props found. Was this exported by concept-3d's export_parts.py?")
    joints = []
    for e in sorted(empties, key=lambda o: o.name):
        jid, _, nm = e.name.partition("_")
        par = e.parent.name.partition("_")[0] if e.parent in empties else None
        ax = str(e["axis"])
        world_axis = (e.matrix_world.to_3x3() @ Vector(AXES[ax])).normalized()
        best = max(AXES, key=lambda k: Vector(AXES[k]).dot(world_axis))
        j = {"id": jid, "name": nm or jid, "parent": par, "origin": list(e.matrix_world.translation),
             "axis": best, "range_deg": list(e["range_deg"])}
        if jid in servo:
            j["servo"] = servo[jid]
        joints.append(j)
    return {"name": os.path.splitext(os.path.basename(path))[0], "joints": joints, "poses": {}}, empties


def set_pose(arm, names, q, frame=None):
    for jid, deg in q.items():
        if jid not in names:
            continue
        pb = arm.pose.bones[names[jid]]
        pb.rotation_euler = (0, math.radians(deg), 0)
        if frame is not None:
            pb.keyframe_insert("rotation_euler", index=1, frame=frame)


def resolve(key, poses):
    if isinstance(key, str):
        return dict(poses[key])
    q = dict(poses[key["pose"]]) if "pose" in key else {}
    q.update({k: v for k, v in key.items() if k != "pose"})
    return q


def keyframe_poses(arm, rig):
    poses = rig.get("poses", {})
    if not poses:
        return
    arm.animation_data_create()
    act = bpy.data.actions.new("Poses"); arm.animation_data.action = act
    sc = bpy.context.scene
    names = {j["id"]: bone_name(j) for j in rig["joints"] if not j.get("mirror_of")}
    frame = 1
    for pname, q in poses.items():
        set_pose(arm, names, q, frame)
        sc.timeline_markers.new(pname, frame=frame)
        frame += 20
    sc.frame_start, sc.frame_end = 1, frame - 20
    arm["poses"] = json.dumps(poses)
    act.use_fake_user = True
    fps = sc.render.fps
    actions = rig.get("actions")
    if actions is None and all(k in poses for k in ("Bunny", "Ready", "Look")):   # old rigs: a default demo
        actions = {"Demo_hello": {"keys": [[0, "Bunny"], [5, "Ready"], [10, "Look"], [15, "Ready"], [20, "Bunny"]]}}
    for aname, spec in (actions or {}).items():
        a = bpy.data.actions.new(aname); arm.animation_data.action = a
        for t, key in spec["keys"]:
            set_pose(arm, names, resolve(key, poses), 1 + round(t * fps))
        if spec.get("why"):
            a["why"] = spec["why"]
        a.use_fake_user = True
    arm.animation_data.action = None


def preview(arm, path, rig, pose=None):
    sc = bpy.context.scene
    poses = rig.get("poses", {})
    if poses:
        names = {j["id"]: bone_name(j) for j in rig["joints"] if not j.get("mirror_of")}
        set_pose(arm, names, poses.get(pose) or next(iter(poses.values())))
    cam_d = bpy.data.cameras.new("Cam"); cam = bpy.data.objects.new("Cam", cam_d); coll("Render").objects.link(cam)
    cam.location = (520, -620, 420); cam_d.lens = 50; cam_d.clip_end = 10000
    tgt = Vector((0, 0, 190)); d = tgt - cam.location
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler(); sc.camera = cam
    sc.render.engine = "CYCLES"; sc.cycles.device = "CPU"; sc.cycles.samples = 24   # CPU: works headless, no GPU needed
    sc.render.resolution_x, sc.render.resolution_y = 800, 800
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN")); coll("Render").objects.link(sun)
    sun.rotation_euler = (math.radians(50), 0, math.radians(30)); sun.data.energy = 3
    if not sc.world:
        sc.world = bpy.data.worlds.new("World")
    sc.world.color = (0.8, 0.8, 0.8)
    sc.render.filepath = os.path.abspath(path)
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)


def main():
    a = args()
    if a.rig:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        rig = json.load(open(a.rig)); base_dir = os.path.dirname(os.path.abspath(a.rig)); empties = []
    else:
        rig, empties = rig_from_concept(a.from_concept, a.servo); base_dir = os.path.dirname(os.path.abspath(a.from_concept))
    mm_scene(a.fps)
    arm = make_armature("Rig_" + rig["name"].replace(" ", "_"), rig["joints"])
    arm["rig"] = json.dumps({k: rig[k] for k in rig if k not in ("standins", "parts")})
    if empties:                                          # concept-3d parts: move them from the empty to its bone
        names = {e.name: e.name for e in empties}
        for ob in [o for o in bpy.data.objects if o.parent in empties]:
            parent_to_bone(ob, arm, names[ob.parent.name])
        for e in empties:
            bpy.data.objects.remove(e)
    else:
        add_parts(rig, arm, base_dir, a.parts)
    keyframe_poses(arm, rig)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(a.out))
    if a.preview:
        preview(arm, a.preview, rig, a.pose)
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(a.out))
    print(f"rig saved: {a.out}  bones: {', '.join(b.name for b in arm.data.bones)}")


if __name__ == "__main__":
    main()
