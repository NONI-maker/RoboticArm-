"""Bunny Arm bridge for Blender: the rig, held to the arm's safe ranges, and a link to the real arm through Arm Doctor.

Panel "Bunny Arm" in the 3D view's sidebar (press N):
  Limits      every joint's safe range, read from Arm Doctor (software/safety_limits.py, the file Arm Doctor itself
              uses, plus the range saved on the head). "Update limits" writes them into the bones' rotation limits,
              so the rig can't be posed where the arm isn't allowed to go.
  Poses       the arm's poses from Arm Doctor (yours included): put the rig in one, or save the rig's pose as one.
  Live link   the real arm follows the rig (20 frames a second through Arm Doctor's follow loop, the same safety as
              everything else). "Head too" also sends J5 roll and the ears to the head (at most 5 lines a second).
  Action      Check: flags every stretch the servos can't follow (too fast, or a turn sharper than they can make),
              as red markers on the timeline and a report in the Text editor. Send to Arm Doctor: the action becomes a
              recording (J1-J4 + a head file) that the Poses tab's Animations list plays.

How to get it: open hardware/blender/bunny_arm_rig.blend and press "Allow Execution" on Blender's bar (the bridge
is inside the file), or Edit > Preferences > Add-ons > Install from Disk > this file. docs/blender.md has the steps.

Blender never talks to the servos. Arm Doctor checks everything again: safe range, jumps, speed, one driver at a time.
The functions above the "Blender" line need no Blender: export_anim.py and the tests use them too.
"""
bl_info = {"name": "Bunny Arm bridge", "author": "NONI-maker", "version": (1, 0, 0), "blender": (4, 2, 0),
           "location": "3D View > Sidebar (N) > Bunny Arm", "category": "Animation",
           "description": "Bunny Arm rig held to the servos' safe ranges; live link and recordings through Arm Doctor"}

import json, math, os, urllib.request

BUS = ("J1", "J2", "J3", "J4")
HEAD = ("J5", "J6")
URL_DEFAULT = "http://127.0.0.1:8765/api/"


# ============================================================ limits (no Blender needed)
def limits_into_rig(rig, S):
    """Fill a rig dict's ranges, servo data and speeds from safety_limits.summary() (or Arm Doctor's /api/limits)."""
    rig["servo"] = {"steps_per_turn": S["steps_per_turn"], "max_jump_steps": S["max_jump_steps"], "rate_hz": S["rate_hz"]}
    for j in rig["joints"]:
        jid = j["id"]
        if jid in BUS:
            js = S["joints"][jid[1:]]
            j["range_deg"] = [float(js["deg"][0]), float(js["deg"][1])]
            j["servo"] = {"bus_id": int(jid[1:]), "zero_steps": js["zero_steps"], "sign": js["sign"],
                          "min_steps": js["steps"][0], "max_steps": js["steps"][1]}
            j["max_deg_s"], j["max_deg_s2"] = js["max_deg_s"], js["max_deg_s2"]
        elif jid == "J5":
            j["range_deg"] = [float(x) for x in S["head"]["roll"]]; j["max_deg_s"] = S["head_speed"]["roll"]
        elif jid in ("J6", "J6i"):
            j["range_deg"] = [float(x) for x in S["head"]["ears"]]; j["max_deg_s"] = S["head_speed"]["ears"]
    rig["safety"] = {"from": S.get("source", "software/safety_limits.py"), "head_saved": bool(S.get("head_saved"))}
    return rig


# ============================================================ motion check (no Blender needed)
def _servo_track(target, rate, vmax, amax):
    """What a servo held to vmax (deg/s) and amax (deg/s²) does when it chases these goals, one per sample."""
    dt = 1.0 / rate; y = [target[0]]; v = 0.0
    for x in target[1:]:
        err = x - y[-1]
        want = math.copysign(min(vmax, math.sqrt(2 * amax * abs(err)), abs(err) * rate), err)
        v += max(-amax * dt, min(amax * dt, want - v))
        y.append(y[-1] + v * dt)
    return y


def check_motion(samples, rig, fit=True):
    """samples: [(t, {"J1": deg, ...}), ...] at the rig's rate, raw from the action (before any limit).
    Returns rows in degrees (clamped, and slowed to what the servos can do when fit), servo steps, head rows,
    stretches that are too fast or too sharp, problems (no recording is written) and notes."""
    rate = rig["servo"]["rate_hz"]; spt = rig["servo"]["steps_per_turn"]; max_jump = rig["servo"]["max_jump_steps"]
    joints = [j for j in rig["joints"] if not j.get("mirror_of") and "range_deg" in j]
    n = len(samples)
    clamped = {j["id"]: 0 for j in joints}
    raw = {j["id"]: [s[1].get(j["id"], 0.0) for s in samples] for j in joints}
    deg = {}
    for j in joints:
        lo, hi = j["range_deg"]; out = []
        for d in raw[j["id"]]:
            c = min(max(d, lo), hi)
            if abs(c - d) > 0.05: clamped[j["id"]] += 1
            out.append(c)
        deg[j["id"]] = out
    # too fast / too sharp, on what the arm would be asked (after the range clamp)
    flags = []
    for j in joints:
        vmax, amax = j.get("max_deg_s"), j.get("max_deg_s2")
        d = deg[j["id"]]
        v = [0.0] + [(d[k] - d[k - 1]) * rate for k in range(1, n)]
        a = [0.0] + [(v[k] - v[k - 1]) * rate for k in range(1, n)]
        for kind, vals, cap in (("fast", v, vmax), ("sharp", a, amax)):
            if not cap: continue
            seg = None
            for k in range(n):
                over = abs(vals[k]) > cap * (1.03 if kind == "fast" else 1.5)
                if over and seg is None: seg = [k, k, abs(vals[k])]
                elif over: seg[1] = k; seg[2] = max(seg[2], abs(vals[k]))
                elif seg is not None:
                    flags.append({"joint": j["id"], "kind": kind, "t0": samples[seg[0]][0], "t1": samples[seg[1]][0],
                                  "peak": round(seg[2], 1), "cap": cap}); seg = None
            if seg is not None:
                flags.append({"joint": j["id"], "kind": kind, "t0": samples[seg[0]][0], "t1": samples[seg[1]][0],
                              "peak": round(seg[2], 1), "cap": cap})
    lag = {}
    times = [s[0] for s in samples]
    if fit and n:
        extra = int(10 * rate)                          # room for the arm to catch up after the last key
        tracks = {}
        for j in joints:
            d = deg[j["id"]] + [deg[j["id"]][-1]] * extra
            tracks[j["id"]] = _servo_track(d, rate, j["max_deg_s"], j.get("max_deg_s2") or 1e9) if j.get("max_deg_s") else d
            lag[j["id"]] = max(abs(a - b) for a, b in zip(tracks[j["id"]], d))
        end = n
        while end < n + extra and any(abs(tracks[jid][end - 1] - deg[jid][-1]) > 0.3 for jid in tracks): end += 1
        deg = {jid: tr[:end] for jid, tr in tracks.items()}
        times = times + [times[-1] + (k + 1) / rate for k in range(end - n)]
        if end > n: notes_tail = [f"The arm needs {(end - n) / rate:.1f} s after the last key to get there; the recording runs that much longer."]
        else: notes_tail = []
        n = end
    else:
        notes_tail = []
    rows_deg = [{"t": round(times[k], 3), **{jid: round(deg[jid][k], 2) for jid in deg}} for k in range(n)]
    bus = [j for j in joints if "servo" in j]
    steps, problems = [], []
    for j in bus:
        if j["servo"].get("sign") not in (1, -1):
            problems.append(f"{j['id']}'s direction isn't checked yet (Arm Doctor > Follow tab > direction check).")
    if not problems:
        for k in range(n):
            row = [rows_deg[k]["t"]]
            for j in bus:
                s = j["servo"]
                st = s["zero_steps"] + s["sign"] * rows_deg[k][j["id"]] * spt / 360.0
                row.append(int(round(min(max(st, s["min_steps"]), s["max_steps"]))))
            steps.append(row)
        for k in range(1, len(steps)):
            for c, j in enumerate(bus, start=1):
                if abs(steps[k][c] - steps[k - 1][c]) > max_jump:
                    problems.append(f"{j['id']} jumps {abs(steps[k][c] - steps[k - 1][c])} steps at {steps[k][0]} s.")
    head = [j for j in joints if "head" in j]
    head_rows = [[r["t"]] + [round(j["head"].get("sign", 1) * (r[j["id"]] - j["head"].get("offset_deg", 0)), 1) for j in head]
                 for r in rows_deg] if head else []
    poses = rig.get("poses", {})
    near = lambda r, p, tol: all(abs(r[jid] - v) <= tol for jid, v in p.items() if jid in r and jid in BUS)
    for w in rig.get("waypoints", []):
        tgt, via = poses.get(w["into"]), poses.get(w["via"])
        if not tgt or not via: continue
        for k, r in enumerate(rows_deg):
            if k and near(r, tgt, 3):
                if not any(near(b, via, 6) for b in rows_deg[max(0, k - int(4 * rate)):k]):
                    problems.append(f"reaches {w['into']} at {r['t']} s without passing {w['via']} first.")
                break
    notes = [f"{jid} held at its safe range in {c} of {n} samples." for jid, c in clamped.items() if c]
    notes += [f"{jid} trails the action by up to {v:.1f}° (the servos' safe speed); the recording holds what the arm really does."
              for jid, v in lag.items() if v >= 1.0] + notes_tail
    return {"rows_deg": rows_deg, "steps": steps, "head_cols": [j["head"]["command"] for j in head], "head_rows": head_rows,
            "flags": flags, "problems": problems, "notes": notes, "clamped": clamped, "lag": lag, "rate": rate,
            "bus": [j["id"] for j in bus]}


def flag_text(f):
    if f["kind"] == "fast":
        return (f"{f['joint']} {f['t0']:.2f}-{f['t1']:.2f} s: {f['peak']:.0f}°/s, the servos do {f['cap']:.0f}°/s "
                f"safely. The arm will lag here: spread these keys out.")
    return (f"{f['joint']} {f['t0']:.2f}-{f['t1']:.2f} s: turns around at {f['peak']:.0f}°/s², the servos manage "
            f"about {f['cap']:.0f}. The arm rounds this off: ease the keys in and out.")


def report_lines(name, res, rig):
    n = len(res["rows_deg"]); dur = res["rows_deg"][-1]["t"] if n else 0
    out = [f"# {name} ({rig.get('name', 'rig')})", "", f"- {n} samples at {res['rate']} Hz, {dur:.2f} s.",
           f"- Limits from {rig.get('safety', {}).get('from', 'the rig')}" +
           ("" if rig.get("safety", {}).get("head_saved") else " (head: the firmware's default range; save yours on the head)") + "."]
    out += [f"- Problem: {p}" for p in res["problems"][:20]]
    out += [f"- {flag_text(f)}" for f in res["flags"][:40]]
    out += [f"- {x}" for x in res["notes"]]
    if not res["problems"] and not res["flags"] and not any(res["clamped"].values()):
        out.append("- Every joint stays inside its safe range and speed.")
    elif not res["problems"] and not res["flags"]:
        out.append("- Speeds are fine; the joints above are held at the edge of their safe range where the keys go past it.")
    return out


def write_outputs(base, name, res, rig):
    """<base>.csv (Arm Doctor recording), .head.csv, .deg.json, .report.md. Returns True if the CSV was written."""
    import csv
    os.makedirs(os.path.dirname(os.path.abspath(base)) or ".", exist_ok=True)
    json.dump({"rig": rig.get("name"), "action": name, "rate_hz": res["rate"], "units": "degrees, 0 = upright",
               "frames": res["rows_deg"]}, open(base + ".deg.json", "w"), indent=0)
    ok = not res["problems"]
    if ok:
        with open(base + ".csv", "w", newline="") as f:
            w = csv.writer(f); w.writerow(["t"] + res["bus"]); w.writerows(res["steps"])
        if res["head_rows"]:
            with open(base + ".head.csv", "w", newline="") as f:
                w = csv.writer(f); w.writerow(["t"] + res["head_cols"]); w.writerows(res["head_rows"])
    open(base + ".report.md", "w").write("\n".join(report_lines(name, res, rig)) + "\n")
    return ok


def api(url, name, body=None, timeout=1.0):
    req = urllib.request.Request(url + name, data=json.dumps(body or {}).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout) as r:   # no system proxy for 127.0.0.1
        return json.loads(r.read() or b"{}")


# ============================================================ Blender
try:
    import bpy
except ImportError:          # used outside Blender (export_anim.py's helpers, tests)
    bpy = None

if bpy is not None:
    S = {"on": False, "msg": "Not linked.", "clamped": "", "fails": 0, "head": {}, "head_t": 0.0, "poses": {}, "limits_msg": ""}

    def url(ctx=None):
        sc = (ctx or bpy.context).scene
        u = getattr(sc, "bunny_url", "") or URL_DEFAULT
        return u if u.endswith("/") else u + "/"

    def find_rig():
        ob = bpy.context.active_object
        cands = ([ob] if ob and ob.type == "ARMATURE" else []) + [o for o in bpy.data.objects if o.type == "ARMATURE"]
        for o in cands:
            names = [b.name for b in o.pose.bones]
            if all(any(n.startswith(f"{j}_") for n in names) for j in BUS): return o
        return None

    def bone(arm, jid):
        return next((b for b in arm.pose.bones if b.name.startswith(jid + "_")), None)

    def rig_dict(arm):
        try: return json.loads(arm["rig"])
        except Exception: return None

    def apply_limits(arm, rig):
        """Every bone's rotation limit = its joint's safe range (the rig keeps a copy for the check and export)."""
        for j in rig["joints"]:
            pb = bone(arm, j["id"])
            if pb is None or "range_deg" not in j: continue
            lo, hi = j["range_deg"]
            c = next((c for c in pb.constraints if c.type == "LIMIT_ROTATION"), None)
            if c is None and not j.get("mirror_of"):
                c = pb.constraints.new("LIMIT_ROTATION"); c.owner_space = "LOCAL"
            if c is not None:
                c.use_limit_y = True; c.min_y = math.radians(lo); c.max_y = math.radians(hi); c.use_transform_limit = True
            pb["range_deg"] = [float(lo), float(hi)]
        arm["rig"] = json.dumps(rig)

    def sample_action(arm, rate):
        sc = bpy.context.scene
        act = arm.animation_data.action if arm.animation_data else None
        if act is None: return None, []
        f0, f1 = (int(x) for x in act.frame_range)
        fps = sc.render.fps / sc.render.fps_base
        n = int(round((f1 - f0) / fps * rate)) + 1
        keep = sc.frame_current; out = []
        for k in range(n):
            t = k / rate; fr = f0 + t * fps
            sc.frame_set(int(math.floor(fr)), subframe=fr - math.floor(fr))
            out.append((t, {j: math.degrees(bone(arm, j).rotation_euler[1]) for j in BUS + HEAD if bone(arm, j)}))
        sc.frame_set(keep)
        return act, out

    def redraw():
        for w in bpy.context.window_manager.windows:
            for a in w.screen.areas:
                if a.type in ("VIEW_3D", "DOPESHEET_EDITOR", "TIMELINE", "GRAPH_EDITOR"): a.tag_redraw()

    # ---------------------------------------------------------------- live link
    def tick():
        if not S["on"]: return None
        arm = find_rig()
        if arm is None:
            S["msg"] = "No Bunny Arm rig in this file (bones J1_ to J4_)."; return 0.05
        q = {f"q{j[1]}": round(math.degrees(bone(arm, j).rotation_euler[1]), 2) for j in BUS}
        u = url()
        try:
            r = api(u, "follow_frame", {"q": q, "source": "blender"}, timeout=0.4)
            S["fails"] = 0
            if r.get("busy_with"): S["msg"] = f"Waiting: the {r['busy_with']} is driving the arm. Stop it in Arm Doctor."
            elif r.get("error"): S["msg"] = "Arm Doctor: " + str(r["error"])
            elif not r.get("following"): S["msg"] = "Arm Doctor isn't following any more. Press Start again."
            else: S["msg"] = "Live: the arm follows the rig."
            c = r.get("clamped") or {}
            S["clamped"] = ", ".join(f"J{k} ×{v}" for k, v in sorted(c.items()) if v)
        except Exception:
            S["fails"] += 1
            if S["fails"] > 3: S["msg"] = "Can't reach Arm Doctor. Is it running?"
        sc = bpy.context.scene
        if getattr(sc, "bunny_head_live", False):
            import time
            now = time.time()
            if now - S["head_t"] >= 0.2:                     # the head: at most 5 lines a second, only on a change
                S["head_t"] = now
                for jid, cmd in (("J5", "ROLL"), ("J6", "EARS")):
                    pb = bone(arm, jid)
                    if pb is None: continue
                    v = round(math.degrees(pb.rotation_euler[1]))
                    if abs(v - S["head"].get(cmd, 1e9)) >= 2:
                        try: api(u, "head_send", {"line": f"{cmd} {v}"}, timeout=0.4); S["head"][cmd] = v
                        except Exception: pass
        redraw()
        return 0.05

    class BUNNY_OT_link_start(bpy.types.Operator):
        bl_idname = "bunny.link_start"; bl_label = "Start live link"
        bl_description = "Arm Doctor glides the arm upright, then the real arm follows the rig"

        def execute(self, ctx):
            if find_rig() is None:
                self.report({"ERROR"}, "No Bunny Arm rig in this file (bones J1_ to J4_)."); return {"CANCELLED"}
            try: r = api(url(ctx), "link_start", {"limit": 40}, timeout=3)
            except Exception:
                self.report({"ERROR"}, "Can't reach Arm Doctor. Start ARM_DOCTOR.bat first."); return {"CANCELLED"}
            if r.get("error"):
                self.report({"ERROR"}, "Arm Doctor: " + str(r["error"])); return {"CANCELLED"}
            S.update(on=True, msg="Starting: the arm glides upright first…", head={})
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
            if ctx.screen and ctx.screen.is_animation_playing: bpy.ops.screen.animation_cancel(restore_frame=False)
            try: api(url(ctx), "follow_stop", {}, timeout=2)
            except Exception: pass
            return {"FINISHED"}

    # ---------------------------------------------------------------- limits
    class BUNNY_OT_update_limits(bpy.types.Operator):
        bl_idname = "bunny.update_limits"; bl_label = "Update limits"
        bl_description = "Read every safe range from Arm Doctor (the same file it uses) and the head, and put them on the bones"

        def execute(self, ctx):
            arm = find_rig(); rig = rig_dict(arm) if arm else None
            if rig is None:
                self.report({"ERROR"}, "No Bunny Arm rig built by build_all.py in this file."); return {"CANCELLED"}
            try:
                lim = api(url(ctx), "limits", {"ask_head": True}, timeout=4); src = "Arm Doctor"
            except Exception:
                lim = None
            if lim is None:
                repo = bpy.path.abspath(getattr(ctx.scene, "bunny_repo", "") or "")
                path = os.path.join(repo, "software", "safety_limits.py")
                if not os.path.exists(path):
                    self.report({"ERROR"}, "Arm Doctor isn't running and the repo folder isn't set (Limits > Repo)."); return {"CANCELLED"}
                import importlib.util
                spec = importlib.util.spec_from_file_location("safety_limits", path)
                m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
                lim = m.summary(); src = "the repo (Arm Doctor not running)"
            apply_limits(arm, limits_into_rig(rig, lim))
            S["limits_msg"] = f"Updated from {src}" + ("" if lim.get("head_saved") else "; head: default range")
            self.report({"INFO"}, S["limits_msg"]); redraw()
            return {"FINISHED"}

    # ---------------------------------------------------------------- poses
    def pose_items(self, ctx):
        arm = find_rig(); rig = rig_dict(arm) if arm else None
        names = list(S["poses"].keys()) or list((rig or {}).get("poses", {}).keys())
        return [(n, n.title(), "") for n in names] or [("none", "No poses", "")]

    class BUNNY_OT_poses_load(bpy.types.Operator):
        bl_idname = "bunny.poses_load"; bl_label = "Get poses from Arm Doctor"
        bl_description = "The arm's poses, the ones you taught included"

        def execute(self, ctx):
            try: S["poses"] = {k: v["q"] for k, v in api(url(ctx), "poses", {}, timeout=2)["poses"].items()}
            except Exception:
                self.report({"ERROR"}, "Can't reach Arm Doctor. The rig's own poses are listed instead."); return {"CANCELLED"}
            return {"FINISHED"}

    class BUNNY_OT_pose_set(bpy.types.Operator):
        bl_idname = "bunny.pose_set"; bl_label = "Pose the rig"
        bl_description = "Put the rig in this pose (and key it on this frame if Auto Keying is on)"

        def execute(self, ctx):
            arm = find_rig(); name = ctx.scene.bunny_pose
            if arm is None or name == "none": return {"CANCELLED"}
            if name in S["poses"]:
                q = {f"J{k[1]}": v for k, v in S["poses"][name].items() if k[1:] in "1234"}
            else:
                q = dict(rig_dict(arm).get("poses", {}).get(name, {}))
            for jid, d in q.items():
                pb = bone(arm, jid)
                if pb is None: continue
                pb.rotation_euler = (0, math.radians(d), 0)
                if ctx.scene.tool_settings.use_keyframe_insert_auto: pb.keyframe_insert("rotation_euler", index=1)
            return {"FINISHED"}

    class BUNNY_OT_pose_save(bpy.types.Operator):
        bl_idname = "bunny.pose_save"; bl_label = "Save rig pose to Arm Doctor"
        bl_description = "Save J1-J4 as a pose in Arm Doctor (refused if it's outside the safe range; Undo there puts the old one back)"

        def execute(self, ctx):
            arm = find_rig(); name = ctx.scene.bunny_pose_name.strip()
            if arm is None or not name:
                self.report({"ERROR"}, "Type a pose name first."); return {"CANCELLED"}
            q = {f"q{j[1]}": round(math.degrees(bone(arm, j).rotation_euler[1]), 1) for j in BUS}
            try: r = api(url(ctx), "pose_save", {"name": name, "q": q}, timeout=3)
            except Exception:
                self.report({"ERROR"}, "Can't reach Arm Doctor."); return {"CANCELLED"}
            if r.get("error"):
                self.report({"ERROR"}, str(r["error"])); return {"CANCELLED"}
            S["poses"] = {k: v["q"] for k, v in r.get("poses", {}).items()}
            self.report({"INFO"}, f"Saved pose '{name}' in Arm Doctor."); return {"FINISHED"}

    # ---------------------------------------------------------------- action: check and send
    def run_check(ctx):
        arm = find_rig(); rig = rig_dict(arm) if arm else None
        if rig is None: return None, None, "No Bunny Arm rig built by build_all.py in this file."
        act, samples = sample_action(arm, rig["servo"]["rate_hz"])
        if act is None: return None, None, "The rig has no action. Pick one in the Action editor."
        res = check_motion(samples, rig, fit=ctx.scene.bunny_fit)
        sc = ctx.scene; fps = sc.render.fps / sc.render.fps_base; f0 = act.frame_range[0]
        for m in [m for m in sc.timeline_markers if m.name.startswith("! ")]: sc.timeline_markers.remove(m)
        for f in res["flags"][:60]:
            sc.timeline_markers.new(f"! {f['joint']} {'fast' if f['kind'] == 'fast' else 'sharp'}", frame=int(round(f0 + f["t0"] * fps)))
        txt = bpy.data.texts.get("Bunny check") or bpy.data.texts.new("Bunny check")
        txt.clear(); txt.write("\n".join(report_lines(act.name, res, rig)) + "\n")
        return act, res, None

    class BUNNY_OT_check(bpy.types.Operator):
        bl_idname = "bunny.check"; bl_label = "Check action"
        bl_description = "Flag every stretch the servos can't follow: red markers on the timeline, details in the Text editor (Bunny check)"

        def execute(self, ctx):
            act, res, err = run_check(ctx)
            if err: self.report({"ERROR"}, err); return {"CANCELLED"}
            bad = len(res["flags"]) + len(res["problems"])
            self.report({"WARNING" if bad else "INFO"},
                        f"{act.name}: {bad} spot(s) to look at (markers, Text > Bunny check)" if bad else f"{act.name}: all inside the safe range and speed")
            return {"FINISHED"}

    class BUNNY_OT_send(bpy.types.Operator):
        bl_idname = "bunny.send"; bl_label = "Send to Arm Doctor"
        bl_description = "Save the action as a recording in Arm Doctor (Poses tab > Animations plays it, head included)"

        def execute(self, ctx):
            act, res, err = run_check(ctx)
            if err: self.report({"ERROR"}, err); return {"CANCELLED"}
            if res["problems"]:
                self.report({"ERROR"}, "Not sent: " + res["problems"][0]); return {"CANCELLED"}
            name = "".join(c for c in act.name if c.isalnum() or c in "-_") or "blender_action"
            try:
                r = api(url(ctx), "recording_save", {"name": name, "rows": res["steps"], "head": res["head_rows"]}, timeout=5)
            except Exception:
                self.report({"ERROR"}, "Can't reach Arm Doctor. Start ARM_DOCTOR.bat first."); return {"CANCELLED"}
            if r.get("error"): self.report({"ERROR"}, "Arm Doctor: " + str(r["error"])); return {"CANCELLED"}
            self.report({"INFO"}, f"Sent: {r.get('saved')} ({r.get('seconds', 0):.1f} s). Play it in Arm Doctor > Poses > Animations.")
            return {"FINISHED"}

    # ---------------------------------------------------------------- panel
    class BUNNY_PT_main(bpy.types.Panel):
        bl_space_type = "VIEW_3D"; bl_region_type = "UI"; bl_category = "Bunny Arm"; bl_label = "Bunny Arm"

        def draw(self, ctx):
            L = self.layout; sc = ctx.scene; arm = find_rig(); rig = rig_dict(arm) if arm else None
            b = L.box(); b.label(text="Safe limits", icon="LOCKED")
            if rig:
                for j in rig["joints"]:
                    if j.get("mirror_of") or "range_deg" not in j: continue
                    lo, hi = j["range_deg"]
                    b.label(text=f"{j['id']} {j['name'].replace('_', ' ')}: {lo:.0f}° to {hi:.0f}°" +
                                 (f", {j['max_deg_s']:.0f}°/s" if j.get("max_deg_s") else ""))
                if not rig.get("safety", {}).get("head_saved"): b.label(text="Head: default range until saved on the head")
            b.operator("bunny.update_limits", icon="FILE_REFRESH")
            if S["limits_msg"]: b.label(text=S["limits_msg"])
            b.prop(sc, "bunny_repo"); b.prop(sc, "bunny_url")
            b = L.box(); b.label(text="Poses", icon="ARMATURE_DATA")
            b.operator("bunny.poses_load"); b.prop(sc, "bunny_pose", text=""); b.operator("bunny.pose_set")
            r = b.row(align=True); r.prop(sc, "bunny_pose_name", text=""); r.operator("bunny.pose_save", text="Save")
            b = L.box(); b.label(text="Live link", icon="LINKED")
            col = b.column(align=True)
            if S["on"]:
                col.operator("bunny.link_play", icon="PLAY"); col.operator("bunny.link_stop", icon="PAUSE")
            else:
                col.operator("bunny.link_start", icon="LINKED"); col.operator("bunny.link_play", icon="PLAY")
            b.prop(sc, "bunny_head_live")
            b.label(text=S["msg"])
            if S["clamped"]: b.label(text="Held at the safe range: " + S["clamped"], icon="ERROR")
            b = L.box(); b.label(text="Action", icon="ACTION")
            if arm and arm.animation_data: b.template_ID(arm.animation_data, "action")
            b.prop(sc, "bunny_fit"); b.operator("bunny.check", icon="VIEWZOOM"); b.operator("bunny.send", icon="EXPORT")

    CLASSES = (BUNNY_OT_link_start, BUNNY_OT_link_play, BUNNY_OT_link_stop, BUNNY_OT_update_limits, BUNNY_OT_poses_load,
               BUNNY_OT_pose_set, BUNNY_OT_pose_save, BUNNY_OT_check, BUNNY_OT_send, BUNNY_PT_main)

    PROPS = {
        "bunny_url": lambda: bpy.props.StringProperty(name="Arm Doctor", default=URL_DEFAULT),
        "bunny_repo": lambda: bpy.props.StringProperty(name="Repo", subtype="DIR_PATH", default="//../../",
                                                       description="The RoboticArm- folder (used when Arm Doctor isn't running)"),
        "bunny_fit": lambda: bpy.props.BoolProperty(name="Slow to what the servos can do", default=True,
                                                    description="The recording follows the action as fast as the servos safely can, never faster"),
        "bunny_head_live": lambda: bpy.props.BoolProperty(name="Head too (roll, ears)", default=False),
        "bunny_pose": lambda: bpy.props.EnumProperty(name="Pose", items=pose_items),
        "bunny_pose_name": lambda: bpy.props.StringProperty(name="Name", default=""),
    }


def register():
    for c in CLASSES:
        try: bpy.utils.register_class(c)
        except ValueError: bpy.utils.unregister_class(c); bpy.utils.register_class(c)
    for k, f in PROPS.items(): setattr(bpy.types.Scene, k, f())


def unregister():
    S["on"] = False
    for c in reversed(CLASSES):
        try: bpy.utils.unregister_class(c)
        except Exception: pass
    for k in PROPS:
        if hasattr(bpy.types.Scene, k): delattr(bpy.types.Scene, k)


if bpy is not None and (__name__ == "__main__" or __name__.endswith(".py")):   # run as a script, or inside the .blend
    register()
