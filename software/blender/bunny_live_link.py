"""Bunny Arm live link: the real arm follows the rig in Blender, through Arm Doctor.

How to use:
  1. Start Arm Doctor (ARM_DOCTOR.bat) with the arm plugged in and the 12 V on.
  2. Open the arm's rig in Blender (bunny-arm/blender/bunny_arm_vb11.blend, or a rig made by the maker-pipeline
     blender-bridge: any armature whose bones start with J1_, J2_, J3_, J4_ works).
  3. Scripting tab → Open this file → Run Script. A "Bunny Arm" tab appears in the 3D view's sidebar (press N).
  4. Start live link: Arm Doctor glides the arm upright, then the arm follows the rig as you pose it.
     Play: plays the timeline from its start and the arm follows the action (keep moves under about 30°/s).
     Stop: the arm glides back upright and holds.

Safety: Blender never talks to the servos. It sends joint angles (degrees, the same as the viewer and the Follow page)
to Arm Doctor 20 times a second, and Arm Doctor's follow loop applies the same rules as everything else: each joint
held inside its saved safe range (the panel shows when a joint was clamped), no jump over 1500 steps, the servos' own
speed and acceleration limits, a stop if frames stop coming (Blender closed or paused for 10 s), and the temperature
stop. If the Follow tab or a dance is driving the arm, Arm Doctor ignores Blender until that stops.
"""
bl_info = {"name": "Bunny Arm live link", "blender": (3, 6, 0), "category": "Animation",
           "description": "The real Bunny Arm follows the rig, through Arm Doctor"}

import json, math, urllib.request

import bpy

URL = "http://127.0.0.1:8765/api/"
RATE = 0.05                      # s between frames (20 Hz, Arm Doctor's follow rate)
S = {"on": False, "msg": "Not linked.", "clamped": "", "fails": 0}


def post(name, body, timeout=0.4):
    req = urllib.request.Request(URL + name, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def find_rig():
    ob = bpy.context.active_object
    cands = ([ob] if ob and ob.type == "ARMATURE" else []) + [o for o in bpy.data.objects if o.type == "ARMATURE"]
    for o in cands:
        names = [b.name for b in o.pose.bones]
        if all(any(n.startswith(f"J{i}_") for n in names) for i in (1, 2, 3, 4)): return o
    return None


def read_q(arm):
    q = {}
    for i in (1, 2, 3, 4):
        pb = next(b for b in arm.pose.bones if b.name.startswith(f"J{i}_"))
        q[f"q{i}"] = round(math.degrees(pb.rotation_euler[1]), 2)      # each joint turns about its bone's Y (rig convention)
    return q


def tick():
    if not S["on"]: return None
    arm = find_rig()
    if arm is None:
        S["msg"] = "No Bunny Arm rig in this file (bones J1_ to J4_)."; return RATE
    try:
        r = post("follow_frame", {"q": read_q(arm), "source": "blender"})
        S["fails"] = 0
        if r.get("busy_with"): S["msg"] = f"Waiting: the {r['busy_with']} is driving the arm. Stop it in Arm Doctor."
        elif r.get("error"): S["msg"] = "Arm Doctor: " + str(r["error"])
        elif not r.get("following"): S["msg"] = "Arm Doctor isn't following any more (stopped or parked). Press Start again."
        else: S["msg"] = "Live: the arm follows the rig."
        c = r.get("clamped") or {}
        S["clamped"] = ", ".join(f"J{k} ×{v}" for k, v in sorted(c.items()) if v)
    except Exception as e:
        S["fails"] += 1
        S["msg"] = "Can't reach Arm Doctor. Is it running?" if S["fails"] > 3 else S["msg"]
    for a in bpy.context.screen.areas if bpy.context.screen else []:
        if a.type == "VIEW_3D": a.tag_redraw()
    return RATE


class BUNNY_OT_link_start(bpy.types.Operator):
    bl_idname = "bunny.link_start"; bl_label = "Start live link"
    bl_description = "Arm Doctor glides the arm upright, then the real arm follows the rig"

    def execute(self, ctx):
        if find_rig() is None:
            self.report({"ERROR"}, "No Bunny Arm rig in this file (bones J1_ to J4_)."); return {"CANCELLED"}
        try:
            r = post("link_start", {"limit": 40}, timeout=3)
        except Exception:
            self.report({"ERROR"}, "Can't reach Arm Doctor. Start ARM_DOCTOR.bat first."); return {"CANCELLED"}
        if r.get("error"):
            self.report({"ERROR"}, "Arm Doctor: " + str(r["error"])); return {"CANCELLED"}
        S["on"] = True; S["msg"] = "Starting: the arm glides upright first…"
        if not bpy.app.timers.is_registered(tick): bpy.app.timers.register(tick, first_interval=0.5)
        return {"FINISHED"}


class BUNNY_OT_link_play(bpy.types.Operator):
    bl_idname = "bunny.link_play"; bl_label = "Play on the arm"
    bl_description = "Play the timeline from its start; the arm follows the action"

    def execute(self, ctx):
        if not S["on"]: bpy.ops.bunny.link_start()
        sc = ctx.scene; sc.frame_set(sc.frame_start)
        if not ctx.screen.is_animation_playing: bpy.ops.screen.animation_play()
        return {"FINISHED"}


class BUNNY_OT_link_stop(bpy.types.Operator):
    bl_idname = "bunny.link_stop"; bl_label = "Stop"
    bl_description = "Stop following: the arm glides back upright and holds"

    def execute(self, ctx):
        S["on"] = False; S["msg"] = "Stopped: the arm glides upright and holds."
        if ctx.screen.is_animation_playing: bpy.ops.screen.animation_cancel(restore_frame=False)
        try: post("follow_stop", {}, timeout=2)
        except Exception: pass
        return {"FINISHED"}


class BUNNY_PT_link(bpy.types.Panel):
    bl_space_type = "VIEW_3D"; bl_region_type = "UI"; bl_category = "Bunny Arm"; bl_label = "Live link"

    def draw(self, ctx):
        col = self.layout.column(align=True)
        if S["on"]:
            col.operator("bunny.link_play", icon="PLAY"); col.operator("bunny.link_stop", icon="PAUSE")
        else:
            col.operator("bunny.link_start", icon="LINKED"); col.operator("bunny.link_play", icon="PLAY")
        col.separator(); col.label(text=S["msg"])
        if S["clamped"]: col.label(text="Held at the safe range: " + S["clamped"], icon="ERROR")


CLASSES = (BUNNY_OT_link_start, BUNNY_OT_link_play, BUNNY_OT_link_stop, BUNNY_PT_link)


def register():
    for c in CLASSES:
        try: bpy.utils.register_class(c)
        except ValueError: bpy.utils.unregister_class(c); bpy.utils.register_class(c)


def unregister():
    S["on"] = False
    for c in reversed(CLASSES):
        try: bpy.utils.unregister_class(c)
        except Exception: pass


if __name__ == "__main__":
    register()
