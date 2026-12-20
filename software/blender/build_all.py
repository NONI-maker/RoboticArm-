"""Build the Bunny Arm rig in Blender from the repo: real parts, bones held to the safe ranges, the bridge inside.

  1. rig_base.json (joint positions and axes, poses, actions) + software/safety_limits.py (every safe range, direction
     and speed: the numbers Arm Doctor uses) + the head's saved range if Arm Doctor has seen it -> rig.json
  2. every printed part, servo, horn and screw out of hardware/viewer/vb11.html, in place at the zero pose
  3. hardware/blender/bunny_arm_rig.blend: one bone per joint with its rotation limit = the safe range, the parts on
     their bones, the poses (the arm's own from Arm Doctor, plus the model's) and the actions, and bunny_bridge.py
     inside (press Allow Execution when you open it, and the Bunny Arm panel appears)

Run from the repo folder (Blender 4.2 or newer):
  blender -b -P software/blender/build_all.py
  blender -b -P software/blender/build_all.py -- --preview hardware/blender/rig_preview.png --pose Bunny
or with the bpy package:  python software/blender/build_all.py
Run it again after you redo Calibrate / Safe range in Arm Doctor, or press Update limits in the panel instead.
"""
import argparse, ast, json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(REPO, "software"))
import safety_limits            # noqa: E402
import bunny_bridge             # noqa: E402
import build_rig                # noqa: E402
import bpy                      # noqa: E402


def args():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser()
    p.add_argument("--out", default=os.path.join(REPO, "hardware", "blender", "bunny_arm_rig.blend"))
    p.add_argument("--preview", help="also render a preview PNG")
    p.add_argument("--pose", default="Bunny")
    p.add_argument("--no-arm-doctor", action="store_true", help="don't ask a running Arm Doctor for the head's saved range")
    return p.parse_args(a)


def arm_doctor_poses():
    """BUILTIN_POSES from arm_doctor.py (read, not imported: it needs the servo SDK) + any taught in software/poses.json."""
    src = open(os.path.join(REPO, "software", "arm_doctor.py"), encoding="utf8").read()
    i = src.index("BUILTIN_POSES = "); j = src.index("\n}\n", i) + 2
    poses = ast.literal_eval(src[i + len("BUILTIN_POSES = "):j])
    try:
        for k, v in json.load(open(os.path.join(REPO, "software", "poses.json"))).items():
            if isinstance(v, dict) and isinstance(v.get("q"), dict): poses[k] = v["q"]
    except Exception:
        pass
    return poses


def compose_rig(use_arm_doctor=True):
    rig = json.load(open(os.path.join(HERE, "rig_base.json")))
    lim = None
    if use_arm_doctor:
        try: lim = bunny_bridge.api(bunny_bridge.URL_DEFAULT, "limits", {"ask_head": True}, timeout=3)
        except Exception: lim = None
    lim = lim or safety_limits.summary()
    bunny_bridge.limits_into_rig(rig, lim)
    for name, q in arm_doctor_poses().items():              # the arm's own poses win over the model's of the same name
        key = name.title()
        old = rig["poses"].get(key, {})
        rig["poses"][key] = {**{"J5": 0, "J6": 0}, **{k: v for k, v in old.items() if k in ("J5", "J6")},
                             **{f"J{k[1]}": float(v) for k, v in q.items() if k in ("q1", "q2", "q3", "q4")}}
    return rig, lim


def embed_bridge():
    t = bpy.data.texts.get("bunny_bridge.py") or bpy.data.texts.new("bunny_bridge.py")
    t.clear(); t.write(open(os.path.join(HERE, "bunny_bridge.py"), encoding="utf8").read())
    t.use_module = True                                     # runs when the file opens (after Allow Execution)


def main():
    a = args()
    rig, lim = compose_rig(not a.no_arm_doctor)
    work = tempfile.mkdtemp(prefix="bunny_rig_")
    rig_path = os.path.join(work, "rig.json"); json.dump(rig, open(rig_path, "w"), indent=1)
    parts = os.path.join(work, "parts")
    import viewer_to_parts
    keep = sys.argv; sys.argv = ["viewer_to_parts.py", "--rig", rig_path, "--repo", REPO, "--out", parts]
    try: viewer_to_parts.main()
    finally: sys.argv = keep
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_rig.mm_scene(30)
    arm = build_rig.make_armature("Rig_Bunny_Arm_Vb11", rig["joints"])
    arm["rig"] = json.dumps({k: rig[k] for k in rig if k not in ("standins", "parts")})
    build_rig.add_parts(rig, arm, HERE, os.path.join(parts, "parts.json"))
    build_rig.keyframe_poses(arm, rig)
    embed_bridge()
    bpy.context.scene["bunny_note"] = ("Bone limits = the arm's safe ranges (software/safety_limits.py). "
                                       "Press Update limits in the Bunny Arm panel after changing them in Arm Doctor.")
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(a.out), compress=True)
    if a.preview:
        build_rig.preview(arm, a.preview, rig, a.pose)
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(a.out), compress=True)
    print("limits:", {j["id"]: j["range_deg"] for j in rig["joints"] if "range_deg" in j})
    print(f"saved {a.out}")


if __name__ == "__main__":
    main()
