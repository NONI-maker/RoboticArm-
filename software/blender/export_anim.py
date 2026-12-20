"""Turn one action on the Bunny Arm rig into a recording, without Arm Doctor running (the panel's Send does the same live).

  blender -b hardware/blender/bunny_arm_rig.blend -P software/blender/export_anim.py -- --action Demo_hello --out software/recordings/Demo_hello
  python software/blender/export_anim.py --blend hardware/blender/bunny_arm_rig.blend --action Demo_hello --out ...

Writes <out>.csv (t,J1..J4 in servo steps, what Arm Doctor plays), <out>.head.csv (t,ROLL,EARS, played with it),
<out>.deg.json and <out>.report.md. The same check as the panel's: every value inside the safe range (from the rig,
built from software/safety_limits.py), slowed to the servos' safe speed and acceleration, no jump over 1500 steps,
into Fold only through Bunny. With a problem no CSV is written and it exits 1.
"""
import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy                # noqa: E402
import bunny_bridge as bb  # noqa: E402


def main():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser()
    p.add_argument("--blend"); p.add_argument("--action", required=True); p.add_argument("--out", required=True)
    p.add_argument("--no-fit", action="store_true", help="keep the keyed speed (only clamp to the range)")
    a = p.parse_args(a)
    if a.blend: bpy.ops.wm.open_mainfile(filepath=os.path.abspath(a.blend))
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE" and "rig" in o.keys()), None)
    if arm is None: raise SystemExit("No Bunny Arm rig here. Build it with build_all.py.")
    rig = json.loads(arm["rig"])
    act = bpy.data.actions.get(a.action)
    if act is None: raise SystemExit(f"No action '{a.action}'. Here: {', '.join(x.name for x in bpy.data.actions)}")
    arm.animation_data_create(); arm.animation_data.action = act
    bpy.context.view_layer.objects.active = arm
    _, samples = bb.sample_action(arm, rig["servo"]["rate_hz"])
    res = bb.check_motion(samples, rig, fit=not a.no_fit)
    ok = bb.write_outputs(a.out, a.action, res, rig)
    print("\n".join(bb.report_lines(a.action, res, rig)))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
