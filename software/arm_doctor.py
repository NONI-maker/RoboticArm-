#!/usr/bin/env python3
"""Arm Doctor: a checklist app for the Bunny Arm servo bus.

Run:   .\\.venv\\Scripts\\python.exe arm_doctor.py            (opens Arm Doctor in its own window)
Demo:  .\\.venv\\Scripts\\python.exe arm_doctor.py --demo     (fake servos and a fake head, to try the app without the arm)
       add --browser to use a Chrome tab instead of the window (needs no pywebview)

Arm Doctor is the only program that holds the arm's servo port and the head's Bluetooth link. Closing its window
lets go of both. Starting it again closes an older copy that is still running first, so nothing stays held.

Only one program can use the COM port at a time: close Codex runs, the Arduino IDE and the Feetech tool first.
Moves are limited to 1900 / 2048 / 2200 at a 40% torque limit.
"""
import json, os, sys, threading, time, webbrowser, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))     # safety_limits.py, head_link.py sit next to this file
import safety_limits
from safety_limits import (SLOW_SPEED, SLOW_ACC, FAST_JOINTS, FAST_SPEED, FAST_ACC, STEPS_PER_DEG, J1_SAFE, J1_FRONT,
                           CAL_PATH, load_limits, load_follow_settings, follow_limits, follow_zero)   # one source for every limit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEMO = "--demo" in sys.argv
HOST, PORT_HTTP = "127.0.0.1", 8765
BAUD = 1_000_000
JOINTS = [1, 2, 3, 4]
NAMES = {1: "J1 base", 2: "J2 shoulder", 3: "J3 elbow", 4: "J4 wrist"}
ADDR_TORQUE, ADDR_ACC, ADDR_GOAL, ADDR_SPEED, ADDR_TORQUE_LIMIT = 40, 41, 42, 46, 48
ADDR_ID, ADDR_LOCK = 5, 55
ADDR_POS, ADDR_LOAD, ADDR_VOLT, ADDR_TEMP = 56, 60, 62, 63
ALLOWED_POS = {1900, 2048, 2200}
LOCK = threading.Lock()

if not DEMO:
    try:
        import scservo_sdk as scs
        from serial.tools import list_ports
    except ImportError:
        sys.exit("Missing packages. Run:  .\\.venv\\Scripts\\python.exe -m pip install feetech-servo-sdk pyserial")


# ---------------------------------------------------------------- bus access
class BusError(Exception):
    pass


class Bus:
    """Opens the port for one request and closes it again, so the app never blocks other tools for long."""
    def __init__(self, port, baud=BAUD):
        self.ph = scs.PortHandler(port)
        self.pk = scs.PacketHandler(0)
        try:
            ok = self.ph.openPort()
        except Exception as e:
            raise BusError(f"Can't open {port}: {e}. Close Codex, the Arduino IDE or any other program using it.")
        if not ok:
            raise BusError(f"Can't open {port}. Another program has it open (Codex, Arduino IDE, Feetech tool), or the port name is wrong.")
        if not self.ph.setBaudRate(baud):
            self.close(); raise BusError(f"Can't set {baud} baud on {port}.")

    def close(self):
        try: self.ph.closePort()
        except Exception: pass

    def ping(self, i):
        model, res, err = self.pk.ping(self.ph, i)
        return model if res == scs.COMM_SUCCESS else None

    def r1(self, i, a):
        v, res, err = self.pk.read1ByteTxRx(self.ph, i, a)
        return (v if res == scs.COMM_SUCCESS else None), (self.pk.getRxPacketError(err) if err else None)

    def r2(self, i, a):
        v, res, err = self.pk.read2ByteTxRx(self.ph, i, a)
        return (v if res == scs.COMM_SUCCESS else None), (self.pk.getRxPacketError(err) if err else None)

    def w(self, i, a, v, size=1):
        f = self.pk.write1ByteTxRx if size == 1 else self.pk.write2ByteTxRx
        res, err = f(self.ph, i, a, v)
        if res != scs.COMM_SUCCESS: return self.pk.getTxRxResult(res)
        if err: return "servo error: " + self.pk.getRxPacketError(err)
        return None

    def goal_nowait(self, i, pos):
        self.pk.write2ByteTxOnly(self.ph, i, ADDR_GOAL, pos)


class FakeBus:
    """Demo mode: 4 well-behaved servos."""
    state = {i: {"pos": 2048 + random.randint(-30, 30), "torque": 0, "temp": 27 + i} for i in JOINTS}
    def __init__(self, port, baud=BAUD):
        if port != "COM3": raise BusError(f"Can't open {port}. (demo: use COM3)")
        self.baud = baud
    def close(self): pass
    def ping(self, i): return 777 if (i in (DEMO_IDS if "DEMO_IDS" in globals() else JOINTS) and self.baud == BAUD) else None
    def r1(self, i, a):
        if i not in JOINTS: return None, None
        return ({ADDR_VOLT: 121, ADDR_TEMP: self.state[i]["temp"]}.get(a, 0)), None
    def r2(self, i, a):
        if i not in JOINTS: return None, None
        return ({ADDR_POS: self.state[i]["pos"], ADDR_LOAD: random.randint(0, 40)}.get(a, 0)), None
    def w(self, i, a, v, size=1):
        if a == ADDR_TORQUE: self.state[i]["torque"] = v
        if a == ADDR_GOAL: time.sleep(0.4); self.state[i]["pos"] = v + random.randint(-4, 4)
        return None
    def goal_nowait(self, i, pos): self.state[i]["pos"] = pos
    def drift(self):   # demo: someone moving the arm by hand
        for i in JOINTS:
            if not self.state[i]["torque"]: self.state[i]["pos"] = max(1500, min(2600, self.state[i]["pos"] + random.randint(-25, 25)))


def open_bus(port, baud=BAUD):
    return (FakeBus if DEMO else Bus)(port, baud)


# ---------------------------------------------------------------- actions
def act_ports(_):
    if DEMO:
        return {"ports": [{"device": "COM3", "desc": "USB-SERIAL CH343 (COM3) [demo]", "adapter": True, "kind": "arm", "vid": "1A86"},
                          {"device": "COM9", "desc": "USB Serial Device (COM9) [demo head]", "adapter": False, "kind": "head", "vid": "303A"}]}
    out = []
    for p in list_ports.comports():
        d = f"{p.description or ''} {p.hwid or ''}"
        adapter = any(k in d.upper() for k in ("CH343", "CH340", "CH341", "1A86"))
        vid = getattr(p, "vid", None)
        kind = "arm" if adapter else "head" if vid == 0x303A else "other"     # 303A = Espressif: the head's own USB (XIAO ESP32)
        out.append({"device": p.device, "desc": p.description or p.device, "adapter": adapter, "kind": kind,
                    "vid": f"{vid:04X}" if isinstance(vid, int) else ""})
    return {"ports": out}


def act_scan(q):
    b = open_bus(q["port"])
    try:
        found = {}
        for i in range(1, 21):
            m = b.ping(i)
            if m is not None:
                pos, _ = b.r2(i, ADDR_POS)
                found[i] = {"model": m, "pos": pos}
        return {"found": found}
    finally:
        b.close()


def act_widescan(q):
    hits = []
    for baud in (1_000_000, 500_000, 250_000, 115_200):
        b = open_bus(q["port"], baud)
        try:
            for i in range(0, 254):
                if b.ping(i) is not None: hits.append({"baud": baud, "id": i})
        finally:
            b.close()
    return {"hits": hits}


def act_status(q):
    b = open_bus(q["port"])
    try:
        rows = {}
        for i in JOINTS:
            pos, e1 = b.r2(i, ADDR_POS)
            if pos is None: rows[i] = None; continue
            v, _ = b.r1(i, ADDR_VOLT); t, _ = b.r1(i, ADDR_TEMP); l, _ = b.r2(i, ADDR_LOAD)
            rows[i] = {"pos": pos, "volt": (v or 0) / 10, "temp": t or 0, "load": l or 0, "err": e1}
        return {"rows": rows}
    finally:
        b.close()


def act_torque(q):
    b = open_bus(q["port"])
    try:
        errs = [f"J{i}: {e}" for i in JOINTS if (e := b.w(i, ADDR_TORQUE, 1 if q.get("on") else 0))]
        return {"errors": errs}
    finally:
        b.close()


def act_limit(q):
    b = open_bus(q["port"])
    try:
        errs = [f"J{i}: {e}" for i in JOINTS if (e := b.w(i, ADDR_TORQUE_LIMIT, 400, 2))]
        return {"errors": errs}
    finally:
        b.close()


def act_setid(q):
    """Change one servo's ID. Refuses unless exactly ONE servo answers on the bus."""
    old, new = int(q["old"]), int(q["new"])
    if not 1 <= new <= 20: raise BusError("New ID must be 1-20.")
    b = open_bus(q["port"])
    try:
        found = [i for i in range(0, 21) if b.ping(i) is not None]
        if found != [old]:
            raise BusError(f"Plug in exactly ONE servo (found {found or 'none'}). Unplug the others and scan again.")
        if old == new: return {"ok": True, "id": new, "note": "already that ID"}
        for a, v in ((ADDR_LOCK, 0), (ADDR_ID, new)):
            e = b.w(old, a, v)
            if e: raise BusError(e)
        time.sleep(0.05); b.w(new, ADDR_LOCK, 1)
        ok = b.ping(new) is not None
        return {"ok": ok, "id": new}
    finally:
        b.close()


def act_hold(q):
    """Lock every joint that answers at the position it's in now (40% torque, no movement)."""
    b = open_bus(q["port"])
    try:
        held, errs = {}, []
        for i in JOINTS:
            pos, _ = b.r2(i, ADDR_POS)
            if pos is None: continue
            for a, v, sz in ((ADDR_TORQUE_LIMIT, 400, 2), (ADDR_ACC, SLOW_ACC, 1), (ADDR_SPEED, SLOW_SPEED, 2), (ADDR_GOAL, pos, 2), (ADDR_TORQUE, 1, 1)):
                e = b.w(i, a, v, sz)
                if e: errs.append(f"J{i}: {e}")
            held[i] = pos
        return {"held": held, "errors": errs}
    finally:
        b.close()


def act_move(q):
    i, pos = int(q["id"]), int(q["pos"])
    if i not in JOINTS or pos not in ALLOWED_POS:
        raise BusError("Only J1-J4 and positions 1900 / 2048 / 2200 are allowed here.")
    b = open_bus(q["port"])
    try:
        errs = []
        for a, v, s in ((ADDR_TORQUE_LIMIT, 400, 2), (ADDR_TORQUE, 1, 1), (ADDR_ACC, SLOW_ACC, 1), (ADDR_SPEED, SLOW_SPEED, 2), (ADDR_GOAL, pos, 2)):
            e = b.w(i, a, v, s)
            if e: errs.append(e)
        t0, got = time.time(), None
        while time.time() - t0 < 8:
            got, _ = b.r2(i, ADDR_POS)
            if got is not None and abs(got - pos) <= 15: break
            time.sleep(0.05)
        reached = got is not None and abs(got - pos) <= 15
        return {"target": pos, "pos": got, "reached": reached, "errors": errs}
    finally:
        b.close()


# ---------------------------------------------------------------- background jobs: sweep / record / play
HERE = os.path.dirname(os.path.abspath(__file__))
REC_DIR = os.path.join(HERE, "recordings")
W = {"thread": None, "stop": threading.Event(), "mode": None, "t0": 0, "pos": {}, "lo": {}, "hi": {}, "wrap": {},
     "over": {}, "side": {}, "last": {}, "pushed": {}, "release": {}, "lim": {},
     "rows": [], "msg": "", "error": None, "done": False}


def busy():
    return W["thread"] is not None and W["thread"].is_alive()


def stop_worker(timeout=3):
    if busy():
        W["stop"].set(); W["thread"].join(timeout)


def start_worker(mode, port, target, **kw):
    if busy(): raise BusError(f"Busy with {W['mode']}. Press Stop first.")
    b = open_bus(port)
    W.update(mode=mode, port=port, t0=time.time(), pos={}, lo={}, hi={}, wrap={}, rows=[], msg="", error=None, done=False)
    W["stop"].clear()
    def run():
        try:
            target(b, **kw)
        except Exception as e:
            W["error"] = f"{type(e).__name__}: {e}"
        finally:
            if W["stop"].is_set() or W["error"]:
                for i in JOINTS:
                    try: b.w(i, ADDR_TORQUE, 0)
                    except Exception: pass
            b.close(); W["done"] = True
    W["thread"] = threading.Thread(target=run, daemon=True); W["thread"].start()


def _read_all(b):
    out = {}
    for i in JOINTS:
        p, _ = b.r2(i, ADDR_POS)
        if p is not None: out[i] = p
    return out


def _watch(b, record=False, max_s=120, feel=False):
    lim = load_limits() if record else {}
    W.update(over={}, side={}, last={}, pushed={}, release={}, lim={i: list(v) for i, v in lim.items()})
    errs = []
    for i in JOINTS:
        e = b.w(i, ADDR_TORQUE, 0)
        t, _ = b.r1(i, ADDR_TORQUE)
        if e or t: errs.append(f"J{i}: torque did not turn off ({e or 'still on'})")
    W["msg"] = "; ".join(errs)
    while not W["stop"].is_set() and time.time() - W["t0"] < max_s:
        if DEMO: b.drift()
        prev = W["pos"]; pos = _read_all(b); W["pos"] = pos
        for i, p in pos.items():
            if i in prev and abs(p - prev[i]) > 2048 and not W["wrap"].get(i):
                W["wrap"][i] = True     # crossed the 0/4095 point: the servo can't follow that, it would swing the long way round
                if W["mode"] == "sweep": W["msg"] = f"J{i} crossed the 0 / 4095 point. Turn it back: the servo can't go past there"
            W["lo"][i] = min(W["lo"].get(i, 4095), p); W["hi"][i] = max(W["hi"].get(i, 0), p)
        if record:
            now = time.time()
            for i, p in pos.items():
                lo, hi = lim.get(i, (0, 4095))
                inside = lo <= p <= hi and not (i in prev and abs(p - prev[i]) > 2048)
                if inside and not W["over"].get(i):
                    W["last"][i] = p
                elif inside and W["over"].get(i):
                    # back in range only if it came back near the edge it left by (not via the 0/4095 wrap)
                    if abs(p - W["side"][i]) < 400: W["over"][i] = False; W["last"][i] = p
                else:
                    if not W["over"].get(i):
                        W["over"][i] = True
                        W["side"][i] = lo if abs(W["last"].get(i, p) - lo) < abs(W["last"].get(i, p) - hi) else hi
                    W["last"][i] = W["side"][i]       # the saved file stays on the edge while you're past it
                    if feel and now - W["pushed"].get(i, 0) > 0.6:
                        # push back gently: 20% torque towards the edge for 0.35 s, then let go again
                        b.w(i, ADDR_TORQUE_LIMIT, 200, 2); b.w(i, ADDR_ACC, 30); b.w(i, ADDR_SPEED, 800, 2)
                        b.w(i, ADDR_GOAL, W["side"][i], 2); b.w(i, ADDR_TORQUE, 1)
                        W["pushed"][i] = now; W["release"][i] = now + 0.35
                if W["release"].get(i) and now > W["release"][i]:
                    b.w(i, ADDR_TORQUE, 0); W["release"][i] = 0
            if all(i in W["last"] for i in JOINTS):
                W["rows"].append([round(now - W["t0"], 3)] + [W["last"][i] for i in JOINTS])
        time.sleep(0.05)
    for i in JOINTS:
        if W["release"].get(i): b.w(i, ADDR_TORQUE, 0)
    W["stop"].clear()          # a normal stop: torque stays off, nothing else to undo


def _play(b, rows, limit_pct, head_rows=None):
    lim = follow_limits()          # the same safe range as everything else (safety_limits.py)
    clamp = lambda i, p: max(lim.get(i, (0, 4095))[0], min(lim.get(i, (0, 4095))[1], int(p)))
    for i in JOINTS:
        b.w(i, ADDR_TORQUE_LIMIT, limit_pct * 10, 2); b.w(i, ADDR_TORQUE, 1)
        b.w(i, ADDR_ACC, SLOW_ACC); b.w(i, ADDR_SPEED, SLOW_SPEED, 2)
    W["msg"] = "Moving slowly to the first pose…"
    first = {i: clamp(i, p) for i, p in zip(JOINTS, rows[0][1:])}
    for i, p in first.items(): b.w(i, ADDR_GOAL, p, 2)
    t = time.time()
    while time.time() - t < 8:
        if W["stop"].is_set(): return
        pos = _read_all(b); W["pos"] = pos
        if all(i in pos and abs(pos[i] - first[i]) <= 25 for i in JOINTS): break
        time.sleep(0.05)
    else:
        W["error"] = "Couldn't reach the first pose in 8 s (blocked, or torque limit too low). Torque turned off."
        W["stop"].set(); return
    # Plays at the same servo speed and acceleration as everything else (safety_limits.py): a recording keyed faster
    # than that is followed as fast as the safe speed allows, never faster.
    W["msg"] = "Playing…"; t0 = time.time()
    pace = _Pace(first); prev_t = rows[0][0]
    head = head_link.get(DEMO) if head_rows else None
    hk, h_last, h_sent = 0, 0.0, {}
    for k, r in enumerate(rows):
        while time.time() - t0 < r[0] - rows[0][0]:
            if W["stop"].is_set(): return
            time.sleep(0.003)
        dt = max(0.02, r[0] - prev_t) if k else 0.05; prev_t = r[0]
        goals = {i: clamp(i, p) for i, p in zip(JOINTS, r[1:])}
        speeds, accs = pace.plan(goals, 1.0 / dt)                 # same smooth per-frame speed as live moves
        _send_goals(b, goals, speeds, accs); pace.tick(dt)
        if k % 4 == 0: W["pos"] = dict(zip(JOINTS, r[1:]))
        if head and time.time() - h_last >= 0.2:        # head roll / ears: at most 5 lines a second, only when they change
            el = time.time() - t0
            while hk + 1 < len(head_rows) and head_rows[hk + 1][0] - head_rows[0][0] <= el: hk += 1
            for cmd, v in head_rows[hk][1].items():
                if abs(v - h_sent.get(cmd, 1e9)) >= 2:
                    try: head.send(f"{cmd} {v:.0f}")
                    except Exception: pass
                    h_sent[cmd] = v
            h_last = time.time()
    W["msg"] = "Done. Torque stays on, holding the last pose. Press Torque OFF to relax."


def act_sweep_start(q):
    start_worker("sweep", q["port"], _watch, record=False, max_s=180); return {"ok": True}


def act_record_start(q):
    start_worker("record", q["port"], _watch, record=True, max_s=int(q.get("max_s", 60)), feel=bool(q.get("feel")))
    lim = load_limits()
    wide = [i for i in JOINTS if i in lim and lim[i][1] - lim[i][0] > 3000]
    return {"ok": True, "nolimit": [i for i in JOINTS if i not in lim], "wide": wide}


def act_job_stop(q):
    mode = W["mode"]
    if busy():
        if mode == "play": W["stop"].set()
        else: W["stop"].set()
        W["thread"].join(3)
    out = {"mode": mode}
    if mode == "sweep" and q.get("save"):
        margin, saved, skipped = 50, {}, []
        for i in JOINTS:
            lo, hi = W["lo"].get(i), W["hi"].get(i)
            if lo is None or hi - lo < 2 * margin + 20 or W["wrap"].get(i): skipped.append(i); continue
            saved[str(i)] = {"min": lo + margin, "max": hi - margin}
        old = {}
        try:
            with open(CAL_PATH) as f: old = json.load(f)
        except Exception: pass
        old.setdefault("joints", {}).update(saved)
        with open(CAL_PATH, "w") as f: json.dump(old, f, indent=2)
        out.update(saved=saved, skipped=skipped)
    if mode == "record" and q.get("name"):
        name = "".join(c for c in q["name"] if c.isalnum() or c in "-_") or "move"
        os.makedirs(REC_DIR, exist_ok=True); path = os.path.join(REC_DIR, name + ".csv")
        import csv
        with open(path, "w", newline="") as f:
            w = csv.writer(f); w.writerow(["t"] + [f"J{i}" for i in JOINTS]); w.writerows(W["rows"])
        out.update(saved=name + ".csv", samples=len(W["rows"]), seconds=W["rows"][-1][0] if W["rows"] else 0,
                   wrapped=[], trimmed=[i for i in JOINTS if W["side"].get(i) is not None])
    return out


def act_play(q):
    import csv
    name = os.path.basename(q["name"]); path = os.path.join(REC_DIR, name)
    with open(path) as f:
        rows = [[float(r[0])] + [int(x) for x in r[1:]] for r in list(csv.reader(f))[1:] if r]
    if not rows: raise BusError("That recording is empty.")
    for k in range(1, len(rows)):
        for j, i in enumerate(JOINTS, start=1):
            if abs(rows[k][j] - rows[k - 1][j]) > 1500:
                raise BusError(f"J{i} crosses the 0 / 4095 point at {rows[k][0]:.1f} s in this recording. Playing it would swing J{i} "
                               f"almost a full turn the other way at full speed. Not played: record it again without turning J{i} that far.")
    pct = 60 if int(q.get("limit", 40)) >= 60 else 40
    head_rows = _read_head_rows(path[:-4] + ".head.csv") if path.endswith(".csv") else None
    start_worker("play", q["port"], _play, rows=rows, limit_pct=pct, head_rows=head_rows)
    return {"ok": True, "seconds": rows[-1][0] - rows[0][0], "head": bool(head_rows)}


def _read_head_rows(path):
    """<name>.head.csv next to a recording: t,ROLL,EARS in the head's own degrees (the Blender bridge writes it)."""
    import csv
    if not os.path.exists(path): return None
    with open(path) as f:
        r = list(csv.reader(f))
    if len(r) < 2: return None
    cols = [c.strip().upper() for c in r[0][1:]]
    out = []
    for row in r[1:]:
        try: out.append((float(row[0]), {c: float(v) for c, v in zip(cols, row[1:]) if c in ("ROLL", "EARS")}))
        except (ValueError, IndexError): continue
    return out or None


def act_recording_save(q):
    """A recording sent from Blender: rows of t + J1..J4 in steps (+ optional head rows t, ROLL, EARS).
    Checked here again: no jump over 1500 steps, every value clamped to the safe range (counted)."""
    import csv
    name = "".join(c for c in str(q.get("name", "")).strip() if c.isalnum() or c in "-_")[:40]
    if not name: raise BusError("Give the recording a name.")
    rows = q.get("rows") or []
    try:
        rows = [[round(float(r[0]), 3)] + [int(round(float(x))) for x in r[1:5]] for r in rows]
    except (TypeError, ValueError, IndexError):
        raise BusError("The recording's rows aren't t + four servo positions.")
    if len(rows) < 2 or any(len(r) != 5 for r in rows): raise BusError("The recording needs at least two rows of t + J1..J4.")
    if any(rows[k][0] <= rows[k - 1][0] for k in range(1, len(rows))): raise BusError("The recording's times must go up.")
    lim = follow_limits(); clamped = {}
    for r in rows:
        for j, i in enumerate(JOINTS, start=1):
            lo, hi = lim.get(i, (0, 4095)); v = max(lo, min(hi, r[j]))
            if v != r[j]: clamped[i] = clamped.get(i, 0) + 1; r[j] = v
    for k in range(1, len(rows)):
        for j, i in enumerate(JOINTS, start=1):
            if abs(rows[k][j] - rows[k - 1][j]) > safety_limits.MAX_JUMP_STEPS:
                raise BusError(f"J{i} jumps {abs(rows[k][j] - rows[k - 1][j])} steps at {rows[k][0]} s. Not saved.")
    os.makedirs(REC_DIR, exist_ok=True)
    with open(os.path.join(REC_DIR, name + ".csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["t"] + [f"J{i}" for i in JOINTS]); w.writerows(rows)
    hp = os.path.join(REC_DIR, name + ".head.csv"); head = q.get("head") or []
    if head:
        with open(hp, "w", newline="") as f:
            w = csv.writer(f); w.writerow(["t", "ROLL", "EARS"])
            for r in head: w.writerow([round(float(r[0]), 3), round(float(r[1]), 1), round(float(r[2]), 1)])
    elif os.path.exists(hp):
        os.remove(hp)                                    # an older head file for this name would no longer match
    return {"ok": True, "saved": name + ".csv", "head": bool(head), "rows": len(rows),
            "clamped": {str(k): v for k, v in clamped.items()}, "seconds": rows[-1][0] - rows[0][0]}


def act_live(q):
    return {"busy": busy(), "mode": W["mode"], "t": round(time.time() - W["t0"], 1) if W["mode"] else 0,
            "pos": W["pos"], "lo": W["lo"], "hi": W["hi"], "n": len(W["rows"]), "msg": W["msg"], "error": W["error"],
            "over": W["over"], "lim": W["lim"]}


def act_files(q):
    recs = sorted(f for f in os.listdir(REC_DIR) if f.endswith(".csv") and not f.endswith(".head.csv")) if os.path.isdir(REC_DIR) else []
    lim = load_limits()
    return {"recordings": recs, "limits": {str(k): v for k, v in lim.items()}}


ACTIONS_JOBS = {"sweep_start": act_sweep_start, "record_start": act_record_start, "job_stop": act_job_stop,
                "play": act_play, "live": act_live, "files": act_files}


ACTIONS = {"ports": act_ports, "scan": act_scan, "widescan": act_widescan, "status": act_status,
           "torque": act_torque, "hold": act_hold, "setid": act_setid, "limit": act_limit, "move": act_move}


# ================================================================ Follow (added for the camera page)
# The page at /follow/ (laptop camera, face + hand tracking, moods) sends the four joint angles in degrees
# 20 times a second. This worker turns them into servo steps and drives the arm, with the same safety rules
# as playback: 40% torque, speed 400, acceleration 20, safe ranges, no jumps over 1500 steps.
# Joint angles (degrees, 0 = upright, the way the horns were fitted at 2048):
#   J1 + = the arm turns to its own left;  J2, J3, J4 + = tips toward the front (the way the arm faces).
# Which way each servo turns for "+" is measured once with the page's direction check -> follow_settings.json.
FOLLOW_DIR = os.path.join(HERE, "follow")
FOLLOW_SETTINGS = os.path.join(HERE, "follow_settings.json")
FOLLOW_HZ, HOLD_AFTER, PARK_AFTER, HOT_C = 20, 1.0, 10.0, 60
F = {"target": {}, "t": 0.0, "end": False, "sent": {}, "temp": {}, "refused": 0, "sign": {}, "fast": False,
     "src": "", "src_t": 0.0, "clamped": {}}      # src: who drives the arm now (follow, poses, dance, blender); clamped: per joint, this run
GUESS_J4 = 15                 # deg: until the wrist's direction is checked, it only nods this far


def _send_goals(b, goals, speeds=None, accs=None):
    """All goals in one broadcast packet. Servos don't answer a broadcast, so no reply is left waiting in the port
    (a reply nobody reads gets mistaken for the next reading's answer: that was the IndexError).
    With speeds: acceleration, goal, time (0) and speed go together for each servo (registers 41-47)."""
    if not goals: return
    if DEMO:
        for i, p in goals.items(): b.goal_nowait(i, p)
        return
    if speeds:
        gw = scs.GroupSyncWrite(b.ph, b.pk, ADDR_ACC, 7)
        for i, p in goals.items():
            v = int(speeds.get(i, SLOW_SPEED)); a = int((accs or {}).get(i, SLOW_ACC))
            gw.addParam(i, [a, scs.SCS_LOBYTE(p), scs.SCS_HIBYTE(p), 0, 0, scs.SCS_LOBYTE(v), scs.SCS_HIBYTE(v)])
    else:
        gw = scs.GroupSyncWrite(b.ph, b.pk, ADDR_GOAL, 2)
        for i, p in goals.items(): gw.addParam(i, [scs.SCS_LOBYTE(p), scs.SCS_HIBYTE(p)])
    gw.txPacket()


class _Pace:
    """Per-frame servo speeds for smooth live moves: each servo gets the speed that brings it to its new goal about
    when the next goal comes, so it never races ahead and stops (the stop-and-go look). Never above the mode's cap.
    It keeps a guess of where each servo is (resynced from real readings)."""
    def __init__(self, pos):
        self.est = {i: float(p) for i, p in pos.items()}; self.goal = dict(pos); self.spd = {i: SLOW_SPEED for i in pos}

    def plan(self, goals, hz, fast=False):
        mode = safety_limits.speed_mode(); speeds, accs = {}, {}
        for i, p in goals.items():
            cap, acc = safety_limits.caps(i, mode, fast)
            need = abs(p - self.est.get(i, p)) * hz * 1.15 + 30
            speeds[i] = int(max(50, min(cap, need))); accs[i] = acc
        self.goal.update(goals); self.spd.update(speeds)
        return speeds, accs

    def tick(self, dt):
        for i, g in self.goal.items():
            e = self.est.get(i, g); m = self.spd.get(i, SLOW_SPEED) * dt
            self.est[i] = e + max(-m, min(m, g - e))

    def sync(self, pos):
        for i, p in (pos or {}).items(): self.est[i] = float(p)


def _read_safe(b):
    """Positions, after throwing away anything stale in the port; a garbled answer counts as no answer."""
    if not DEMO:
        try: b.ph.ser.reset_input_buffer()
        except Exception: pass
    try:
        return _read_all(b)
    except Exception:
        return None


def _glide(b, goals, what):
    """Send every joint to its goal at the slow speed and wait until it's there (8 s at most)."""
    W["msg"] = what
    for i in goals:                                             # live moves set a speed per frame: glide at the slow one
        b.w(i, ADDR_ACC, SLOW_ACC); b.w(i, ADDR_SPEED, SLOW_SPEED, 2)
    for i, p in goals.items(): b.w(i, ADDR_GOAL, p, 2)
    t = time.time()
    while time.time() - t < 8:
        if W["stop"].is_set(): return False
        pos = _read_safe(b)
        if pos is None: time.sleep(0.05); continue
        W["pos"] = pos
        if all(i in pos and abs(pos[i] - g) <= 25 for i, g in goals.items()): return True
        time.sleep(0.05)
    W["error"] = f"Couldn't reach the pose in 8 s ({what}): blocked, or the torque limit is too low. Torque turned off."
    W["stop"].set(); return False


def _follow(b, limit_pct=40):
    s = load_follow_settings()
    F["sign"] = {i: int(s["sign"].get(str(i), 0)) for i in JOINTS}   # the page's Flip / direction check update it live
    lim = follow_limits()
    clamp = lambda i, p: max(lim.get(i, (0, 4095))[0], min(lim.get(i, (0, 4095))[1], int(round(p))))
    W["msg"] = "Starting…"
    pos = _read_all(b)
    missing = [i for i in JOINTS if i not in pos]
    if missing: W["error"] = f"No answer from {', '.join(NAMES[i] for i in missing)}. Check the 12 V supply and the cables."; return
    for i in JOINTS:                                            # hold where it is first, so torque-on can't jump
        b.w(i, ADDR_TORQUE_LIMIT, limit_pct * 10, 2); b.w(i, ADDR_ACC, SLOW_ACC); b.w(i, ADDR_SPEED, SLOW_SPEED, 2)
        b.w(i, ADDR_GOAL, pos[i], 2); b.w(i, ADDR_TORQUE, 1)
    zero = follow_zero(s)
    home = {i: clamp(i, zero[i]) for i in JOINTS}               # base facing you, the rest straight up
    if not _glide(b, home, "Moving slowly to face you…"): return
    sent = dict(home); F.update(sent=sent, refused=0, clamped={})
    pace = _Pace(home)
    W["msg"] = "Following"
    last_read = last_temp = 0.0
    bad = 0                                                     # readings in a row that came back garbled
    while not W["stop"].is_set():
        t0 = time.time()
        if F["end"]:
            _glide(b, home, "Stopped: back to facing you"); W["msg"] = "Stopped. Facing you, upright, holding (Torque OFF to relax)."; return
        age = t0 - F["t"]
        if age > PARK_AFTER:
            _glide(b, home, "No word from the page"); W["msg"] = f"No word from the page for {PARK_AFTER:.0f} s: back to facing you, holding."; return
        if age <= HOLD_AFTER:                                   # older than that: hold still, send nothing
            out = {}
            for i in JOINTS:
                deg = F["target"].get(i)
                if deg is None: continue
                sg = F["sign"].get(i, 0)
                if sg not in (1, -1):              # direction not checked yet:
                    if i in (2, 3): continue       #   shoulder and elbow stay upright (a wrong guess could hit the desk)
                    sg = 1                         #   base and wrist: a guess (Flip on the page if it's wrong)
                    if i == 4: deg = max(-GUESS_J4, min(GUESS_J4, deg))
                raw = zero[i] + sg * float(deg) * STEPS_PER_DEG
                p = clamp(i, raw)
                if abs(p - raw) > 2: F["clamped"][i] = F["clamped"].get(i, 0) + 1   # asked past the safe range: held at its edge
                if abs(p - sent[i]) > 1500: F["refused"] += 1; continue    # same rule as playback
                if p != sent[i]: out[i] = p
            if out:
                speeds, accs = pace.plan(out, FOLLOW_HZ, fast=F["fast"])   # speed per frame: smooth, capped by the speed mode
                _send_goals(b, out, speeds, accs); sent.update(out)
        pace.tick(1.0 / FOLLOW_HZ)
        if t0 - last_read > 0.25:
            pos = _read_safe(b); last_read = t0
            if pos is None:
                bad += 1
                if bad >= 12:                                   # 3 s of garbled answers: stop safely
                    W["error"] = "The servos' answers keep coming back garbled. Check the cables. Torque turned off."
                    W["stop"].set(); return
            else:
                bad = 0; W["pos"] = pos; pace.sync(pos)
        if t0 - last_temp > 2:
            for i in JOINTS:
                try:
                    v, _ = b.r1(i, ADDR_TEMP)
                    if v is not None: F["temp"][i] = v
                except Exception:
                    pass
            last_temp = t0
            hot = [i for i, v in F["temp"].items() if v >= HOT_C]
            if hot:
                _glide(b, home, "Too hot"); W["msg"] = f"{', '.join(NAMES[i] for i in hot)} reached {HOT_C} °C: stopped, facing you, holding."; return
        time.sleep(max(0.0, 1 / FOLLOW_HZ - (time.time() - t0)))


def adapter_port():
    p = [x["device"] for x in act_ports({})["ports"] if x["adapter"]]
    return p[0] if p else None


def act_follow_start(q):
    port = q.get("port") or adapter_port()
    if not port: raise BusError("Can't find the arm's USB adapter. Check its USB cable.")
    F.update(target={}, t=time.time(), end=False, sent={}, temp={}, refused=0, fast=False)
    start_worker("follow", port, _follow, limit_pct=60 if int(q.get("limit", 40)) >= 60 else 40)
    return {"ok": True, "port": port}


def act_follow_frame(q):
    """One frame of joint angles (degrees) for the arm. Everything that moves the arm live (the Follow tab, Poses, Dance,
    the Blender live link) comes through here into the follow loop, so the same safety applies to all of it: each joint
    held inside its saved safe range (clamped, and counted in "clamped"), no jump over 1500 steps, the servos' own speed
    and acceleration limits, the watchdog that parks the arm when frames stop, and the temperature stop.
    One driver at a time: a frame from another source is ignored while the current one is still sending."""
    src = str(q.get("source") or "follow")[:16]
    now = time.time()
    if src != F["src"] and now - F["src_t"] < 1.0:
        following = busy() and W["mode"] == "follow"
        return {"following": following, "busy_with": F["src"], "msg": W["msg"], "error": W["error"], "pos": W["pos"]}
    F["src"], F["src_t"] = src, now
    t = q.get("q") or {}
    F["target"] = {i: float(t[k]) for i, k in zip(JOINTS, ("q1", "q2", "q3", "q4"))
                   if isinstance(t.get(k), (int, float)) and -180 <= t[k] <= 180}      # also drops NaN
    F["t"] = time.time()
    F["fast"] = bool(q.get("fast"))
    following = busy() and W["mode"] == "follow"
    return {"following": following, "msg": W["msg"], "error": W["error"], "pos": W["pos"], "sent": F["sent"],
            "temp": F["temp"], "refused": F["refused"], "clamped": {str(k): v for k, v in F["clamped"].items()}, "source": src}


def act_follow_stop(q):
    if busy() and W["mode"] == "follow": F["end"] = True
    return {"ok": True}


# ---------------------------------------------------------------- the head: Arm Doctor holds its one Bluetooth link (head_link.py)
import head_link


def act_head_status(q):
    return head_link.get(DEMO).status()


HEAD_RANGE = {}                # the head's saved safe range, from the last RANGE reply seen (servo degrees)


def _note_head_range(reply):
    """'range roll <min> <straight> <max> ears <closed> <widest>' -> HEAD_RANGE (the Blender rig and /api/limits use it)."""
    try:
        v = str(reply or "").split()
        if len(v) >= 8 and v[0] == "range" and v[1] == "roll" and v[5] == "ears":
            HEAD_RANGE.update(roll={"min": float(v[2]), "zero": float(v[3]), "max": float(v[4])},
                              ears={"zero": float(v[6]), "max": float(v[7])})
    except ValueError:
        pass


def act_head_send(q):
    """One line for the head. expect: wait for the answer that starts with it. hold: s the camera's lines wait (a manual test)."""
    exp = q.get("expect")
    out = head_link.get(DEMO).send(q.get("line", ""), expect=str(exp) if exp else None,
                                   timeout=min(5.0, float(q.get("timeout", 1.5))), hold=min(30.0, float(q.get("hold", 0))))
    if isinstance(out, dict): _note_head_range(out.get("reply"))
    return out


def act_limits(q):
    """Every safe range and speed in one answer (safety_limits.py): the Blender rig and add-on read this."""
    if not HEAD_RANGE and q.get("ask_head"):
        try:
            h = head_link.get(DEMO)
            if h.status().get("connected"): act_head_send({"line": "RANGE", "expect": "range", "timeout": 1.5})
        except Exception:
            pass
    return safety_limits.summary(HEAD_RANGE or None)


def act_head_reconnect(q):
    return head_link.get(DEMO).reconnect()


def act_head_scan(q):
    return head_link.get(DEMO).scan(min(10.0, max(2.0, float(q.get("seconds", 5)))))


def act_head_connect(q):
    a = q.get("address")
    return head_link.get(DEMO).connect(str(a) if a else None, q.get("name"))


def act_head_disconnect(q):
    return head_link.get(DEMO).disconnect()


def act_release_all(q):
    """Let go of everything: follow / record / playback stop (the servo port is free), the head is disconnected."""
    stop_worker()
    return {"ok": True, **head_link.get(DEMO).disconnect()}


def act_hello(q):
    return {"app": "arm-doctor", "pid": os.getpid(), "demo": DEMO, "started": STARTED}


_CLEANED = threading.Event()


def cleanup():
    """Arm Doctor is closing: stop any job on the servo port and drop the head's link, so nothing stays held."""
    if _CLEANED.is_set(): return
    _CLEANED.set()
    try: stop_worker()
    except Exception: pass
    try:
        if head_link.HEAD is not None: head_link.HEAD.close()
    except Exception: pass


def shutdown(code=0):
    """Let go of everything, then end the process for sure: a stuck Bluetooth or serial close can't keep it alive
    in the background (that left a hidden Arm Doctor holding the port, with no window to close)."""
    t = threading.Thread(target=cleanup, daemon=True); t.start(); t.join(4)
    os._exit(code)


def act_quit(q):
    threading.Timer(0.3, shutdown).start()
    return {"ok": True}


# ---------------------------------------------------------------- what's running, restart, update
RESTART_CODE = 3                 # ARM_DOCTOR.bat / .command start Arm Doctor again when it exits with this
STARTED = time.time()
REPO = os.path.dirname(HERE)


def _git_head():
    """Branch and commit of this copy, read from .git (no git program needed)."""
    g = os.path.join(REPO, ".git")
    try:
        head = open(os.path.join(g, "HEAD")).read().strip()
        if not head.startswith("ref: "): return {"branch": "(detached)", "commit": head[:7]}
        ref = head[5:]; branch = ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else ref
        f = os.path.join(g, *ref.split("/"))
        if os.path.exists(f): return {"branch": branch, "commit": open(f).read().strip()[:7]}
        for line in open(os.path.join(g, "packed-refs")):
            w = line.split()
            if len(w) == 2 and w[1] == ref: return {"branch": branch, "commit": w[0][:7]}
        return {"branch": branch, "commit": "?"}
    except Exception:
        return {"branch": "", "commit": ""}


def find_git():
    """git on the PATH, or the copy GitHub Desktop carries with it."""
    import glob, shutil
    g = shutil.which("git")
    if g: return g
    cands = []
    if os.name == "nt":
        cands = glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "GitHubDesktop", "app-*", "resources", "app", "git", "cmd", "git.exe"))
        cands.sort(key=lambda c: [int(x) if x.isdigit() else 0 for x in os.path.basename(os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.dirname(c)))))).replace("app-", "").split(".")])
    else:
        cands = glob.glob("/Applications/GitHub Desktop.app/Contents/Resources/app/git/bin/git")
    return cands[-1] if cands else None


def _git(*args, timeout=60):
    import subprocess
    g = find_git()
    if not g: return None, "git not found"
    flags = {"creationflags": 0x08000000} if os.name == "nt" else {}
    try:
        r = subprocess.run([g, "-C", REPO, *args], capture_output=True, text=True, errors="replace", timeout=timeout, **flags)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception as e:
        return 1, str(e)


def _arm_procs():
    """Other Arm Doctors (and desk_arm_bus.py) running on this laptop: [{pid, name, cmd}]."""
    me, out = os.getpid(), []
    if os.name == "nt":
        raw = _quiet(["powershell", "-NoProfile", "-Command",
                      "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -match "
                      "'arm_doctor|desk_arm_bus' } | Select-Object ProcessId,Name,CommandLine | ConvertTo-Json -Compress"])
        try:
            rows = json.loads(raw) if raw.strip() else []
            rows = rows if isinstance(rows, list) else [rows]
            out = [{"pid": int(r["ProcessId"]), "name": r.get("Name", ""), "cmd": r.get("CommandLine") or ""} for r in rows]
        except Exception:
            out = []
    else:
        for line in _quiet(["ps", "-eo", "pid=,args="]).splitlines():
            pid, _, cmd = line.strip().partition(" ")
            exe = os.path.basename(cmd.split()[0]).lower() if cmd.split() else ""
            if pid.isdigit() and "python" in exe and ("arm_doctor" in cmd or "desk_arm_bus" in cmd):
                out.append({"pid": int(pid), "name": "python", "cmd": cmd})
    return [p for p in out if p["pid"] != me and p["pid"] != os.getppid()]


def _port_state(dev):
    """Who has an arm port: Arm Doctor's own job, free, or another program (a quick open and close tells)."""
    if busy() and W.get("port") == dev: return f"used by this Arm Doctor ({W['mode']})"
    if DEMO: return "free"
    try:
        import serial
        sp = serial.Serial(); sp.port = dev; sp.baudrate = 1000000; sp.dtr = False; sp.rts = False; sp.open(); sp.close()
        return "free"
    except Exception as e:
        return "held by another program" if any(k in str(e).lower() for k in ("access", "denied", "busy", "permission")) else "can't open: " + str(e)[:60]


def act_running(q):
    ports = [dict(p, state=_port_state(p["device"]) if p["kind"] == "arm" else "") for p in act_ports({})["ports"]]
    h = head_link.get(DEMO).status()
    return {"pid": os.getpid(), "started": time.strftime("%H:%M", time.localtime(STARTED)), "version": _git_head(),
            "demo": DEMO, "job": W["mode"] if busy() else None, "ports": ports,
            "head": {"connected": h.get("connected"), "picked": h.get("picked"), "address": h.get("address")},
            "others": _arm_procs(), "git": bool(find_git())}


def act_end_process(q):
    """End another Arm Doctor (or desk_arm_bus.py) that's still running: only one from _arm_procs, never anything else."""
    pid = int(q.get("pid", 0))
    if pid not in [p["pid"] for p in _arm_procs()]: raise BusError("That isn't an Arm Doctor that's running now.")
    _proc_kill(pid); time.sleep(0.5)
    return act_running({})


def act_restart(q):
    """Let go of the arm and the head, close, and start again (the launcher's loop starts it; otherwise it starts itself)."""
    def go():
        if os.environ.get("ARM_DOCTOR_LOOP") == "1":
            shutdown(RESTART_CODE)
        import subprocess
        flags = {"creationflags": 0x00000010} if os.name == "nt" else {}       # CREATE_NEW_CONSOLE
        subprocess.Popen([sys.executable] + sys.argv, cwd=HERE, **flags)       # the new copy waits for this one to let go
        shutdown(0)
    threading.Timer(0.4, go).start()
    return {"ok": True}


def act_update_check(q):
    """Is there something newer on GitHub for this branch? (fetch only: nothing changes yet)"""
    v = _git_head()
    if not find_git(): return {**v, "error": "No git on this laptop. Pull in GitHub Desktop instead, then press Restart."}
    code, out = _git("fetch", "origin", v["branch"], timeout=60)
    if code: return {**v, "error": "Couldn't reach GitHub: " + out[-200:]}
    _, n = _git("rev-list", "--count", "HEAD..@{u}")
    _, log = _git("log", "--format=%s", "-n", "8", "HEAD..@{u}")
    _, files = _git("diff", "--name-only", "HEAD..@{u}")
    _, dirty = _git("status", "--porcelain", "--untracked-files=no")
    return {**v, "behind": int(n) if n.strip().isdigit() else 0, "new": [l for l in log.splitlines() if l][:8],
            "launcher_changed": any(f.endswith(("ARM_DOCTOR.bat", "ARM_DOCTOR.command")) for f in files.splitlines()),
            "dirty": [l[3:] for l in dirty.splitlines() if l.strip()]}


def act_update_apply(q):
    """Take the newer version (fast-forward only: your own changes are never overwritten), then restart."""
    c = act_update_check(q)
    if c.get("error"): raise BusError(c["error"])
    if not c.get("behind"): return {**c, "ok": True, "restarting": False}
    code, out = _git("merge", "--ff-only", "@{u}")
    if code: raise BusError("Couldn't update: " + out[-300:] + " Use GitHub Desktop (Pull origin), then Restart.")
    if c.get("launcher_changed"):
        return {**c, "ok": True, "restarting": False,
                "note": "Updated. The launcher itself changed, so close Arm Doctor and start ARM_DOCTOR.bat again this once."}
    act_restart({})
    return {**c, "ok": True, "restarting": True}


# ---------------------------------------------------------------- the head's code, over its own USB cable (not Bluetooth)
SKETCH = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "firmware", "head", "BunnyHead"))
FW_BOARDS = {"XIAO_ESP32C5": "esp32:esp32:XIAO_ESP32C5", "XIAO_ESP32S3": "esp32:esp32:XIAO_ESP32S3"}
FW = {"thread": None, "log": [], "ok": None, "board": "", "port": ""}


def find_arduino_cli():
    """arduino-cli on the PATH, or the copy inside Arduino IDE 2 (the IDE installs it with itself)."""
    import shutil
    c = shutil.which("arduino-cli")
    if c: return c
    rel = os.path.join("resources", "app", "lib", "backend", "resources", "arduino-cli")
    roots = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Arduino IDE"),
             os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Arduino IDE"),
             "/Applications/Arduino IDE.app/Contents"]
    for r in roots:
        for f in (os.path.join(r, rel + ".exe"), os.path.join(r, rel), os.path.join(r, "Resources", "app", "lib", "backend", "resources", "arduino-cli")):
            if os.path.isfile(f): return f
    return ""


def _fw_fqbn(cli, board):
    """The board plus the settings head.md asks for (USB CDC On Boot: Enabled; PSRAM on), as this Arduino install names them."""
    import subprocess
    base = FW_BOARDS[board]
    try:
        r = subprocess.run([cli, "board", "details", "-b", base, "--format", "json"], capture_output=True, text=True, timeout=60)
        det = json.loads(r.stdout or "{}")
    except Exception:
        return base
    picks = []
    for o in det.get("config_options", []):
        oid, vals = o.get("option", ""), o.get("values", [])
        lab = lambda v: (v.get("value_label", "") + " " + v.get("value", "")).lower()
        want = None
        if oid.lower() == "cdconboot": want = next((v for v in vals if "enabled" in lab(v) or "cdc" == v.get("value", "").lower()), None)
        if oid.lower() == "psram": want = next((v for v in vals if ("opi" in lab(v)) if board == "XIAO_ESP32S3"), None) or \
                                          next((v for v in vals if "enabled" in lab(v) or "opi" in lab(v)), None)
        if want: picks.append(f"{oid}={want['value']}")
    return base + (":" + ",".join(picks) if picks else "")


def _fw_run(cli, board, port):
    import subprocess
    log = FW["log"]
    try:
        fqbn = _fw_fqbn(cli, board)
        log.append(f"Board: {fqbn}")
        log.append(f"Sketch: {SKETCH}")
        log.append(f"Port: {port}   (compiling takes a minute or two the first time)")
        flags = {"creationflags": 0x08000000} if os.name == "nt" else {}          # no extra console window on Windows
        pr = subprocess.Popen([cli, "compile", "--upload", "-p", port, "--fqbn", fqbn, SKETCH],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", **flags)
        for line in pr.stdout:
            log.append(line.rstrip())
            if len(log) > 600: del log[:200]
        FW["ok"] = pr.wait() == 0
        log.append("Done: the head restarts with the new code." if FW["ok"] else
                   "It didn't upload. The lines above say why. Common fixes: a missing library (install Adafruit ST7735 and ST7789 "
                   "and Adafruit GFX in the Arduino IDE), the wrong port, or hold BOOT on the head while you plug it in, then try again.")
    except Exception as e:
        FW["ok"] = False; log.append("Couldn't run the Arduino tools: " + str(e))


def act_fw_info(q):
    ports = act_ports({})["ports"]
    return {"cli": find_arduino_cli(), "sketch": os.path.isfile(os.path.join(SKETCH, "BunnyHead.ino")), "sketch_path": SKETCH,
            "ports": ports, "running": bool(FW["thread"] and FW["thread"].is_alive())}


def act_fw_upload(q):
    if FW["thread"] and FW["thread"].is_alive(): raise BusError("An upload is already running.")
    board, port = q.get("board"), q.get("port")
    if board not in FW_BOARDS: raise BusError("Pick the head's board.")
    ports = {p["device"]: p for p in act_ports({})["ports"]}
    if port not in ports: raise BusError("Pick the head's USB port (plug the head's USB-C into this laptop first).")
    if ports[port]["kind"] == "arm": raise BusError(f"{port} is the arm's servo adapter, not the head. Pick the head's own USB port.")
    if busy() and W.get("mode") and port == W.get("port"): raise BusError(f"{port} is in use by {W['mode']}. Press Stop first.")
    if DEMO: raise BusError("Demo mode: no head to upload to.")
    cli = find_arduino_cli()
    if not cli: raise BusError("Arduino tools not found. Install Arduino IDE 2 (it includes them), or upload BunnyHead.ino from the Arduino IDE.")
    FW.update(log=[], ok=None, board=board, port=port)
    FW["thread"] = threading.Thread(target=_fw_run, args=(cli, board, port), daemon=True)
    FW["thread"].start()
    return {"ok": True}


def act_fw_status(q):
    return {"running": bool(FW["thread"] and FW["thread"].is_alive()), "ok": FW["ok"], "log": "\n".join(FW["log"][-250:])}


# ---------------------------------------------------------------- poses: named arm poses in degrees (poses.json)
# The built-in ones are the Follow page's (upright, bunny, fold, mantis, nap, reach, stretch). Teach mode overwrites one with
# what the real arm reads (the previous values are kept for one Undo) or saves a new one. A pose outside the safe range is refused.
POSES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "poses.json")
BUILTIN_POSES = {
    "upright": {"q1": 0, "q2": 0, "q3": 0, "q4": 0},
    "bunny": {"q1": 0, "q2": -80, "q3": 105, "q4": -26},
    "fold": {"q1": 0, "q2": -45, "q3": 138, "q4": 0},
    "mantis": {"q1": -20, "q2": -25, "q3": 40, "q4": 75},
    "nap": {"q1": 0, "q2": -50, "q3": 140, "q4": -75},
    "reach": {"q1": 0, "q2": 10, "q3": 0, "q4": -25},
    "stretch": {"q1": 0, "q2": 0, "q3": 0, "q4": -25},
}


def load_poses():
    out = {k: {"q": dict(v), "builtin": True} for k, v in BUILTIN_POSES.items()}
    try:
        with open(POSES_FILE) as f: saved = json.load(f)
        for k, v in saved.items():
            if isinstance(v, dict) and isinstance(v.get("q"), dict): out[k] = {**out.get(k, {}), **v, "builtin": k in BUILTIN_POSES}
    except Exception:
        pass
    return out


def _pose_problem(qd):
    """Why these angles can't be a pose (outside a joint's safe range), or None."""
    s = load_follow_settings(); zero = follow_zero(s); lim = follow_limits()
    for i, k in zip(JOINTS, ("q1", "q2", "q3", "q4")):
        v = qd.get(k)
        if not isinstance(v, (int, float)) or not -180 <= v <= 180: return f"{NAMES[i]} has no angle"
        sg = int(s["sign"].get(str(i), 0)) or 1
        st = zero[i] + sg * v * STEPS_PER_DEG
        lo, hi = lim.get(i, (0, 4095))
        if not lo <= st <= hi:
            return f"{NAMES[i]} at {v:.0f}° is outside its safe range ({lo}–{hi} steps)"
    return None


def act_poses(q):
    return {"poses": load_poses()}


def act_pose_save(q):
    name = "".join(c for c in str(q.get("name", "")).strip().lower() if c.isalnum() or c in "-_ ")[:30].strip()
    if not name: raise BusError("Give the pose a name.")
    qd = {k: round(float(q["q"][k]), 1) for k in ("q1", "q2", "q3", "q4")} if isinstance(q.get("q"), dict) else {}
    why = _pose_problem(qd)
    if why: raise BusError(f"Not saved: {why}. Move it back inside, or redo Safe range for that joint.")
    try:
        with open(POSES_FILE) as f: saved = json.load(f)
    except Exception:
        saved = {}
    old = load_poses().get(name)
    saved[name] = {"q": qd, "prev": old["q"] if old else None, "taught": time.strftime("%Y-%m-%d %H:%M")}
    with open(POSES_FILE, "w") as f: json.dump(saved, f, indent=2)
    return {"ok": True, "poses": load_poses()}


def act_pose_undo(q):
    name = str(q.get("name", ""))
    try:
        with open(POSES_FILE) as f: saved = json.load(f)
    except Exception:
        saved = {}
    e = saved.get(name)
    if not e: raise BusError("Nothing to undo for that pose.")
    prev = e.get("prev")
    if prev and prev != BUILTIN_POSES.get(name):
        saved[name] = {"q": prev, "prev": None}
    else:
        saved.pop(name)                                       # back to the built-in values (or gone, for a new pose)
    with open(POSES_FILE, "w") as f: json.dump(saved, f, indent=2)
    return {"ok": True, "poses": load_poses()}


def act_pose_delete(q):
    name = str(q.get("name", ""))
    if name in BUILTIN_POSES: raise BusError("Built-in poses can't be deleted (Undo puts back their original values).")
    try:
        with open(POSES_FILE) as f: saved = json.load(f)
    except Exception:
        saved = {}
    saved.pop(name, None)
    with open(POSES_FILE, "w") as f: json.dump(saved, f, indent=2)
    return {"ok": True, "poses": load_poses()}


def act_link_start(q):
    """For Poses, Dance and the Blender live link: start the follow loop if it isn't running (it glides upright first)."""
    if busy() and W["mode"] == "follow": return {"ok": True, "following": True}
    if busy(): raise BusError(f"Busy with {W['mode']}. Press Stop first.")
    return act_follow_start(q)


def act_speed_mode(q):
    """safe / normal / fast: the speed cap for live moves and recordings (follow_settings.json "speed_mode")."""
    s = load_follow_settings()
    m = q.get("mode")
    if m:
        if m not in safety_limits.SPEED_MODES: raise BusError("Speed is safe, normal or fast.")
        s["speed_mode"] = m
        with open(FOLLOW_SETTINGS, "w") as f: json.dump(s, f, indent=2)
    return {"mode": safety_limits.speed_mode(s), "modes": {k: round(v[0] / STEPS_PER_DEG) for k, v in safety_limits.SPEED_MODES.items()}}


def act_link_status(q):
    return {"following": busy() and W["mode"] == "follow", "source": F["src"], "age": round(time.time() - F["src_t"], 1),
            "msg": W["msg"], "error": W["error"], "clamped": {str(k): v for k, v in F["clamped"].items()}, "refused": F["refused"]}


def act_follow_settings(q):
    s = load_follow_settings()
    if isinstance(q.get("sign"), dict):
        for k, v in q["sign"].items():
            if str(k) in ("1", "2", "3", "4") and int(v) in (1, -1, 0):
                s["sign"][str(k)] = int(v)
                if busy() and W["mode"] == "follow": F["sign"][int(k)] = int(v)     # takes effect while following
        with open(FOLLOW_SETTINGS, "w") as f: json.dump(s, f, indent=2)
    lim = follow_limits()
    return {"sign": s["sign"], "limits": {str(k): v for k, v in lim.items()}, "front": follow_zero(s)[1]}


ACTIONS_JOBS.update({"speed_mode": act_speed_mode, "limits": act_limits, "recording_save": act_recording_save, "head_status": act_head_status, "head_send": act_head_send, "head_reconnect": act_head_reconnect,
                     "head_scan": act_head_scan, "head_connect": act_head_connect, "head_disconnect": act_head_disconnect,
                     "release_all": act_release_all, "hello": act_hello, "quit": act_quit, "running": act_running,
                     "end_process": act_end_process, "restart": act_restart, "update_check": act_update_check,
                     "update_apply": act_update_apply,
                     "fw_info": act_fw_info, "fw_upload": act_fw_upload, "fw_status": act_fw_status})
ACTIONS_JOBS.update({"poses": act_poses, "pose_save": act_pose_save, "pose_undo": act_pose_undo, "pose_delete": act_pose_delete,
                     "link_start": act_link_start, "link_status": act_link_status})
ACTIONS_JOBS.update({"follow_start": act_follow_start, "follow_frame": act_follow_frame,
                     "follow_stop": act_follow_stop, "follow_settings": act_follow_settings})


def follow_file(path):
    """/follow/... -> a file from the follow folder (the camera page)."""
    from urllib.parse import unquote
    name = unquote(path.split("?")[0][len("/follow/"):]) or "index.html"
    f = os.path.normpath(os.path.join(FOLLOW_DIR, name))
    types = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8", ".css": "text/css",
             ".json": "application/json", ".png": "image/png", ".jpg": "image/jpeg"}
    ext = os.path.splitext(f)[1]
    if f.startswith(FOLLOW_DIR + os.sep) and ext in types and os.path.isfile(f):
        with open(f, "rb") as fh: return fh.read(), types[ext]
    return None, None


# ---------------------------------------------------------------- web server
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"): return self.send(200, PAGE.replace("__DEMO__", "true" if DEMO else "false"), "text/html; charset=utf-8")
        if self.path == "/follow":
            self.send_response(301); self.send_header("Location", "/follow/"); self.end_headers(); return
        if self.path.startswith("/follow/"):
            data, ctype = follow_file(self.path)
            if data is not None: return self.send(200, data, ctype)
        if self.path == "/model":
            f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hardware", "viewer", "vb11.html")
            if os.path.isfile(f):
                with open(f, "rb") as fh: return self.send(200, fh.read(), "text/html; charset=utf-8")
        if self.path.startswith("/files/"):
            from urllib.parse import unquote
            rel = unquote(self.path[7:]).replace("\\", "/")
            base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hardware", "stl"))
            f = os.path.normpath(os.path.join(base, rel))
            if f.startswith(base) and os.path.isfile(f) and f.endswith((".stl", ".3mf")):
                with open(f, "rb") as fh: data = fh.read()
                self.send_response(200); self.send_header("Content-Type", "model/stl"); self.send_header("Content-Length", str(len(data)))
                self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(f)}"'); self.end_headers(); return self.wfile.write(data)
        if self.path.startswith("/img/"):
            name = os.path.basename(self.path[5:])
            f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app_img", name)
            if name.endswith((".jpg", ".png")) and os.path.isfile(f):
                with open(f, "rb") as fh: return self.send(200, fh.read(), "image/jpeg" if name.endswith(".jpg") else "image/png")
        self.send(404, "{}")

    def do_POST(self):
        name = self.path.rsplit("/", 1)[-1]
        if name not in ACTIONS and name not in ACTIONS_JOBS: return self.send(404, json.dumps({"error": "unknown action"}))
        n = int(self.headers.get("Content-Length") or 0)
        q = json.loads(self.rfile.read(n) or b"{}")
        try:
            if name in ACTIONS_JOBS:
                out = ACTIONS_JOBS[name](q)
                return self.send(200, json.dumps(out))
            if name == "torque" and not q.get("on"):
                stop_worker()
            elif busy() and name not in ("ports",):
                raise BusError(f"Busy with {W['mode']}. Press Stop first.")
            with LOCK:
                out = ACTIONS[name](q)
            self.send(200, json.dumps(out))
        except BusError as e:
            self.send(200, json.dumps({"error": str(e)}))
        except Exception as e:
            self.send(200, json.dumps({"error": f"{type(e).__name__}: {e}"}))


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bunny Arm</title>
<style>
:root{--bg:#f4f2ee;--card:#fff;--ink:#1d1c1a;--mute:#6f6b64;--line:#e3dfd8;--ok:#1f8a4c;--okbg:#e5f4ea;--warn:#a86a00;--warnbg:#fbf0d9;--bad:#c0392b;--badbg:#fbe6e3;--accent:#1f5fa8;--accentbg:#e6eef8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
header{position:sticky;top:0;z-index:5;background:#1d1c1a;color:#fff;padding:10px 18px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
header h1{font-size:17px;margin:0 12px 0 0;letter-spacing:.2px}header .sp{flex:1}
select,button{font:inherit}#port{max-width:250px}select{padding:6px 8px;border-radius:7px;border:1px solid #555;background:#2b2a27;color:#fff}
button{cursor:pointer;border:1px solid var(--line);background:#fff;color:var(--ink);padding:7px 13px;border-radius:8px}
button:hover{border-color:#bbb}button:disabled{opacity:.45;cursor:default}
button.pri{background:var(--accent);border-color:var(--accent);color:#fff}button.danger{background:var(--bad);border-color:var(--bad);color:#fff;font-weight:600}
.pill{font-size:12.5px;padding:3px 10px;border-radius:99px;background:#333;color:#ddd}.pill.ok{background:var(--ok);color:#fff}.pill.bad{background:var(--bad);color:#fff}
main{max-width:1060px;margin:0 auto;padding:20px;display:grid;grid-template-columns:230px 1fr;gap:20px}
nav{position:sticky;top:70px;align-self:start}nav ol{list-style:none;margin:0;padding:0}
nav li{display:flex;gap:10px;align-items:center;padding:9px 10px;border-radius:9px;cursor:pointer;color:var(--mute)}
nav li.cur{background:var(--card);color:var(--ink);font-weight:600;box-shadow:0 1px 2px #0001}
nav .dot{width:22px;height:22px;border-radius:50%;border:2px solid var(--line);display:grid;place-items:center;font-size:12px;flex:none;background:#fff}
nav li.done .dot{background:var(--ok);border-color:var(--ok);color:#fff}nav li.fail .dot{background:var(--bad);border-color:var(--bad);color:#fff}
section{display:none;background:var(--card);border-radius:14px;padding:22px 24px;box-shadow:0 1px 3px #0001}section.cur{display:block}
h2{margin:0 0 4px;font-size:20px}.lead{color:var(--mute);margin:0 0 18px}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:12px 0}
.msg{padding:11px 14px;border-radius:10px;margin:12px 0}.msg.ok{background:var(--okbg);color:#14532d}.msg.bad{background:var(--badbg);color:#7a1d12}.msg.warn{background:var(--warnbg);color:#6b4500}.msg.info{background:var(--accentbg);color:#173d6b}
.chips{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:14px 0}
.chip{border:2px solid var(--line);border-radius:12px;padding:12px;text-align:center}.chip b{display:block;font-size:16px}.chip small{color:var(--mute)}
.chip.ok{border-color:var(--ok);background:var(--okbg)}.chip.bad{border-color:var(--bad);background:var(--badbg)}
table{width:100%;border-collapse:collapse;margin:10px 0}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line)}th{font-size:12.5px;color:var(--mute);font-weight:600;text-transform:uppercase;letter-spacing:.4px}
td.ok{color:var(--ok);font-weight:600}td.bad{color:var(--bad);font-weight:700}td.warn{color:var(--warn);font-weight:600}
.check{display:flex;gap:12px;align-items:flex-start;padding:12px 0;border-bottom:1px solid var(--line)}.check:last-child{border:0}
.check input{width:20px;height:20px;margin-top:2px;flex:none}.check b{display:block}.check span{color:var(--mute);font-size:14px}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:8px;overflow:hidden}.seg button{border:0;border-radius:0;border-right:1px solid var(--line);padding:6px 11px}.seg button:last-child{border-right:0}
.seg button.on{background:var(--ink);color:#fff}.seg button.on.g{background:var(--ok)}.seg button.on.r{background:var(--bad)}.seg button.on.y{background:var(--warn)}
.joint{border:1px solid var(--line);border-radius:12px;padding:14px;margin:10px 0}.joint h3{margin:0 0 8px;font-size:16px;display:flex;gap:10px;align-items:center}
.res{font-size:13.5px;color:var(--mute)}.spin{display:inline-block;width:14px;height:14px;border:2px solid #bbb;border-top-color:var(--accent);border-radius:50%;animation:s 0.8s linear infinite;vertical-align:-2px}@keyframes s{to{transform:rotate(360deg)}}
.nav2{display:flex;justify-content:space-between;margin-top:22px;padding-top:16px;border-top:1px solid var(--line)}
pre{background:#f6f5f2;border-radius:10px;padding:12px;white-space:pre-wrap;font-size:13px}
#followMode iframe{display:block;width:100%;height:1400px;border:0;background:#ecebe6}
#followMode.away{display:block!important;position:fixed;left:-20000px;top:0;width:1200px;height:900px;overflow:hidden}
.cx{position:relative;margin-left:auto}#cxBtn{background:#2b2a27;color:#fff;border:1px solid #555;border-radius:8px;padding:6px 12px;font-weight:600;white-space:nowrap}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;background:#888;margin-right:4px;vertical-align:0}.dot.ok{background:#2fbf64}.dot.bad{background:var(--bad)}.dot.wait{background:#e0a020}
#cxPanel{position:absolute;right:0;top:calc(100% + 8px);width:380px;max-width:92vw;background:#fff;color:#1d1c1a;border:1px solid var(--line);border-radius:12px;box-shadow:0 8px 30px rgba(0,0,0,.25);padding:14px;z-index:20;font-size:14px}
#cxPanel h4{margin:0 0 6px;font-size:13px;letter-spacing:.06em;text-transform:uppercase;color:#777}#cxPanel .st{font-weight:600;margin-bottom:4px}#cxPanel .why{color:#8a3b12;font-size:13px;margin:4px 0 8px;line-height:1.35}
#cxPanel .row{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}#cxPanel button{padding:5px 10px}#cxPanel hr{border:0;border-top:1px solid var(--line);margin:12px 0}
#cxPanel .dev{display:flex;align-items:center;gap:8px;padding:6px 0;border-top:1px solid #eee}#cxPanel .dev b{flex:1}#cxPanel .dev small{color:#777}#cxPanel .note{color:#777;font-size:12.5px;line-height:1.35}
#fwLog{background:#141414;color:#d8d8d8;font:12px/1.4 ui-monospace,Consolas,monospace;padding:10px;border-radius:8px;max-height:420px;overflow:auto;white-space:pre-wrap}
.tabs{display:inline-flex;background:#2b2a27;border-radius:9px;padding:3px}.tabs button{background:transparent;border:0;color:#bbb;padding:6px 14px;border-radius:7px}.tabs button.on{background:#fff;color:#1d1c1a;font-weight:600}
#buildMode .bimg{width:100%;border-radius:12px;background:#f1efea;margin:4px 0 14px;max-height:420px;object-fit:contain}
.blist{margin:6px 0;padding:0;list-style:none}.blist li{display:flex;gap:12px;align-items:flex-start;padding:9px 0;border-bottom:1px solid var(--line)}.blist li:last-child{border:0}
.blist input{width:20px;height:20px;margin-top:1px;flex:none}.blist li.ticked span{color:var(--mute);text-decoration:line-through}
.hw{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}.hw span{font-size:13px;background:#f1efea;border-radius:99px;padding:4px 11px}
.act{border:2px solid var(--accent);background:var(--accentbg);border-radius:12px;padding:12px 14px;margin:14px 0}.act b{display:block;margin-bottom:6px;color:#173d6b}
.act .out{font-size:14px;margin-top:6px}.note{background:var(--warnbg);color:#6b4500;border-radius:10px;padding:10px 13px;margin:12px 0}
.prog{height:6px;background:var(--line);border-radius:9px;margin:10px 0 14px;overflow:hidden}.prog i{display:block;height:100%;background:var(--ok)}
#moveMode{display:block;max-width:900px}#moveMode section{display:block;margin-bottom:18px}
.bar{position:relative;height:18px;background:#f1efea;border-radius:6px;overflow:hidden}.bar .rng{position:absolute;top:0;bottom:0;background:#bfe3cc}.bar .now{position:absolute;top:-2px;bottom:-2px;width:3px;background:var(--ink)}.bar .sv{position:absolute;top:0;bottom:0;border-left:2px dashed var(--ok);border-right:2px dashed var(--ok)}
input[type=text]{font:inherit;padding:7px 10px;border:1px solid var(--line);border-radius:8px}
.big{font-size:22px;font-weight:700}
#hdRows .bar .mk{position:absolute;top:0;bottom:0;width:2px;background:var(--ok)}#hdRows .bar .mk.z{background:var(--accent)}#hdRows button{padding:4px 9px}
@media(max-width:760px){main{grid-template-columns:1fr}nav{position:static}.chips{grid-template-columns:repeat(2,1fr)}}
</style></head><body>
<header>
  <h1>🐰 Bunny Arm</h1><span class="tabs"><button data-mode="build" class="on">Build</button><button data-mode="check">Check</button><button data-mode="move">Move</button><button data-mode="follow">Follow</button><button data-mode="poses">Poses</button><button data-mode="fw">Head code</button></span>
  <label title="The arm's servo bus adapter (USB). The head is in Connections on the right.">Arm port <select id="port"></select></label><button id="refreshPorts" style="background:#2b2a27;color:#fff;border-color:#555">↻</button>
  <span id="conn" class="pill">not checked</span>
  <a href="/model" target="_blank" style="color:#fff;text-decoration:none;border:1px solid #555;border-radius:8px;padding:6px 12px">3D model ↗</a>
<span class="sp"></span>
  <button id="lockAll" title="Locks every joint where it is now (40% torque)" style="background:#2b2a27;color:#fff;border-color:#555">🔒 Lock all</button><button class="danger" id="estop" title="Turns torque off on J1-J4">■ Torque OFF</button>
  <span class="cx"><button id="cxBtn" title="The head's Bluetooth link and the arm's port"><i class="dot"></i> Head: … ▾</button><div id="cxPanel" hidden></div></span>
</header>
<main id="buildMode">
<nav><div class="res" id="bprogTxt"></div><div class="prog"><i id="bprog"></i></div><ol id="bsteps"></ol></nav>
<div><section class="cur" id="bcard"></section></div>
</main>
<main id="moveMode" style="display:none">
<section>
  <h2>Safe range</h2>
  <p class="lead">Teach the arm how far each joint may go. Torque goes off; you move each joint by hand to both of its safe ends. Saved ranges keep every move and playback inside them (50 steps in from each end).</p>
  <div class="row"><button class="pri" id="swStart">Start (torque off)</button><button id="swSave" disabled>Save safe range</button><button id="swCancel" disabled>Cancel</button><span id="swInfo" class="res"></span></div>
  <table><thead><tr><th>Joint</th><th style="width:45%">Travel seen (0 … 4095)</th><th>Now</th><th>Min</th><th>Max</th><th>Saved</th></tr></thead><tbody id="swRows"></tbody></table>
  <div id="swMsg"></div>
</section>
<section id="headRange">
  <h2>Head safe range</h2>
  <p class="lead">J5 (head roll) and the ears are small servos that can't report where they are, so you step them with the buttons instead of moving them by hand. Find both ends and the middle, then Save: the head keeps the range (even after power-off) and never goes past it. Arm Doctor connects to the head by itself, and the Follow page can stay open: its camera leaves the head alone for a few seconds after each step.</p>
  <div class="row"><span class="res">Head:</span><span id="hdStat" class="res">looking for BunnyHead…</span><span class="res">(Connections, at the right end of the top bar, to scan or connect)</span></div>
  <table><thead><tr><th>Joint</th><th style="width:34%">Servo (0 … 180°)</th><th>Now</th><th>Step</th><th>Set</th><th>Saved</th></tr></thead><tbody id="hdRows"></tbody></table>
  <div class="row"><button class="pri" id="hdSave" disabled>Save head range</button><button id="hdTest" disabled>Test: end, straight, other end</button><button id="hdCancel" disabled>Cancel (back to saved)</button></div>
  <div id="hdMsg"></div>
</section>
<section>
  <h2>Record a move</h2>
  <p class="lead">Torque goes off. Pose the arm by hand while it records (20 per second, up to 60 s). Move slowly: playback copies your speed exactly.</p>
  <div class="row"><label><input type="checkbox" id="recFeel" checked> Feel the limits (the motor gives a gentle push back at the edge)</label></div>
  <table><thead><tr><th>Joint</th><th style="width:50%">Safe range</th><th>Now</th><th>Status</th></tr></thead><tbody id="recRows"></tbody></table>
  <div class="row"><label>Name <input type="text" id="recName" value="wave1" size="14"></label><button class="pri" id="recStart">● Start recording</button><button id="recStop" disabled>■ Stop &amp; save</button><span class="big" id="recT"></span></div>
  <div id="recMsg"></div>
</section>
<section>
  <h2>Play back</h2>
  <p class="lead">The arm first moves slowly to the starting pose, then plays the recording. Keep hands clear. Stop or ■ Torque OFF stops it at once.</p>
  <div class="row"><select id="playSel" style="background:#fff;color:#1d1c1a;border-color:var(--line)"></select>
    <label>Strength <select id="playLim" style="background:#fff;color:#1d1c1a;border-color:var(--line)"><option value="40">40% (safe)</option><option value="60">60% (if J2 can't lift)</option></select></label>
    <button class="pri" id="playGo">▶ Play</button><button class="danger" id="playStop">■ Stop</button><button id="filesRefresh">↻</button></div>
  <div id="playMsg"></div>
</section>
</main>
<div id="followMode" style="display:none"></div>
<main id="posesMode" style="display:none">
<section>
  <h2>Poses</h2>
  <p class="lead">Press <b>Go</b> and the arm glides there (into and out of Fold through Bunny). <b>Teach</b> turns the torque off so you can set the pose by hand, then saves what the arm reads, over that pose or as a new one. Every move goes through Arm Doctor's safety: each joint stays inside its saved safe range (anything past it is held at the edge and shown here), the servos' own speed and acceleration limits, and the watchdog. A taught pose outside the safe range is refused.</p>
  <table><thead><tr><th>Pose</th><th>J1 · J2 · J3 · J4 (°)</th><th></th></tr></thead><tbody id="pzRows"></tbody></table>
  <div class="row"><label>Speed <select id="pzSpeed"><option value="safe">Safe (up to ~35°/s)</option><option value="normal">Normal (up to ~70°/s)</option><option value="fast">Fast (up to ~130°/s)</option></select></label><span class="res">for poses, animations, dance, Blender and the Follow tab. Every move stays inside the safe ranges.</span></div>
  <div class="row"><button id="pzNew">+ Teach a new pose</button><button id="pzRelease">Stop (glide upright and hold)</button><span id="pzState" class="res"></span></div>
  <div id="pzTeach" hidden style="margin-top:10px;padding:12px;border:2px solid var(--warn,#e0a020);border-radius:10px">
    <b>Teach mode: torque is off and the arm is limp. Hold it.</b> Set the pose by hand, then save. <span id="pzTeachName"></span>
    <div class="row"><button class="pri" id="pzTeachSave">Save over this pose</button><input type="text" id="pzTeachNew" placeholder="or a new name" size="14"><button id="pzTeachSaveNew">Save as new</button><button id="pzTeachCancel">Cancel</button></div>
  </div>
  <div id="pzMsg"></div>
</section>
<section>
  <h2>Animations</h2>
  <p class="lead">Recordings in <code>software/recordings</code> (yours, plus the ones exported from the Blender rig). Arm Doctor checks the whole recording against the safe ranges before the first move, then plays it at the servos' safe speed. The Follow tab's ✦ Play demo plays the showcase with the head.</p>
  <div class="row"><select id="pzRec" style="background:#fff;color:#1d1c1a;border-color:var(--line)"></select><button class="pri" id="pzPlay">Play</button><button id="pzStop">Stop</button></div>
  <div id="pzRecMsg"></div>
</section>
<section>
  <h2>Dance</h2>
  <p class="lead">Bunny dances to the beat from the microphone (hold it near the speaker, or play music on the laptop), or to a set tempo. Small hops, butt wiggles and base turns from the Bunny pose, faces on the head and the gripper on the beat. Moves stay small and go through the same safety as everything else; the head gets at most one command per beat, so its 5 V isn't pulled by everything at once.</p>
  <div class="row"><label>Beat from <select id="dzSrc" style="background:#fff;color:#1d1c1a;border-color:var(--line)"><option value="mic">Microphone</option><option value="bpm">Set tempo</option></select></label>
    <label>Tempo <input type="number" id="dzBpm" value="100" min="60" max="160" style="width:64px"> BPM</label>
    <label>Size <select id="dzSize" style="background:#fff;color:#1d1c1a;border-color:var(--line)"><option value="0.6">small</option><option value="1" selected>medium</option><option value="1.4">big</option></select></label></div>
  <div class="row" id="dzMoves"></div>
  <div class="row"><button class="pri" id="dzGo">♪ Dance</button><button id="dzStop">Stop</button><span id="dzState" class="res"></span><span id="dzBeat" style="display:inline-block;width:14px;height:14px;border-radius:50%;background:#ccc"></span></div>
  <div id="dzMsg"></div>
</section>
<section>
  <h2>Blender live link</h2>
  <p class="lead">Animate the rig in Blender and the real arm follows. Open <code>hardware/blender/bunny_arm_rig.blend</code> in Blender 4.2 or newer and press <b>Allow Execution</b>, then use the <b>Bunny Arm</b> tab in the 3D view's sidebar (N): <b>Start live link</b>, pose the rig or <b>Play on the arm</b>, <b>Check action</b>, <b>Send to Arm Doctor</b> (it shows up under Animations). The rig's bones are held to the same safe ranges as the arm, and Blender only sends angles to Arm Doctor, so the same limits, speeds and watchdog apply. Steps: <code>docs/blender.md</code>.</p>
  <div class="row"><span class="res">Now:</span><span id="blState" class="res">–</span></div>
</section>
</main>
<main id="fwMode" style="display:none"><section>
  <h2>Head code (over USB)</h2>
  <p class="lead">Uploads <code>firmware/head/BunnyHead/BunnyHead.ino</code> from this repo to the head through its own USB-C cable, with the Arduino tools already on this laptop (from Arduino IDE 2). Bluetooth isn't used. Plug the head's USB-C into the laptop first. The head restarts after the upload, and Arm Doctor reconnects its Bluetooth by itself.</p>
  <div class="row"><label>Head's USB port <select id="fwPort" style="background:#fff;color:#1d1c1a;border-color:var(--line)"></select></label><button id="fwRefresh">↻</button>
    <label>Board <select id="fwBoard" style="background:#fff;color:#1d1c1a;border-color:var(--line)"><option value="XIAO_ESP32C5">XIAO ESP32-C5 (the build)</option><option value="XIAO_ESP32S3">XIAO ESP32-S3</option></select></label></div>
  <div class="row"><button class="pri" id="fwGo">Upload to the head</button><span id="fwState" class="res"></span></div>
  <div id="fwMsg"></div>
  <pre id="fwLog" hidden></pre>
</section></main>
<main id="checkMode" style="display:none">
<nav><ol id="steps"></ol></nav>
<div>

<section data-step="0">
  <h2>1. Connect the adapter</h2>
  <p class="lead">Find the servo adapter on the laptop. Nothing moves in this step.</p>
  <div class="check"><input type="checkbox" data-k="close_other"><div><b>Close other programs using the port</b><span>Codex runs, the Arduino IDE and the Feetech tool. Only one program can use the COM port at a time.</span></div></div>
  <div class="check"><input type="checkbox" data-k="usb"><div><b>USB cable from the adapter to the laptop</b><span>The adapter shows up as CH343 (or CH340 / USB-SERIAL).</span></div></div>
  <div class="row"><button class="pri" id="findPort">Find adapter</button></div>
  <div id="portMsg"></div>
  <div class="nav2"><span></span><button class="pri" data-next>Next: find servos →</button></div>
</section>

<section data-step="1">
  <h2>2. Find the servos</h2>
  <p class="lead">Ask IDs 1–20 to answer. Nothing moves in this step.</p>
  <div class="row"><button class="pri" id="scan">Scan the bus</button><span id="scanBusy"></span></div>
  <div class="chips" id="chips"></div>
  <div id="scanMsg"></div>
  <div id="trouble" style="display:none">
    <h3 style="margin:18px 0 4px">Work down this list. Re-scan after each one.</h3>
    <div class="check"><input type="checkbox" data-k="t_light"><div><b>Power light on the adapter</b><span>With 12 V plugged in, is a light on? No light = no power reaching the board: plug, supply or jack.</span></div></div>
    <div class="check"><input type="checkbox" data-k="t_jump"><div><b>Both jumper caps on B</b><span>On A the adapter talks to its pin header instead of USB, and nothing answers.</span></div></div>
    <div class="check"><input type="checkbox" data-k="t_cable"><div><b>Reseat the adapter → J1 cable</b><span>Unplug 12 V. Pull both plugs out and push them back until they click. Plug 12 V back in.</span></div></div>
    <div class="check"><input type="checkbox" data-k="t_plug"><div><b>Wiggle the barrel plug while scanning</b><span>If servos appear for a moment, the plug's centre pin is the wrong size for the jack.</span></div></div>
    <div class="check"><input type="checkbox" data-k="t_supply"><div><b>Try the old 12 V 2 A supply</b><span>If that works, the new supply's plug is the problem, not the arm.</span></div></div>
    <div class="check"><input type="checkbox" data-k="t_port"><div><b>Use a different servo socket on the adapter</b><span>Move the J1 cable to another socket.</span></div></div>
    <div class="check"><input type="checkbox" data-k="t_one"><div><b>One servo alone</b><span>Unplug the chain. Plug a single servo straight into the adapter and scan. Then each of the 4 in turn. One answers alone but not in the chain = a bad cable or servo further along.</span></div></div>
    <div class="row"><button class="pri" id="rescan">Re-scan</button><button id="wide">Deep scan (all IDs, 4 baud rates, ~30 s)</button><span id="wideBusy"></span></div>
    <div id="wideMsg"></div>
  </div>
  <div class="nav2"><button data-prev>← Back</button><button class="pri" data-next>Next: readings →</button></div>
</section>

<section data-step="2">
  <h2>3. Readings</h2>
  <p class="lead">Voltage, temperature and load from each servo. Nothing moves.</p>
  <div class="row"><button class="pri" id="read">Read now</button><label><input type="checkbox" id="auto"> Live (every second)</label></div>
  <table><thead><tr><th>Joint</th><th>Position</th><th>Volts</th><th>Temp</th><th>Load</th><th>Status</th></tr></thead><tbody id="readings"></tbody></table>
  <div id="readMsg"></div>
  <div class="nav2"><button data-prev>← Back</button><button class="pri" data-next>Next: hand check →</button></div>
</section>

<section data-step="3">
  <h2>4. Hand check</h2>
  <p class="lead">Torque off, then turn each joint slowly by hand from end to end. You're feeling for damaged gears.</p>
  <div class="row"><button class="pri" id="relax">Torque off (arm goes limp)</button><span id="relaxMsg"></span></div>
  <div id="handRows"></div>
  <div class="nav2"><button data-prev>← Back</button><button class="pri" data-next>Next: move check →</button></div>
</section>

<section data-step="4">
  <h2>5. Move check</h2>
  <p class="lead">Each joint moves a little each way at 40% torque, then back to centre. Keep hands clear of the joint you're testing.</p>
  <div class="msg warn">Start with J4 (wrist), then J3, J2, J1. If anything jams or buzzes, press <b>■ Torque OFF</b> at the top.</div>
  <div id="moveRows"></div>
  <div class="nav2"><button data-prev>← Back</button><button class="pri" data-next>Next: report →</button></div>
</section>

<section data-step="5">
  <h2>6. Report</h2>
  <p class="lead">What's healthy, what to watch, what to replace with the spare (ID 5).</p>
  <div class="row"><button class="pri" id="finalRead">Take final reading</button><button id="copy">Copy report</button></div>
  <table><thead><tr><th>Joint</th><th>Answers</th><th>Volts</th><th>Temp start → end</th><th>Hand</th><th>Moves</th><th>Verdict</th></tr></thead><tbody id="report"></tbody></table>
  <div id="repMsg"></div>
  <div class="nav2"><button data-prev>← Back</button><span></span></div>
</section>

</div></main>
<script>
const DEMO = __DEMO__;
const J=[1,2,3,4], NAME={1:"J1 base",2:"J2 shoulder",3:"J3 elbow",4:"J4 wrist"};
const STEPS=["Connect","Find servos","Readings","Hand check","Move check","Report"];
const S={step:0,found:null,first:null,last:null,hand:{},moves:{},smooth:{},stepState:{}};
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
function save(){try{localStorage.setItem("armdoctor",JSON.stringify({checks:Object.fromEntries($$("[data-k]").map(c=>[c.dataset.k,c.checked])),port:$("#port").value}))}catch(e){}}
function load(){try{const d=JSON.parse(localStorage.getItem("armdoctor")||"{}");for(const[k,v]of Object.entries(d.checks||{})){const c=$(`[data-k="${k}"]`);if(c)c.checked=v}return d}catch(e){return{}}}
async function api(name,body={}){const r=await fetch("/api/"+name,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({port:$("#port").value,...body})});return r.json()}
const msg=(el,kind,html)=>{$(el).innerHTML=html?`<div class="msg ${kind}">${html}</div>`:""};
function conn(kind,text){const p=$("#conn");p.className="pill "+(kind||"");p.textContent=text}
function mark(i,st){S.stepState[i]=st;drawNav()}
function drawNav(){$("#steps").innerHTML=STEPS.map((s,i)=>`<li class="${i==S.step?"cur":""} ${S.stepState[i]||""}" data-go="${i}"><span class="dot">${S.stepState[i]=="done"?"✓":S.stepState[i]=="fail"?"!":i+1}</span>${s}</li>`).join("");$$("[data-go]").forEach(li=>li.onclick=()=>go(+li.dataset.go))}
function go(i){S.step=Math.max(0,Math.min(5,i));$$("section[data-step]").forEach(s=>s.classList.toggle("cur",+s.dataset.step==S.step));drawNav();if(S.step==5)drawReport();window.scrollTo(0,0)}
$$("[data-next]").forEach(b=>b.onclick=()=>go(S.step+1));$$("[data-prev]").forEach(b=>b.onclick=()=>go(S.step-1));
$$("[data-k]").forEach(c=>c.onchange=save);

async function ports(auto){
  const d=await api("ports"), sel=$("#port"), keep=load().port;
  sel.innerHTML=d.ports.map(p=>`<option value="${p.device}">${p.device} — ${p.desc}${p.kind=="head"?" (the head's USB, not the arm)":p.kind=="arm"?" (servo adapter)":""}</option>`).join("")||"<option value=''>no ports</option>";
  const ad=d.ports.find(p=>p.adapter); if(keep&&d.ports.some(p=>p.device==keep))sel.value=keep; else{const o=d.ports.find(p=>p.kind!="head");if(o)sel.value=o.device} if(ad)sel.value=ad.device;
  if(!d.ports.length){conn("bad","no ports");msg("#portMsg","bad","Windows doesn't see any COM port. Check the USB cable, try another USB port, or another cable (some are charge-only).");mark(0,"fail");return}
  if(ad){conn("ok",ad.device+" · adapter");msg("#portMsg","ok",`Found the servo adapter on <b>${ad.device}</b> (${ad.desc}).`);mark(0,"done")}
  else{conn("",sel.value);msg("#portMsg","warn","Ports found, but none looks like the CH343 adapter. Pick the right one in the Port menu at the top, or check the adapter's USB cable.")}
  save();
}
$("#findPort").onclick=()=>ports(); $("#refreshPorts").onclick=()=>ports(); $("#port").onchange=()=>{conn("",$("#port").value);save()};

async function scan(){
  $("#scanBusy").innerHTML='<span class="spin"></span> scanning…';
  const d=await api("scan"); $("#scanBusy").innerHTML="";
  if(d.error){$("#chips").innerHTML="";S.found=null;msg("#scanMsg","bad",d.error);$("#trouble").style.display="block";mark(1,"fail");return}
  S.found=d.found;
  $("#chips").innerHTML=J.map(i=>{const f=d.found[i];return `<div class="chip ${f?"ok":"bad"}"><b>${NAME[i]}</b><small>${f?"answers · pos "+f.pos:"no answer"}</small></div>`}).join("");
  const got=J.filter(i=>d.found[i]), extra=Object.keys(d.found).map(Number).filter(i=>!J.includes(i));
  let h="";
  if(got.length==4){h="All 4 servos answer. The bus is fine.";msg("#scanMsg","ok",h+(extra.length?` (Also found ID ${extra.join(", ")}.)`:""));$("#trouble").style.display="none";mark(1,"done");conn("ok",$("#port").value+" · 4 servos");return}
  $("#trouble").style.display="block";mark(1,"fail");
  if(!got.length){msg("#scanMsg","bad","<b>No servo answers.</b> The laptop reaches the adapter, but nothing on the bus replies. That's power or the first cable, almost never all 4 servos at once. Work down the list below."+(extra.length?`<br>Note: found unexpected ID(s) ${extra.join(", ")}.`:""));return}
  const miss=J.filter(i=>!d.found[i]), firstMiss=miss[0];
  msg("#scanMsg","warn",`<b>${got.length} of 4 answer.</b> Missing: ${miss.map(i=>NAME[i]).join(", ")}. On a chain, the break is usually in the cable <b>just before ${NAME[firstMiss]}</b> (from ${NAME[firstMiss-1]||"the adapter"}). Reseat or swap that cable first.`);
}
$("#scan").onclick=scan; $("#rescan").onclick=scan;
$("#wide").onclick=async()=>{$("#wideBusy").innerHTML='<span class="spin"></span> deep scan, about 30 s…';const d=await api("widescan");$("#wideBusy").innerHTML="";
  if(d.error)return msg("#wideMsg","bad",d.error);
  if(!d.hits.length)return msg("#wideMsg","bad","Nothing answers at any ID or speed. That rules out IDs and settings: it's hardware (power, jack, jumpers, cable, or a shorted servo). Try “One servo alone”.");
  msg("#wideMsg","warn","Found: "+d.hits.map(h=>`ID ${h.id} @ ${h.baud} baud`).join(", ")+". Anything not at 1000000 baud or not ID 1–4 has wrong settings. Tell Claude what this shows.")};

function rowStatus(r){if(!r)return["bad","no answer"];if(r.err)return["bad",r.err];if(r.volt<11)return["bad","low voltage"];if(r.temp>45)return["bad","hot"];if(r.temp>40)return["warn","warm"];return["ok","OK"]}
async function read(into){const d=await api("status");if(d.error){msg("#readMsg","bad",d.error);return null}
  $("#readings").innerHTML=J.map(i=>{const r=d.rows[i],[k,t]=rowStatus(r);return `<tr><td>${NAME[i]}</td><td>${r?r.pos:"–"}</td><td class="${r&&r.volt<11?"bad":""}">${r?r.volt.toFixed(1)+" V":"–"}</td><td class="${r&&r.temp>45?"bad":r&&r.temp>40?"warn":""}">${r?r.temp+" °C":"–"}</td><td>${r?r.load:"–"}</td><td class="${k}">${t}</td></tr>`}).join("");
  const bad=J.filter(i=>rowStatus(d.rows[i])[0]=="bad");msg("#readMsg",bad.length?"bad":"ok",bad.length?"Problem on "+bad.map(i=>NAME[i]).join(", ")+". Fix that before moving anything.":"All readings normal.");
  mark(2,bad.length?"fail":"done"); if(into)S[into]=d.rows; if(!S.first)S.first=d.rows; return d.rows}
$("#read").onclick=()=>read(); let timer=null; $("#auto").onchange=e=>{clearInterval(timer);if(e.target.checked)timer=setInterval(()=>read(),1000)};

function seg(id,opts,cur,cb){return `<span class="seg" id="${id}">${opts.map(([v,l,c])=>`<button data-v="${v}" class="${cur==v?"on "+c:""}">${l}</button>`).join("")}</span>`}
function drawHand(){$("#handRows").innerHTML=J.map(i=>`<div class="joint"><h3>${NAME[i]}</h3>${seg("h"+i,[["smooth","Smooth","g"],["notchy","Notchy","y"],["grinding","Grinding","r"],["clicking","Clicking","r"]],S.hand[i])}</div>`).join("");
  J.forEach(i=>$$(`#h${i} button`).forEach(b=>b.onclick=()=>{S.hand[i]=b.dataset.v;drawHand();if(J.every(j=>S.hand[j]))mark(3,J.some(j=>["grinding","clicking"].includes(S.hand[j]))?"fail":"done")}))}
$("#relax").onclick=async()=>{const d=await api("torque",{on:false});$("#relaxMsg").textContent=d.error||(d.errors.length?d.errors.join("; "):"Torque is off. Move each joint by hand.")};
$("#lockAll").onclick=async()=>{const d=await api("hold");const n=d.held?Object.keys(d.held).length:0;conn(d.error||!n?"bad":"ok",d.error?"lock FAILED":n?`🔒 ${n} joint${n>1?"s":""} locked`:"nothing to lock")};
$("#estop").onclick=async()=>{const d=await api("torque",{on:false});conn(d.error?"bad":"ok",d.error?"torque off FAILED":"torque OFF")};

function drawMoves(){$("#moveRows").innerHTML=[4,3,2,1].map(i=>{const m=S.moves[i]||{};const f=p=>m[p]?`${m[p].reached?"✓":"✗"} ${m[p].pos??"–"}${m[p].errors&&m[p].errors.length?" ("+m[p].errors.join("; ")+")":""}`:"–";
  return `<div class="joint"><h3>${NAME[i]}</h3><div class="row"><button data-mv="${i}:1900">← 1900</button><button data-mv="${i}:2200">2200 →</button><button class="pri" data-mv="${i}:2048">Centre 2048</button><span class="res" id="mvb${i}"></span></div>
  <div class="res">1900: ${f(1900)} · 2200: ${f(2200)} · centre: ${f(2048)}</div>
  <div class="row">Moved smoothly, no noise? ${seg("s"+i,[["yes","Yes","g"],["no","No","r"]],S.smooth[i])}</div></div>`}).join("");
  $$("[data-mv]").forEach(b=>b.onclick=async()=>{const[i,p]=b.dataset.mv.split(":").map(Number);$("#mvb"+i).innerHTML='<span class="spin"></span> moving, hands clear…';
    const d=await api("move",{id:i,pos:p});if(d.error){$("#mvb"+i).textContent=d.error;return}S.moves[i]=S.moves[i]||{};S.moves[i][p]=d;drawMoves();checkMoves()});
  J.forEach(i=>$$(`#s${i} button`).forEach(b=>b.onclick=()=>{S.smooth[i]=b.dataset.v;drawMoves();checkMoves()}))}
// move result per joint: "ok" | "missed" (didn't reach a target) | "error" (servo error) | "noisy" (you said no) | "unfinished"
function moveState(i){const m=S.moves[i]||{},ps=[1900,2200,2048];
  if(ps.some(p=>m[p]&&(m[p].errors||[]).length))return"error";
  if(S.smooth[i]=="no")return"noisy";
  if(!ps.every(p=>m[p])||!S.smooth[i])return"unfinished";
  if(!ps.every(p=>m[p].reached))return"missed";
  return"ok"}
function moveText(i){const m=S.moves[i]||{},st=moveState(i);
  const det=[1900,2200,2048].map(p=>m[p]?`${p==2048?"c":p}:${m[p].reached?"✓":"✗"+(m[p].pos??"?")}`:`${p==2048?"c":p}:–`).join(" ");
  return {ok:"ok",missed:"missed target",error:"servo error",noisy:"noisy",unfinished:"not finished"}[st]+" ("+det+")"}
function moveOk(i){return moveState(i)=="ok"}
function checkMoves(){if(J.every(i=>moveState(i)!="unfinished"))mark(4,J.every(moveOk)?"done":"fail")}

function verdict(i){const a=S.found?!!S.found[i]:null,r=(S.last||S.first||{})[i],h=S.hand[i],ms=moveState(i);
  if(a===false)return["bad","REPLACE: doesn't answer"];
  if(r&&rowStatus(r)[0]=="bad")return["bad","CHECK: "+rowStatus(r)[1]];
  if(["grinding","clicking"].includes(h))return["bad","REPLACE: "+h];
  if(ms=="error")return["bad","REPLACE: servo error"];
  if(ms=="noisy")return["warn","WATCH: noisy move"];
  if(ms=="missed")return["warn","WATCH: missed a target"];
  if(h=="notchy")return["warn","WATCH: notchy"];
  if(!h||ms=="unfinished")return["","not finished"];
  return["ok","OK"]}
function drawReport(){const f=S.first||{},l=S.last||{};
  $("#report").innerHTML=J.map(i=>{const[k,v]=verdict(i),r=l[i]||f[i];return `<tr><td>${NAME[i]}</td><td>${S.found?(S.found[i]?"yes":"no"):"–"}</td><td>${r?r.volt.toFixed(1)+" V":"–"}</td><td>${f[i]?f[i].temp:"–"} → ${l[i]?l[i].temp:"–"} °C</td><td>${S.hand[i]||"–"}</td><td>${moveText(i)}</td><td class="${k}">${v}</td></tr>`}).join("");
  const hot=J.filter(i=>f[i]&&l[i]&&l[i].temp-f[i].temp>10);msg("#repMsg",hot.length?"warn":"info",hot.length?"Warning: "+hot.map(i=>NAME[i]).join(", ")+" got more than 10 °C hotter.":"REPLACE = swap in the spare servo (set it to that ID with only it plugged in). WATCH = fine for now, check again after assembly.");
  if(J.every(i=>verdict(i)[1]=="OK"))mark(5,"done")}
$("#finalRead").onclick=async()=>{await read("last");drawReport()};
$("#copy").onclick=()=>{const t=["Arm Doctor report "+new Date().toLocaleString()].concat($$("#report tr").map(tr=>[...tr.children].map(td=>td.textContent).join(" | "))).join("\n");navigator.clipboard.writeText(t).then(()=>msg("#repMsg","ok","Copied. Paste it to Claude."))};


// ================= BUILD MODE =================
const B=[
 {k:"start",t:"Start here",img:null,html:"intro"},
 {k:"ids",t:"Servo IDs (new servos only)",img:null,html:"ids",
  li:["Plug in ONLY ONE servo (12 V on, USB in)","Scan → it shows that servo's ID (new ones are all 1)","Pick the joint it will be and press Set ID","Write the ID on the servo case with a marker","Repeat for the next servo. J1 = 1, J2 = 2, J3 = 3, J4 = 4, spare = 5"],
  note:"Our servos are already set. You only need this for new or replacement servos (e.g. the spare taking over a joint)."},
 {k:"print",t:"Print & parts ready",img:null,html:"prints",
  li:["Base (black) printed","Lid, platter + yoke, hub printed","J1 cover, J2 cover, shims (0.4 / 0.6 / 0.8 / 1.0) printed","Arm plates A + B, forearm halves, wrist bracket, LM2596 cover printed","Adapter clamp kit (2 blocks + 2 tabs) printed (Plate F)","Heat-set inserts: 8 for the arm + 2 for the clamp blocks","Screws: M3×12 (about 25), M3×6 and M2×6 from the servo bags"],
  hw:["soldering iron ~220 °C","thin screwdriver","superglue or epoxy"]},
 {k:"bus",t:"Bus check",img:null,
  li:["Adapter USB-C into the laptop","Jumper caps on B","12 V into the adapter jack (centre +)","Every splice marked and taped (the J2 → J3 splice must not be flipped)"],
  act:[{a:"scan",label:"Scan the bus"}],
  act2:[{a:"hold",label:"🔒 Lock all joints"}],
  note:"Joints stay locked (40% torque) while you build, so nothing flops. To move a joint by hand, press ■ Torque OFF at the top, then 🔒 Lock all again. If no servo answers: Check → Find servos."},
 {k:"j1",t:"J1, adapter and J1 cover",img:"step1.jpg",
  li:["Press 5 heat-set inserts into the tops of the 5 lid posts","Clamp blocks: press 1 M3 insert into the top of each block","Set the adapter in the back pod. Screw each tab loosely onto its block, tab resting on the board edge","Glue each block to the floor where it sits (superglue / epoxy), wait 10–15 min, then tighten both M3×12","Plug both cables into J1. Lay them flat in the floor channels, out through the end-wall opening","Push J1 into its pocket, shaft up","J1 cover on top, 4 × M3×12"],
  hw:["5× insert (posts)","2× insert (blocks)","2× M3×12 tabs","4× M3×12 J1 cover","adapter → J1 cable 152 mm"],
  note:"Base v9 (reprinted) has 4 screw posts instead: 4 × M2×6 through the adapter holes, no blocks or glue."},
 {k:"j1horn",t:"J1 horn (before the lid!)",img:"step2.jpg",
  act:[{a:"limit",label:"1. Torque limit 40%"},{a:"center",j:1,label:"2. Centre J1 (holds at 2048)"}],
  li:["Press the toothed horn onto the J1 shaft through the hole in the cover","Hold the horn and tighten its centre screw"],
  act2:[{a:"check",j:1,label:"3. Check J1 = 2048 ± 15"},{a:"hold",label:"4. 🔒 Lock all joints"}],
  note:"The horn can't go on once the lid is fitted."},
 {k:"turntable",t:"Turntable (on the bench)",img:"step3.jpg",
  li:["Press 3 inserts into the underside of the platter","Press the 6808 bearing into the lid","Lay the 0.6 mm shim on the bearing's inner ring","Set the platter (with its yoke) on top","Push the hub up through the bearing from below, 3 × M3×12 from below","Spin by hand. Drags on the lid → 0.8 or 1.0 shim. Wobbles → try 0.4"],
  hw:["3× insert","3× M3×12 hub","shims 0.4 / 0.6 / 0.8 / 1.0"]},
 {k:"lid",t:"Lid onto the base",img:"step4.jpg",
  act:[{a:"hold",label:"🔒 Lock all joints (J1 holds the horn still while you screw)"}],
  li:["Feed the J1 → J2 cable, plug first, up through the hub and platter opening","Lower the lid onto the base (only seats one way)","5 lid screws from the top","Turn the platter (not the horn) until its 4 wells line up with the horn","4 horn screws down the wells (thin screwdriver)"],
  hw:["5× M3×12 lid","4× M3×6 horn (servo bag)"]},
 {k:"j2",t:"J2 into the yoke",img:"step5.jpg",
  li:["Plug both cables into J2","Slide J2 into the yoke (snug: sand lightly if needed)","Close the J2 cover. Not flat = a wire is out of its channel"],
  hw:["4× M3×12 cover","J1 → J2 cable 247 mm"],
  act:[{a:"scan",label:"Scan: J1 + J2 should answer"}]},
 {k:"upper",t:"Upper arm",img:"step6.jpg",
  act:[{a:"limit",label:"1. Torque limit 40%"},{a:"center",j:2,label:"2. Centre J2"}],
  li:["Hold plate A straight up. Horn on so its 4 holes line up with plate A","Screw plate A to the horn"],
  act2:[{a:"check",j:2,label:"3. Check J2 = 2048 ± 15"},{a:"hold",label:"4. 🔒 Lock all joints"}],
  li2:["Plain horn on J2's back shaft","Plate B onto it"],
  hw:["8× M3×6 (servo bag)"]},
 {k:"forearm",t:"Forearm (on the bench)",img:"step7.jpg",
  li:["J2 → J3 cable (438 mm) into J3, J3 → J4 link (75 mm), 12 V tap (49 mm) into J4's spare port","Both servos into the front half","Plain horns on the back shafts of J3 and J4","Close the rear half","LM2596 onto its pins and hooks, tap soldered to IN, output wires taped, cover on"],
  hw:["7× M3×12 halves","2× M3×6 LM2596 cover"]},
 {k:"elbow",t:"Elbow",img:"step8.jpg",
  act:[{a:"limit",label:"1. Torque limit 40%"},{a:"center",j:3,label:"2. Centre J3"}],
  li:["Forearm between the plates, straight in line with the upper arm","J3 horn on, plate A to it","Plate B to J3's plain horn"],
  act2:[{a:"check",j:3,label:"3. Check J3 = 2048 ± 15"},{a:"hold",label:"4. 🔒 Lock all joints"}],
  hw:["8× M3×6 (servo bag)"]},
 {k:"wrist",t:"Wrist",img:"step9.jpg",
  act:[{a:"limit",label:"1. Torque limit 40%"},{a:"center",j:4,label:"2. Centre J4"}],
  li:["Wrist bracket straight in line with the forearm","J4 horn on, bracket screwed to both horns"],
  act2:[{a:"check",j:4,label:"3. Check J4 = 2048 ± 15"},{a:"hold",label:"4. 🔒 Lock all joints"},{a:"scan",label:"5. Scan: all 4 answer"}],
  hw:["8× M3×6 (servo bag)"]},
 {k:"health",t:"Health check",img:null,
  li:["Base clamped or bolted to the table","Torque off: move every joint end to end by hand. Nothing catches, no cable pulls tight","Run the Check tab: readings, hand check, move check (1900 / 2200 / centre on every joint)","Report shows OK on all 4"],
  act:[{a:"gocheck",label:"Open the Check tab"}]},
 {k:"head",t:"Head (when it's printed)",img:null,
  li:["Solder the screen wires first (you can't reach the pads later)","Screen board into the head front, glass in the frame, 4 × M2×6 into the posts","XIAO into its ring in the head back","Ear servo (MG90S) through the back wall, 2 × M2×6","Close the head: 4 × M2×6 from the sides","Jaws: driven jaw on the ear-servo horn, idler jaw on the 625ZZ + sleeve","Tip pads onto the jaws"],
  hw:["10× M2×6","625ZZ bearing","idler sleeve v2b"],
  note:"Head wiring and the XIAO firmware come next. The arm runs without the head."},
 {k:"moves",t:"Safe range, record & play",img:null,
  li:["Move tab → Safe range: Start, move each joint slowly to both safe ends, Save","Move tab → Record: name it, Start, pose the arm slowly by hand, Stop & save","Move tab → Play: pick it, ▶ Play. Hands clear. 60% only if J2 can't lift at 40%","Record 2–3 short moves for the demo (wave, look around, bow)"],
  act:[{a:"gomove",label:"Open the Move tab"}],
  note:"Every move and playback stays inside the saved safe range. ■ Torque OFF at the top stops anything at once."}
];

const BOM=[{"cat": "Motion", "n": "Feetech STS3215 C018 bus servo (12 V, 1:345)", "q": 4, "spec": "45.2 \u00d7 24.7 \u00d7 35 mm (same case as C001), about 55 g, 30 kg\u00b7cm stall / 2.7 A at 12 V, 4\u201314 V", "use": "J1 base yaw, J2 shoulder, J3 elbow, J4 wrist pitch"}, {"cat": "Motion", "n": "MG90S micro servo (metal gear)", "q": 2, "spec": "22.8 \u00d7 12.2 \u00d7 22.5 mm, 13.4 g, 5 V", "use": "J5 wrist roll (hangs under the wrist web) and the head ears; both driven by the XIAO"}, {"cat": "Motion", "n": "MG90S horns", "q": 2, "spec": "come with the servo", "use": "Double-arm horn on the driven jaw, round \u00d820 horn under the head (J5)"}, {"cat": "Motion", "n": "STS3215 horn disc, 25T", "q": 4, "spec": "ships with the servo; \u00d820, four holes on a 9.9 mm square", "use": "One per servo; the next link bolts to it with 4 \u00d7 M3\u00d76 (servo bag)"}, {"cat": "Motion", "n": "STS3215 passive horn (rear idler shaft)", "q": 3, "spec": "the second horn in the servo box; \u00d820", "use": "J2, J3, J4 back shafts: plate B, the forearm and the wrist bracket screw to it with 4 \u00d7 M3\u00d76"}, {"cat": "Bearings", "n": "6808-2RS bearing", "q": 1, "spec": "40 \u00d7 52 \u00d7 7", "use": "Turntable"}, {"cat": "Bearings", "n": "625ZZ bearing", "q": 1, "spec": "5 \u00d7 16 \u00d7 5", "use": "Gripper idler jaw: held by a printed sleeve on an M3\u00d712 (no M5 bolt)"}, {"cat": "Fasteners", "n": "M2\u00d74 cap screw", "q": 2, "spec": "ISO 4762 socket head", "use": "horn screw (J5) \u00d72"}, {"cat": "Fasteners", "n": "M2\u00d75 cap screw", "q": 4, "spec": "ISO 4762 socket head", "use": "servo ear screw \u00d72, horn screw \u00d72"}, {"cat": "Fasteners", "n": "M2\u00d76 cap screw", "q": 2, "spec": "ISO 4762 socket head", "use": "servo ear screw (self-tapping) \u00d72"}, {"cat": "Fasteners", "n": "M3\u00d712 cap screw", "q": 24, "spec": "ISO 4762 socket head", "use": "lid screw \u00d75 (from the top, into inserts), J1 cover \u00d74, hub \u2192 platter \u00d73, yoke-cover screw \u00d74, case screw \u00d77, gripper idler \u00d71"}, {"cat": "Fasteners", "n": "M3 heat-set threaded insert (HANGLIFE M3\u00d75\u00d74, pack of 100)", "q": 8, "spec": "brass, OD 5.0 mm, length 4.0 mm; printed hole \u00d84.0 with a 0.4 mm lead-in; press in with a soldering iron at about 220 \u00b0C", "use": "Lid posts in the base \u00d75 (lid screws), platter underside \u00d73 (hub screws); spares for later insert holes"}, {"cat": "Fasteners", "n": "Servo-kit screws", "q": 1, "spec": "each STS3215 ships with M3\u00d76 horn screws, the M3 horn-centre screw and M2\u00d76 self-tapping case screws", "use": "Every horn joint uses the M3\u00d76 from the servo bags: J1 horn \u2192 platter \u00d74, plates A/B and wrist bracket \u2192 horns \u00d724; one centre screw per horn; head: 4 \u00d7 M2\u00d76 self-tappers through the 2 screen clamp bars into the posts, 4 \u00d7 M2\u00d76 from the sides to close the head; head v3: + 1 \u00d7 M2\u00d76 XIAO bar, 2 \u00d7 M2\u00d76 ear-servo strap, 2 \u00d7 M2\u00d76 roll-servo strap"}, {"cat": "Electronics", "n": "Waveshare Bus Servo Adapter (A)", "q": 1, "spec": "42 \u00d7 33 mm, USB-C to the PC, DC input", "use": "Sits in the base pod on 4 posts, 4 \u00d7 M2\u00d76 (older v8 base: glue-in clamp kit). USB-C, DC jack and terminal at the back. Jumpers on B"}, {"cat": "Electronics", "n": "12 V 5 A power supply, 5.5 \u00d7 2.1 mm plug, centre +", "q": 1, "spec": "any 12 V brick of 3 A or more, centre positive (we use a SANSUN 12 V 5 A)", "use": "Into the adapter DC jack; the whole arm runs from it"}, {"cat": "Electronics", "n": "2.0in IPS TFT display, 240 \u00d7 320, SPI (GMT020-02)", "q": 1, "spec": "board 62 \u00d7 38 mm, glass 49.7 \u00d7 37.2 mm, 7-pin 2.54 mm header", "use": "Face. Glass in the pocket behind the head-front window, held by 2 printed clamp bars (4 \u00d7 M2\u00d76)"}, {"cat": "Electronics", "n": "XIAO ESP32S3", "q": 1, "spec": "21 \u00d7 17.8 mm", "use": "Head: screen, ears and wrist roll. The laptop tells it what to do over Wi-Fi; USB only for flashing"}, {"cat": "Electronics", "n": "5 V buck module", "q": 1, "spec": "LM2596, 43 \u00d7 21 mm, set to 5.0 V before mounting", "use": "Forearm outer side: clicks onto 2 pins and 2 snap hooks, vented cover with 2 \u00d7 M3\u00d76. 5 V for the roll servo and the head"}, {"cat": "Electronics", "n": "USB-C cable, slim plug", "q": 1, "spec": "plug body \u2264 12 \u00d7 7 mm; the 13 \u00d7 7.5 window lines up with the adapter port", "use": "Adapter to the PC, plugged straight through the base wall"}, {"cat": "Cables", "n": "3-pin bus servo cable (5264 plugs both ends)", "q": 4, "spec": "one ships with each servo; lengths below include 20 mm spare", "use": "Flat, plug to plug: adapter\u2192J1 152 mm, J1\u2192J2 247, J2\u2192J3 438, J3\u2192J4 75 mm. J2\u2192J3 needs a splice: keep the pin order straight (pin 1 to pin 1), mark and tape it, keep it out of the channels"}, {"cat": "Cables", "n": "Power tap, 2 wires", "q": 1, "spec": "49 mm, 5264 plug on one end, data wire cut and insulated", "use": "J4 spare port \u2192 LM2596 on the forearm (12 V)"}, {"cat": "Cables", "n": "Head lead, 3 wires + 3-pin plug", "q": 1, "spec": "about 100 mm", "use": "5 V, GND and the roll-servo signal from the wrist up into the head. Unplug it to run the head on its own"}, {"cat": "Cables", "n": "Heat-shrink tube 3:1, \u00d84", "q": 1, "spec": "150 mm, black", "use": "8 mm strain-relief cuffs at the ends of the five joint loops"}, {"cat": "Cables", "n": "Zip tie 2.5 \u00d7 100 mm", "q": 4, "spec": "nylon", "use": "Tie point in the base where the J1 twist loop starts; spares"}, {"cat": "Other", "n": "Rubber feet, \u00d816", "q": 4, "spec": "stick-on, sit in 1.2 mm recesses", "use": "Base underside"}, {"cat": "Other", "n": "Filament", "q": 4, "spec": "PLA (black base, white, light grey), TPU 95A for the 2 tip pads", "use": "about 500 g printed including supports"}], PRINTS=[{"file": "01_base_tub_v10.stl", "mat": "black", "size": [166.0, 168.0, 41.6], "note": "Base tub v10. Floor face down. Supports only for the DC-jack hole and the hex pockets."}, {"file": "02_base_lid_v11.stl", "mat": "white", "size": [156.0, 156.0, 19.7], "note": "Base lid v11 (bearing seat). Upside down: top face on the bed, bearing seat open to the bed. Hex traps open to the bed. Only a few cm\u00b3 of support under the rib ends and post bosses."}, {"file": "03_platter_yoke_v4.stl", "mat": "white", "size": [130.0, 130.0, 70.0], "note": "Platter + J2 yoke v4 (one piece). Flat underside on the bed, yoke up. No supports needed under the disk."}, {"file": "04_hub_v3.stl", "mat": "white", "size": [42.6, 42.6, 16.5], "note": "Hub v3 (clamps the 6808 bearing). Upside down: the cut face on the bed. No supports."}, {"file": "05_j1_cover_v2.stl", "mat": "white", "size": [41.6, 48.8, 9.0], "note": "J1 cover v2. Top face down on the bed. No supports. Prints on the base tub plate."}, {"file": "06_yoke_cover.stl", "mat": "white", "size": [33.6, 62.4, 5.6], "note": "Yoke rear cover (J2). Mating face on the bed. Flat plate with the \u00d821.2 passive-horn hole. Inside: recesses for the servo's rear block and pins."}, {"file": "07_upper_arm_plate_A.stl", "mat": "white", "size": [48.0, 154.0, 7.0], "note": "Upper arm plate A (horn side). Inner face on the bed. Flat plate, no supports."}, {"file": "08_upper_arm_plate_B.stl", "mat": "white", "size": [48.0, 154.0, 12.6], "note": "Upper arm plate B (passive-horn side). Outer face on the bed, the two passive-horn spigots pointing up. No supports: the small steps inside the four screw counterbores bridge."}, {"file": "09_forearm_front.stl", "mat": "white", "size": [48.0, 141.0, 27.2], "note": "Forearm front half (J3 + J4 pockets). Outer skin on the bed, both servo pockets facing up. Supports in the two \u00d818 horn holes. Inside: recesses for the servos' raised top plates."}, {"file": "10_forearm_rear.stl", "mat": "white", "size": [48.0, 141.0, 14.0], "note": "Forearm rear half. Outer skin on the bed. The skin is flat now (no pivot bosses), with two \u00d821.2 holes for the passive horns. Inside: recesses for the servos' rear blocks and pins."}, {"file": "11_lm2596_cover.stl", "mat": "grey", "size": [37.2, 55.8, 17.8], "note": "LM2596 buck cover (vented). Vented top on the bed, open side and screw ears up. Prints without supports; the vent slots bridge."}, {"file": "12_wrist_bracket_v2.stl", "mat": "white", "size": [67.1, 53.2, 37.0], "note": "Wrist bracket v2 (carries the J5 roll MG90S). On its side: the U (both cheek edges and the web edge) flat on the bed, so every layer is a full U and the cheek-to-web corners are never split between layers. Build-plate supports only under the 2 strap posts. 4 walls, 25% infill recommended."}, {"file": "13_head_front_2in.stl", "mat": "white", "size": [69.0, 54.0, 22.0], "note": "Head front, 2.0in screen (window 44 \u00d7 34). Face down on the bed, posts up. No supports."}, {"file": "14_head_back_2in.stl", "mat": "white", "size": [69.0, 54.0, 30.3], "note": "Head back (XIAO pocket, ear servo, idler post). Back face down. Supports under the back wall and in the horn recess, as before."}, {"file": "15_xiao_bar.stl", "mat": "white", "size": [26.6, 14.3, 2.2], "note": "XIAO hold-down bar. Flat on the bed. No supports."}, {"file": "16_ear_servo_strap.stl", "mat": "white", "size": [25.2, 8.0, 2.0], "note": "Ear servo strap. Flat on the bed. No supports."}, {"file": "17_roll_servo_strap.stl", "mat": "white", "size": [8.0, 28.0, 2.0], "note": "Roll servo strap. Flat on the bed. No supports."}, {"file": "18_jaw_driven.stl", "mat": "lgrey", "size": [26.0, 82.8, 6.0], "note": "Jaw, driven (on the MG90S horn). Back face on the bed, pad notch and tooth side facing up. Flat plate, no supports. The horn screw heads sit in counterbores on the bed face."}, {"file": "19_jaw_idler.stl", "mat": "lgrey", "size": [25.8, 81.4, 6.0], "note": "Jaw, idler (on a 625ZZ). Back face on the bed, pad notch and bearing seat facing up. Flat plate, no supports."}, {"file": "20_idler_sleeve.stl", "mat": "white", "size": [7.4, 7.4, 6.6], "note": "Idler sleeve. Flange on the bed, tube up. No supports. PETG wears better than PLA if you have it."}, {"file": "21_tip_pad_L_TPU.stl", "mat": "tpu", "size": [5.1, 21.8, 4.8], "note": "Tip pad L. Flat, TPU 95A, 100% infill, slow (\u2264 25 mm/s)."}, {"file": "22_tip_pad_R_TPU.stl", "mat": "tpu", "size": [5.1, 21.8, 4.8], "note": "Tip pad R. Flat, TPU 95A, 100% infill, slow (\u2264 25 mm/s)."}, {"file": "23_bearing_shim_0.4mm.stl", "mat": "white", "size": [44.0, 44.0, 0.4], "note": "Bearing shim 0.4 mm (try). Flat, 0.2 mm layers. Spare thickness: see the 0.6 mm shim."}, {"file": "23_bearing_shim_0.6mm.stl", "mat": "white", "size": [44.0, 44.0, 0.6], "note": "Bearing shim 0.6 mm (start here). Flat. Print all four at 0.2 mm layers. Start with 0.6 (0.4 mm gap). If the platter turns freely, try the 0.4 shim for a tighter 0.2 mm gap; if it drags, go thicker."}, {"file": "23_bearing_shim_0.8mm.stl", "mat": "white", "size": [44.0, 44.0, 0.8], "note": "Bearing shim 0.8 mm (if it drags). Flat, 0.2 mm layers. Use if the platter drags on the lid."}, {"file": "23_bearing_shim_1.0mm.stl", "mat": "white", "size": [44.0, 44.0, 1.0], "note": "Bearing shim 1.0 mm (if it drags). Flat, 0.2 mm layers. Use if the platter still drags with 0.8."}, {"file": "24_screen_clamp_L.stl", "mat": "white", "size": [5.0, 48.1, 2.0], "note": "Screen clamp bar L. Flat on the bed. No supports."}, {"file": "24_screen_clamp_R.stl", "mat": "white", "size": [5.0, 48.1, 2.0], "note": "Screen clamp bar R. Flat on the bed. No supports."}, {"file": "head_option_A_2.8in/A_head_front_v3.stl", "mat": "white", "size": [85.3, 57.4, 22.0], "note": "Head A front v3 (2.8in screen, not used). Face down on the bed, posts up. No supports."}, {"file": "head_option_A_2.8in/A_head_back_v3.stl", "mat": "white", "size": [85.3, 57.4, 30.2], "note": "Head A back v3 (not used). Back face down. Supports under the back wall and in the horn recess."}, {"file": "head_option_A_2.8in/A_xiao_bar.stl", "mat": "white", "size": [26.6, 14.3, 2.2], "note": "Head A XIAO bar (not used). Flat on the bed."}, {"file": "head_option_A_2.8in/A_ear_servo_strap.stl", "mat": "white", "size": [25.2, 8.0, 2.0], "note": "Head A ear servo strap (not used). Flat on the bed."}, {"file": "extras/adapter_clamp_block_L.stl", "mat": "white", "size": [14.0, 7.9, 8.8], "note": "Adapter clamp block L (optional). Only for a base without adapter screw posts (v8). Flat side down."}, {"file": "extras/adapter_clamp_block_R.stl", "mat": "white", "size": [14.0, 7.9, 8.8], "note": "Adapter clamp block R (optional). Same as block L."}, {"file": "extras/adapter_clamp_tab_L.stl", "mat": "white", "size": [9.2, 12.9, 4.0], "note": "Adapter clamp tab L (optional). Same as block L."}, {"file": "extras/adapter_clamp_tab_R.stl", "mat": "white", "size": [9.2, 12.9, 4.0], "note": "Adapter clamp tab R (optional). Same as block L."}];
const esc=t=>String(t??"").replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"})[c]);
const HTMLS={
 intro:()=>`<p class="lead">Bunny Arm is a 4-joint desk robot arm: Feetech STS3215 bus servos, a 3D-printed body and a screen face. This app takes you from loose parts to a moving arm. Work down the steps on the left; tick things off as you go. Your progress is saved on this laptop.</p>
  <div class="msg info"><b>How it's wired.</b> Laptop ⇄ USB ⇄ Waveshare Bus Servo Adapter (A) ⇄ one 3-wire chain J1 → J2 → J3 → J4. The adapter also feeds the servos 12 V. The head (screen, ears, wrist roll) runs on its own XIAO ESP32S3 and talks to the laptop over Wi-Fi.</div>
  <div class="row"><a href="/model" target="_blank"><button class="pri">Open the 3D model ↗</button></a><span class="res">Explode it, hover any part for its name, size and screws.</span></div>
  <h3 style="margin:18px 0 6px">Parts to buy</h3>
  <table><thead><tr><th>Part</th><th>Qty</th><th>What / where it goes</th></tr></thead><tbody>${BOM.filter(r=>r.cat!="Printed").map(r=>`<tr><td><b>${esc(r.n)}</b><div class="res">${esc(r.spec)}</div></td><td>${esc(r.q)}</td><td class="res">${esc(r.use)}</td></tr>`).join("")}</tbody></table>
  <h3 style="margin:18px 0 6px">Software</h3>
  <ul class="blist"><li><span>Windows laptop with Python 3. Double-click <b>ARM_DOCTOR.bat</b>: the first time it sets up Python packages by itself (feetech-servo-sdk, pyserial).</span></li><li><span>Keep the black window open while you use the app. Only one program can use the servo port at a time (close Arduino IDE, Codex, the Feetech tool).</span></li></ul>`,
 prints:()=>`<p class="lead">Every part, already turned the right way for the bed. Click to download. Bambu P2S settings: 0.2 mm layers, 3 walls, 15–20% gyroid, supports from the build plate only (only where the note says). Brim small parts.</p>
  <table><thead><tr><th>File</th><th>Colour</th><th>Size (mm)</th><th>How it sits</th></tr></thead><tbody>${PRINTS.map(p=>`<tr><td><a href="/files/${p.file}">${p.file}</a></td><td>${esc(p.mat)}</td><td class="res">${p.size.join(" × ")}</td><td class="res">${esc(p.note)}</td></tr>`).join("")}</tbody></table>
  <div class="note">Printed the older base (v8, adapter on snap clips)? The clips break. Print the retrofit kit instead of a new base: <a href="/files/extras/adapter_clamp_block_L.stl">block L</a> · <a href="/files/extras/adapter_clamp_block_R.stl">block R</a> · <a href="/files/extras/adapter_clamp_tab_L.stl">tab L</a> · <a href="/files/extras/adapter_clamp_tab_R.stl">tab R</a>.</div>`,
 ids:()=>`<div class="act"><b>Laptop does this</b><div class="row"><button class="pri" id="idScan">1. Scan (one servo only)</button><span id="idFound" class="res"></span></div>
  <div class="row">2. Make it <select id="idNew" style="background:#fff;color:#1d1c1a;border-color:var(--line)"><option value="1">ID 1 · J1 base</option><option value="2">ID 2 · J2 shoulder</option><option value="3">ID 3 · J3 elbow</option><option value="4">ID 4 · J4 wrist</option><option value="5">ID 5 · spare</option></select><button class="pri" id="idSet" disabled>Set ID</button></div><div class="out" id="idOut"></div></div>`
};
let idOld=null;
function wireIds(){const say=(c,h)=>$("#idOut").innerHTML=`<div class="msg ${c}">${h}</div>`;
  $("#idScan").onclick=async()=>{$("#idFound").innerHTML='<span class="spin"></span>';const d=await api("scan");if(d.error){$("#idFound").textContent="";return say("bad",d.error)}
    const ids=Object.keys(d.found).map(Number);
    if(ids.length!=1){idOld=null;$("#idSet").disabled=true;$("#idFound").textContent="";return say(ids.length?"warn":"bad",ids.length?`${ids.length} servos answer (${ids.join(", ")}). Unplug all but one.`:"No servo answers. Check 12 V, the cable and the jumpers (B).")}
    idOld=ids[0];$("#idSet").disabled=false;$("#idFound").innerHTML=`Found <b>ID ${idOld}</b>`;$("#idOut").innerHTML=""};
  $("#idSet").onclick=async()=>{const nw=+$("#idNew").value;const d=await api("setid",{old:idOld,new:nw});if(d.error)return say("bad",d.error);
    say(d.ok?"ok":"bad",d.ok?`Done: this servo is now <b>ID ${nw}</b>. Write “${nw}” on its case. Unplug it, plug in the next one, Scan again.`:"Write failed. Scan again.");$("#idSet").disabled=true;idOld=null;$("#idFound").textContent=""}}
const BS={cur:0,ticks:{},done:{}};
const OLDORDER=["print","bus","j1","j1horn","turntable","lid","j2","upper","forearm","elbow","wrist","health","head","moves"];
function bload(){try{const v2=localStorage.getItem("bunnybuild2");
  if(v2){Object.assign(BS,JSON.parse(v2))}else{const o=JSON.parse(localStorage.getItem("bunnybuild")||"null");
    if(o){BS.done={};BS.ticks={};for(const[i,v]of Object.entries(o.done||{}))if(OLDORDER[i])BS.done[OLDORDER[i]]=v;
      for(const[t,v]of Object.entries(o.ticks||{})){const[i,...r]=t.split(":");if(OLDORDER[i])BS.ticks[[OLDORDER[i],...r].join(":")]=v}
      BS.cur=Math.max(0,B.findIndex(x=>x.k==OLDORDER[o.cur||0]))}}}catch(e){}}
function bsave(){try{localStorage.setItem("bunnybuild2",JSON.stringify(BS))}catch(e){}}
function bdrawNav(){
  const n=B.filter(x=>BS.done[x.k]).length;$("#bprog").style.width=(100*n/B.length)+"%";$("#bprogTxt").textContent=`${n} of ${B.length} steps done`;
  $("#bsteps").innerHTML=B.map((s,i)=>`<li class="${i==BS.cur?"cur":""} ${BS.done[s.k]?"done":""}" data-b="${i}"><span class="dot">${BS.done[s.k]?"✓":i+1}</span>${s.t}</li>`).join("");
  $$("[data-b]").forEach(li=>li.onclick=()=>{BS.cur=+li.dataset.b;bsave();bdraw()})}
function actHtml(list,k){return list?`<div class="act"><b>Laptop does this — keep hands clear while a servo moves</b><div class="row">${list.map((a,j)=>`<button class="${a.a=="off"?"":"pri"}" data-act="${k}:${j}">${a.label}</button>`).join("")}</div><div class="out" id="out_${k}"></div></div>`:""}
function liHtml(list,k){return list?`<ul class="blist">${list.map((t,j)=>{const id=B[BS.cur].k+":"+k+":"+j,on=BS.ticks[id];return `<li class="${on?"ticked":""}"><input type="checkbox" data-tick="${id}" ${on?"checked":""}><span>${t}</span></li>`}).join("")}</ul>`:""}
function bdraw(){const s=B[BS.cur],i=BS.cur;
  $("#bcard").innerHTML=`<h2>${i+1}. ${s.t}</h2>
   ${s.img?`<img class="bimg" src="/img/${s.img}" alt="${s.t}" onerror="this.style.display='none'">`:""}
   ${s.html?HTMLS[s.html]():""}${actHtml(s.act,"a")}${liHtml(s.li,"l")}${actHtml(s.act2,"b")}${liHtml(s.li2,"m")}
   ${s.hw?`<div class="hw">${s.hw.map(h=>`<span>${h}</span>`).join("")}</div>`:""}
   ${s.note?`<div class="note">${s.note}</div>`:""}
   <div class="nav2"><button id="bprev" ${i==0?"disabled":""}>← Back</button>
   <button class="pri" id="bdone">${BS.done[s.k]?"✓ Done — next":"Mark done & next →"}</button></div>`;
  if(s.html=="ids")wireIds();
  $$("[data-tick]").forEach(c=>c.onchange=()=>{BS.ticks[c.dataset.tick]=c.checked;c.parentElement.classList.toggle("ticked",c.checked);bsave()});
  $$("[data-act]").forEach(b=>b.onclick=()=>runAct(b));
  $("#bprev").onclick=()=>{BS.cur=Math.max(0,i-1);bsave();bdraw()};
  $("#bdone").onclick=()=>{BS.done[s.k]=true;BS.cur=Math.min(B.length-1,i+1);bsave();bdraw();window.scrollTo(0,0)};
  bdrawNav()}
async function runAct(btn){const[k,j]=btn.dataset.act.split(":"),s=B[BS.cur],a=(k=="a"?s.act:s.act2)[+j],out=$("#out_"+k);
  const say=(cls,h)=>out.innerHTML=`<div class="msg ${cls}">${h}</div>`;
  if(a.a=="gocheck"){setMode("check");return}if(a.a=="gomove"){setMode("move");return}
  out.innerHTML='<span class="spin"></span> working…';
  try{
   if(a.a=="scan"){const d=await api("scan");if(d.error)return say("bad",d.error);const ids=Object.keys(d.found).map(Number);
     say(ids.length?"ok":"bad",ids.length?`Answering: ${ids.map(x=>NAME[x]||("ID "+x)).join(", ")}`:"No servo answers. Open Check → Find servos.")}
   else if(a.a=="limit"){const d=await api("limit");say(d.error||d.errors.length?"warn":"ok",d.error||(d.errors.length?d.errors.join("; ")+" (joints not plugged in yet are fine)":"Torque limited to 40% on all joints."))}
   else if(a.a=="hold"){const d=await api("hold");if(d.error)return say("bad",d.error);const h=d.held||{};const ks=Object.keys(h);
     say(ks.length?"ok":"bad",ks.length?"🔒 Locked where they are: "+ks.map(k=>`${NAME[k]} ${h[k]}`).join(", ")+". They hold at 40% while you work.":"No joint answered.")}
   else if(a.a=="off"){const d=await api("torque",{on:false});say(d.error?"bad":"ok",d.error||"Torque off: the joints turn freely by hand.")}
   else if(a.a=="center"){const d=await api("move",{id:a.j,pos:2048});if(d.error)return say("bad",d.error);
     say(d.reached?"ok":"bad",d.reached?`${NAME[a.j]} is holding at ${d.pos}. Fit the horn now, without turning the shaft. It stays locked until you press Torque OFF.`:`${NAME[a.j]} stopped at ${d.pos??"?"}, not 2048. Something is blocking it, or it isn't connected.`)}
   else if(a.a=="check"){const d=await api("status");if(d.error)return say("bad",d.error);const r=d.rows[a.j];if(!r)return say("bad",`${NAME[a.j]} doesn't answer.`);
     const off=r.pos-2048;say(Math.abs(off)<=15?"ok":"bad",Math.abs(off)<=15?`${NAME[a.j]} at ${r.pos} (${off>=0?"+":""}${off}). Horn is on centre ✓`:`${NAME[a.j]} at ${r.pos} (${off>=0?"+":""}${off}): off centre. Pull the horn, press "Centre" again, refit.`)}
  }catch(e){say("bad",String(e))}}
function setMode(m){$$(".tabs button").forEach(b=>b.classList.toggle("on",b.dataset.mode==m));$("#buildMode").style.display=m=="build"?"":"none";$("#checkMode").style.display=m=="check"?"":"none";$("#moveMode").style.display=m=="move"?"block":"none";$("#fwMode").style.display=m=="fw"?"block":"none";$("#posesMode").style.display=m=="poses"?"block":"none";if(m=="poses")pzLoad();if(m=="move")files();if(m=="fw")fwInfo();followShow(m=="follow");try{localStorage.setItem("bunnymode",m)}catch(e){}window.scrollTo(0,0)}
// ================= FOLLOW TAB: the camera page (/follow/) inside this page =================
// Loaded the first time you open the tab. Switching to another tab keeps it running (camera, arm and head carry on,
// and the other tabs say "Busy with follow" while the arm follows): ■ Torque OFF in the top bar always stops it.
function followFrame(){return $("#followMode iframe")}
function followShow(on){
  const box=$("#followMode");let f=followFrame();
  if(on&&!f){f=document.createElement("iframe");f.src="/follow/";f.title="Follow";f.allow="camera; microphone; serial; bluetooth";box.appendChild(f)}
  box.style.display=on?"block":"none";box.classList.toggle("away",!on&&!!f);
  if(on&&f)setTimeout(()=>{try{f.focus()}catch(e){}},50);            // the Follow page's keys (c, m, w, space…) work straight away
}
setInterval(()=>{const f=followFrame();if(!f||$("#followMode").classList.contains("away"))return;   // the tab is as tall as the Follow page, no inner scrollbar
  try{const h=f.contentDocument.documentElement.scrollHeight;if(h>200&&Math.abs(h-f.offsetHeight)>4)f.style.height=h+"px"}catch(e){}},500);
document.addEventListener("keydown",e=>{                              // space on this page while Follow is showing: the Follow page's Torque OFF
  if(e.key!==" "||$("#followMode").style.display!=="block"||$("#followMode").classList.contains("away"))return;
  if(["INPUT","SELECT","TEXTAREA","BUTTON"].includes(document.activeElement.tagName))return;
  const w=followFrame()&&followFrame().contentWindow;if(w&&w.torqueOff){e.preventDefault();w.torqueOff()}});
$$(".tabs button").forEach(b=>b.onclick=()=>setMode(b.dataset.mode));

// ================= MOVE MODE =================
let liveT=null,cal={};
function setModeMove(){}
async function files(){const d=await api("files");if(d.error)return;cal=d.limits||{};
  $("#playSel").innerHTML=d.recordings.length?d.recordings.map(r=>`<option>${r}</option>`).join(""):"<option value=''>no recordings yet</option>";drawSweep({})}
function pct(v){return (100*v/4095).toFixed(2)+"%"}
function drawSweep(L){$("#swRows").innerHTML=J.map(i=>{const lo=(L.lo||{})[i],hi=(L.hi||{})[i],now=(L.pos||{})[i],c=cal[i];
  return `<tr><td>${NAME[i]}</td><td><div class="bar">${lo!=null?`<span class="rng" style="left:${pct(lo)};width:${pct(hi-lo)}"></span>`:""}${c?`<span class="sv" style="left:${pct(c[0])};width:${pct(c[1]-c[0])}"></span>`:""}${now!=null?`<span class="now" style="left:${pct(now)}"></span>`:""}</div></td><td>${now??"–"}</td><td>${lo??"–"}</td><td>${hi??"–"}</td><td>${c?c[0]+"–"+c[1]:"–"}</td></tr>`}).join("")}
function poll(on,fn){clearInterval(liveT);if(on)liveT=setInterval(async()=>{const L=await api("live");fn(L);if(!L.busy){clearInterval(liveT);fn(L,true)}},150)}
$("#swStart").onclick=async()=>{const d=await api("sweep_start");if(d.error)return msg("#swMsg","bad",d.error);
  msg("#swMsg","info","Torque is off. Move each joint <b>slowly</b> to one end of its safe travel and back to the other end. Stop before anything hits or a cable pulls tight. Then press Save.");
  $("#swSave").disabled=$("#swCancel").disabled=false;$("#swStart").disabled=true;poll(true,(L,end)=>{drawSweep(L);$("#swInfo").textContent=end?"":L.t+" s";if(L.msg)msg("#swMsg","bad",L.msg+". Press Cancel, then ■ Torque OFF, and start again.")})};
async function swEnd(save){const d=await api("job_stop",{save});$("#swSave").disabled=$("#swCancel").disabled=true;$("#swStart").disabled=false;$("#swInfo").textContent="";
  if(save){const sk=d.skipped||[];msg("#swMsg",sk.length?"warn":"ok","Saved: "+Object.entries(d.saved||{}).map(([k,v])=>`${NAME[k]} ${v.min}–${v.max}`).join(", ")+(sk.length?`. Not saved: ${sk.map(i=>NAME[i]).join(", ")} (moved too little, or crossed the 0 / 4095 point). Run it again for those.`:""))}else msg("#swMsg","info","Cancelled, nothing saved.");files()}
$("#swSave").onclick=()=>swEnd(true);$("#swCancel").onclick=()=>swEnd(false);
function drawRec(L){const lim=L.lim||{},over=L.over||{},pos=L.pos||{};
  $("#recRows").innerHTML=J.map(i=>{const l=lim[i]||cal[i],p=pos[i],o=over[i];
   return `<tr style="${o?"background:var(--badbg)":""}"><td>${NAME[i]}</td><td><div class="bar">${l?`<span class="rng" style="left:${pct(l[0])};width:${pct(l[1]-l[0])}"></span>`:""}${p!=null?`<span class="now" style="left:${pct(p)};${o?"background:var(--bad)":""}"></span>`:""}</div></td><td>${p??"–"}</td><td class="${o?"bad":l?"ok":""}">${o?"OFF LIMIT: move it back":l?"in range":"no safe range saved"}</td></tr>`}).join("")}
$("#recStart").onclick=async()=>{const d=await api("record_start",{max_s:60,feel:$("#recFeel").checked});if(d.error)return msg("#recMsg","bad",d.error);
  if(d.wide&&d.wide.length){msg("#recMsg","warn",`Careful: the saved safe range for ${d.wide.map(i=>NAME[i]).join(", ")} is almost a full turn, so it can't protect it. Stop, redo Safe range for it smaller, then record.`)}
  msg("#recMsg","info","Recording. Torque is off: move the arm by hand, slowly. Press Stop &amp; save when done (stops by itself at 60 s).");$("#recStart").disabled=true;$("#recStop").disabled=false;
  poll(true,(L,end)=>{$("#recT").textContent=L.t+" s · "+L.n+" samples";drawRec(L);if(end&&!$("#recStop").disabled)$("#recStop").click()})};
$("#recStop").onclick=async()=>{$("#recStop").disabled=true;const d=await api("job_stop",{name:$("#recName").value});$("#recStart").disabled=false;
  if(d.error)return msg("#recMsg","bad",d.error);msg("#recMsg",d.wrapped&&d.wrapped.length?"bad":d.samples>10?"ok":"warn",`Saved <b>${d.saved}</b>: ${d.samples} samples, ${(+d.seconds).toFixed(1)} s.`+(d.trimmed&&d.trimmed.length?` ${d.trimmed.map(i=>NAME[i]).join(", ")} went past its safe range: the file holds it at the edge for those moments, so it plays safely.`:""));
  const m=$("#recName").value.match(/^(.*?)(\d+)$/);if(m)$("#recName").value=m[1]+(+m[2]+1);files()};
$("#playGo").onclick=async()=>{const n=$("#playSel").value;if(!n)return msg("#playMsg","warn","Record something first.");
  const d=await api("play",{name:n,limit:+$("#playLim").value});if(d.error)return msg("#playMsg","bad",d.error);
  msg("#playMsg","warn","<b>Keep hands clear.</b> Moving to the start pose…");poll(true,(L,end)=>{if(L.error)msg("#playMsg","bad",L.error);else msg("#playMsg",end?"ok":"warn",(L.msg||"…")+(end?"":" "+L.t+" s"))})};
$("#playStop").onclick=async()=>{await api("job_stop",{});await api("torque",{on:false});msg("#playMsg","info","Stopped. Torque off.")};
$("#filesRefresh").onclick=files;
bload();bdraw();files();
go(0);drawHand();drawMoves();load();ports();if(DEMO)conn("ok","DEMO · fake servos");
try{setMode(localStorage.getItem("bunnymode")||"build")}catch(e){setMode("build")}

// ================= HEAD SAFE RANGE (J5 roll + ears) =================
// Arm Doctor holds the head's one Bluetooth link (head_link.py): this page never connects anything, it only asks Arm Doctor.
// The head's servos give no feedback: you step them with SERVO commands, mark the ends, and RANGE saves them on the head.
const HD={on:false,saved:null,now:{roll:null,ears:null},set:{roll:{},ears:{}},polling:false};
const HD_J={roll:{name:"J5 head roll",marks:[["min","One end"],["zero","Straight"],["max","Other end"]]},ears:{name:"Ears",marks:[["zero","Closed"],["max","Widest"]]}};
const HD_HOLD=8;                             // s the Follow page's camera lines wait after each step, so they don't fight your test
function hdStat(t){$("#hdStat").textContent=t}
function hdShow(d){                          // Arm Doctor's head status, on this tab and in the top bar
  const was=HD.on;HD.on=!!d.connected;
  const t=HD.on?`connected (Bluetooth)${d.boot?" · last start: "+d.boot:""}${d.drops?" · dropped "+d.drops+"×":""}`:(d.head_error||"looking for BunnyHead…");
  hdStat(t);CX.st=d;cxButton();if(CX.open&&!CX.busy)cxDraw();
  if(HD.on&&!was&&!HD.saved)hdRead();
  if(HD.on!==was)drawHead();
}
async function hdPoll(){if(HD.polling)return;HD.polling=true;try{hdShow(await api("head_status"))}catch(e){hdStat("Arm Doctor isn't answering")}finally{HD.polling=false}}
async function hdConnect(){hdStat("connecting…");try{hdShow(await api("head_connect"))}catch(e){}}
async function hdSend(line,expect){
  if(!HD.on)return null;
  try{const d=await api("head_send",{line,expect,hold:HD_HOLD});hdShow(d);
    if(d.reply&&d.reply.startsWith("range ")){const v=d.reply.split(/\s+/);HD.saved={roll:{min:+v[2],zero:+v[3],max:+v[4]},ears:{zero:+v[6],max:+v[7]}}}
    if(d.reply&&d.reply.startsWith("err"))msg("#hdMsg","bad","The head said: "+d.reply);
    if(!expect)return null;
    return d.reply&&!d.reply.startsWith("err")?d.reply:null}
  catch(e){msg("#hdMsg","bad","Send failed: "+e.message);return null}
}
async function hdRead(){
  const r=await hdSend("RANGE","range");
  if(!r){msg("#hdMsg","warn","The head didn't answer RANGE. Its code is older than this page: upload the latest BunnyHead.ino from the repo once (firmware/head/BunnyHead), then connect again.");return}
  HD.set={roll:{...HD.saved.roll},ears:{...HD.saved.ears}};
  HD.now={roll:HD.saved.roll.zero,ears:HD.saved.ears.zero};
  drawHead();
}
async function hdStep(k,d){
  if(HD.now[k]==null)return;
  const v=Math.max(0,Math.min(180,HD.now[k]+d));
  const r=await hdSend(`SERVO ${k.toUpperCase()} ${v}`,"ok servo");
  if(r){HD.now[k]=v;drawHead()}
}
function hdMark(k,m){if(HD.now[k]==null)return;HD.set[k][m]=HD.now[k];drawHead()}
function hdValid(){const r=HD.set.roll,e=HD.set.ears;
  if(r.min==null||r.zero==null||r.max==null||e.zero==null||e.max==null)return "Set every mark first.";
  if(!((r.min<r.zero&&r.zero<r.max)||(r.min>r.zero&&r.zero>r.max)))return "J5: Straight has to be between the two ends.";
  if(Math.abs(e.max-e.zero)<2)return "Ears: Closed and Widest are the same angle.";
  return ""}
function drawHead(){
  const pctA=v=>(100*v/180).toFixed(2)+"%";
  $("#hdRows").innerHTML=Object.entries(HD_J).map(([k,J5])=>{
    const s=HD.set[k]||{},sv=HD.saved&&HD.saved[k],now=HD.now[k];
    const ends=k=="roll"?[s.min,s.max]:[s.zero,s.max];
    const lo=Math.min(...ends.filter(v=>v!=null)),hi=Math.max(...ends.filter(v=>v!=null));
    const rng=ends.every(v=>v!=null)?`<span class="rng" style="left:${pctA(lo)};width:${pctA(hi-lo)}"></span>`:"";
    const mk=J5.marks.map(([m])=>s[m]!=null?`<span class="mk ${m=="zero"?"z":""}" style="left:${pctA(s[m])}"></span>`:"").join("");
    const nw=now!=null?`<span class="now" style="left:${pctA(now)}"></span>`:"";
    const savedTxt=!sv?"–":k=="roll"?`${sv.min}° · ${sv.zero}° · ${sv.max}°`:`${sv.zero}° → ${sv.max}°`;
    const steps=[-10,-2,2,10].map(d=>`<button data-hs="${k}" data-d="${d}" ${HD.on?"":"disabled"}>${d<0?"◀ "+(-d):d+" ▶"}</button>`).join(" ");
    const marks=J5.marks.map(([m,label])=>`<button data-hm="${k}" data-m="${m}" ${HD.on?"":"disabled"}>${label}${s[m]!=null?": "+s[m]+"°":""}</button>`).join(" ");
    return `<tr><td>${J5.name}</td><td><div class="bar">${rng}${mk}${nw}</div></td><td>${now!=null?now+"°":"–"}</td><td style="white-space:nowrap">${steps}</td><td>${marks}</td><td>${savedTxt}</td></tr>`}).join("");
  $$("[data-hs]").forEach(b=>b.onclick=()=>hdStep(b.dataset.hs,+b.dataset.d));
  $$("[data-hm]").forEach(b=>b.onclick=()=>hdMark(b.dataset.hm,b.dataset.m));
  hdButtons();
}
function hdButtons(){const on=HD.on&&!!HD.saved;$("#hdSave").disabled=!on;$("#hdTest").disabled=!on;$("#hdCancel").disabled=!on}
async function hdSave(){
  const bad=hdValid();if(bad){msg("#hdMsg","warn",bad);return}
  const r=HD.set.roll,e=HD.set.ears;
  const a=await hdSend(`RANGE ROLL ${r.min} ${r.zero} ${r.max}`,"range"),b=await hdSend(`RANGE EARS ${e.zero} ${e.max}`,"range");
  if(!a||!b){msg("#hdMsg","bad","The head didn't confirm. Check the connection and press Save again.");return}
  HD.now={roll:HD.saved.roll.zero,ears:HD.saved.ears.zero};await hdSend("CENTER","ok");drawHead();
  msg("#hdMsg","ok",`Saved on the head. J5 ${HD.saved.roll.min}° · ${HD.saved.roll.zero}° (straight) · ${HD.saved.roll.max}°, ears ${HD.saved.ears.zero}° (closed) → ${HD.saved.ears.max}°. The head is back straight with the ears closed.`);
}
async function hdTest(){
  const r=HD.saved.roll,lim=[r.min-r.zero,r.max-r.zero].sort((x,y)=>x-y);   // ROLL is in degrees from straight (ROLL_DIR = +1 on the head)
  msg("#hdMsg","info","Testing the saved range: one end, straight, the other end, then the ears.");
  for(const [line,ms] of [[`ROLL ${lim[0]}`,1600],["ROLL 0",1400],[`ROLL ${lim[1]}`,1600],["ROLL 0",1400],[`EARS ${Math.abs(HD.saved.ears.max-HD.saved.ears.zero)}`,900],["EARS 0",900]]){
    await hdSend(line,"ok");await new Promise(r=>setTimeout(r,ms))}
  HD.now={roll:r.zero,ears:HD.saved.ears.zero};drawHead();msg("#hdMsg","ok","Test done. If it went past where it should, step it again and Save.");
}
async function hdCancel(){HD.set={roll:{...HD.saved.roll},ears:{...HD.saved.ears}};HD.now={roll:HD.saved.roll.zero,ears:HD.saved.ears.zero};await hdSend("CENTER","ok");drawHead();msg("#hdMsg","","")}
$("#hdSave").onclick=hdSave;$("#hdTest").onclick=hdTest;$("#hdCancel").onclick=hdCancel;
drawHead();hdPoll();setInterval(hdPoll,1500);

// ================= CONNECTIONS (right end of the top bar): the head's Bluetooth, the arm's port, release everything =================
const CX={open:false,st:null,devs:null,scanning:false,busy:false,note:""};
const escA=t=>String(t==null?"":t).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function cxState(d){if(!d)return["","Head: …"];if(d.connected)return["ok","Head: connected"];if(d.head=="off")return["","Head: disconnected"];
  if(d.head=="no-bleak")return["bad","Head: needs setup"];return["wait",d.head=="connecting"?"Head: connecting…":"Head: looking…"]}
function cxButton(){const[k,t]=cxState(CX.st);$("#cxBtn").innerHTML=`<i class="dot ${k}"></i> ${t} ▾`}
function cxUp(s){if(s<90)return s+" s";if(s<5400)return Math.round(s/60)+" min";return(s/3600).toFixed(1)+" h"}
async function cxRun(){try{CX.run=await api("running")}catch(e){CX.run=null}if(CX.open&&!CX.busy)cxDraw()}
function cxRestarting(){
  document.body.innerHTML='<p style="font:16px sans-serif;padding:40px">Restarting Arm Doctor… it lets go of the arm and the head, then opens again.</p>';
  const t0=Date.now(),was=CX.run&&CX.run.pid;
  const iv=setInterval(async()=>{try{const h=await api("hello");if(h.pid&&h.pid!=was){clearInterval(iv);location.reload()}}catch(e){}
    if(Date.now()-t0>40000){clearInterval(iv);document.body.innerHTML='<p style="font:16px sans-serif;padding:40px">Arm Doctor didn\'t come back. Start ARM_DOCTOR.bat again.</p>'}},1000)}
function cxApp(){
  const r=CX.run,u=CX.upd;let a=`<h4>Arm Doctor</h4>`;
  if(!r)a+=`<div class="note">Checking what's running…</div>`;
  else{const v=r.version||{};
    a+=`<div class="note">${v.branch?`Version <b>${escA(v.branch)} · ${escA(v.commit)}</b> · `:""}running since ${escA(r.started)} (process ${r.pid})${r.demo?" · demo":""}</div>`;
    const ap=(r.ports||[]).filter(p=>p.kind=="arm");
    a+=ap.length?ap.map(p=>`<div class="note">Servo adapter ${escA(p.device)}: <b>${escA(p.state)}</b></div>`).join(""):`<div class="note">No servo adapter plugged in.</div>`;
    a+=r.others.length?`<div class="why">Also running on this laptop:</div>`+r.others.map(o=>`<div class="dev"><b>${/desk_arm_bus/.test(o.cmd)?"desk_arm_bus.py":"another Arm Doctor"}<br><small>process ${o.pid}</small></b><button data-kill="${o.pid}">End it</button></div>`).join("")
      :`<div class="note">No other Arm Doctor is running.</div>`}
  a+=`<div class="row"><button id="cxUpd" ${CX.updBusy?"disabled":""}>${CX.updBusy?"Checking GitHub…":"Check for update"}</button><button id="cxRestart">Restart</button><button id="cxRe" title="Check again">↻</button></div>`;
  if(u){if(u.error)a+=`<div class="why">${escA(u.error)}</div>`;
    else if(!u.behind)a+=`<div class="note">Up to date with GitHub (${escA(u.branch)}).</div>`;
    else{a+=`<div class="note"><b>${u.behind} new change${u.behind>1?"s":""}</b> on ${escA(u.branch)}:<br>${u.new.map(x=>"· "+escA(x)).join("<br>")}</div>`;
      if(u.dirty&&u.dirty.length)a+=`<div class="why">Changed on this laptop: ${escA(u.dirty.join(", "))}. If the update touches the same files it stops, and nothing of yours is lost.</div>`;
      a+=`<div class="row"><button class="pri" id="cxApply">Update and restart</button></div>`}}
  return a+"<hr>";
}
function cxDraw(){
  const d=CX.st||{},[k,t]=cxState(d),who=escA(d.picked||"BunnyHead")+(d.address?` <small>${escA(d.address)}</small>`:"");
  let h=cxApp()+`<h4>Head · Bluetooth</h4><div class="st"><i class="dot ${k}"></i> ${d.connected?`Connected to ${who}`:escA(t.replace("Head: ",""))}</div>`;
  if(d.connected)h+=`<div class="note">Up ${cxUp(d.up_s||0)}${d.boot?" · last start: "+escA(d.boot)+(d.boot=="brownout"?" (the servos pulled its power down)":""):""}${d.drops?" · dropped "+d.drops+"×":""}</div>`;
  else if(d.head_error)h+=`<div class="why">${escA(d.head_error)}</div>`;
  if(!d.connected&&d.head!="off"&&d.head!="no-bleak")h+=`<div class="note">Trying to connect to ${who}…</div>`;
  if(d.history&&d.history.length)h+=`<details><summary class="note">What happened (${d.history.length})</summary><div class="note">${d.history.slice(-6).reverse().map(escA).join("<br>")}</div></details>`;
  h+=`<div class="row">${d.connected||d.want?`<button id="cxDisc">Disconnect</button>`:`<button class="pri" id="cxConn">Connect</button>`}<button id="cxScan" ${CX.scanning?"disabled":""}>${CX.scanning?"Scanning… (5 s)":"Scan for heads"}</button></div>`;
  if(CX.devs){h+=CX.devs.length?CX.devs.map((v,i)=>`<div class="dev"><b>${escA(v.name)}${v.head?"":" <small>(not a head?)</small>"}<br><small>${escA(v.address)}${v.rssi!=null?" · signal "+v.rssi+" dBm":""}</small></b>${d.address==v.address&&d.connected?"<small>connected</small>":`<button data-dev="${i}" ${v.head?'class="pri"':""}>Connect</button>`}</div>`).join("")
    :`<div class="why">No heads found. Is the head powered (the arm's 12 V on)? If another program or a Chrome tab holds it, it may not show up: close those and scan again.</div>`}
  const pt=$("#port"),po=pt.options[pt.selectedIndex];
  h+=`<hr><h4>Arm · servo bus</h4><div class="note">Port: <b>${escA(po?po.textContent:"none")}</b>. Change it with Arm port on the left.</div>`;
  h+=`<hr><div class="row"><button class="danger" id="cxRel">Release everything</button><button id="cxQuit">Quit Arm Doctor</button></div><div class="note">Release everything stops follow, recording and playback (the servo port is free) and disconnects the head. Quit does the same and closes Arm Doctor.${CX.note?"<br><b>"+escA(CX.note)+"</b>":""}</div>`;
  $("#cxPanel").innerHTML=h;
  const on=(id,f)=>{const b=$("#"+id);if(b)b.onclick=f};
  on("cxConn",async()=>{CX.note="";hdShow(await api("head_connect"))});
  on("cxDisc",async()=>{CX.note="";hdShow(await api("head_disconnect"))});
  on("cxScan",async()=>{CX.scanning=true;cxDraw();try{const r=await api("head_scan",{seconds:5});CX.devs=r.devices||[];CX.note=r.ok?"":(r.error||"");hdShow(r)}catch(e){CX.note="Scan failed"}CX.scanning=false;cxDraw()});
  $$("#cxPanel [data-dev]").forEach(b=>b.onclick=async()=>{const v=CX.devs[+b.dataset.dev];CX.note="";hdShow(await api("head_connect",{address:v.address,name:v.name}))});
  on("cxUpd",async()=>{CX.updBusy=true;cxDraw();try{CX.upd=await api("update_check")}catch(e){CX.upd={error:"Arm Doctor didn't answer."}}CX.updBusy=false;cxDraw()});
  on("cxApply",async()=>{CX.busy=true;let r;try{r=await api("update_apply")}catch(e){r={error:"Arm Doctor didn't answer."}}CX.busy=false;
    if(r.error){CX.upd={error:r.error};cxDraw()}else if(r.restarting)cxRestarting();else{CX.upd=null;CX.note=r.note||"Up to date.";cxRun()}});
  on("cxRestart",async()=>{if(!confirm("Restart Arm Doctor? It lets go of the arm and the head, then opens again."))return;try{await api("restart")}catch(e){}cxRestarting()});
  on("cxRe",()=>{CX.run=null;cxDraw();cxRun()});
  $$("#cxPanel [data-kill]").forEach(b=>b.onclick=async()=>{if(!confirm("End that copy? It stops whatever it's doing with the arm or the head."))return;try{CX.run=await api("end_process",{pid:+b.dataset.kill})}catch(e){}cxDraw()});
  on("cxRel",async()=>{const r=await api("release_all");CX.note="Released: the servo port is free and the head is disconnected.";hdShow(r)});
  on("cxQuit",async()=>{if(!confirm("Quit Arm Doctor? It lets go of the arm and the head."))return;try{await api("quit")}catch(e){}document.body.innerHTML='<p style="font:16px sans-serif;padding:40px">Arm Doctor is closed. The arm and the head are free. Start it again with ARM_DOCTOR.bat.</p>'});
}
$("#cxBtn").onclick=e=>{e.stopPropagation();CX.open=!CX.open;$("#cxPanel").hidden=!CX.open;if(CX.open){cxDraw();cxRun()}};
$("#cxPanel").onclick=e=>e.stopPropagation();
document.addEventListener("click",()=>{if(CX.open){CX.open=false;$("#cxPanel").hidden=true}});
cxButton();

// ================= HEAD CODE: upload BunnyHead.ino over the head's USB cable =================
const FWS={poll:null};
async function fwInfo(){
  const d=await api("fw_info"),sel=$("#fwPort"),keep=sel.value;
  sel.innerHTML=d.ports.map(p=>`<option value="${escA(p.device)}" ${p.kind=="arm"?"disabled":""}>${escA(p.device)} — ${escA(p.desc)}${p.kind=="head"?" (looks like the head)":p.kind=="arm"?" (the arm's servo adapter)":""}</option>`).join("")||"<option value=''>no USB ports</option>";
  const hd=d.ports.find(p=>p.kind=="head");if(keep&&d.ports.some(p=>p.device==keep&&p.kind!="arm"))sel.value=keep;else if(hd)sel.value=hd.device;else{const o=d.ports.find(p=>p.kind!="arm");if(o)sel.value=o.device}
  if(!d.sketch)msg("#fwMsg","bad","Can't find firmware/head/BunnyHead/BunnyHead.ino next to this app. Keep the repo's folders as they are.");
  else if(!d.cli)msg("#fwMsg","warn","Arduino tools not found on this laptop. Install Arduino IDE 2 (it includes them), then come back. Or upload BunnyHead.ino from the Arduino IDE: Board XIAO_ESP32C5, USB CDC On Boot Enabled.");
  else if(!hd)msg("#fwMsg","warn","No port looks like the head yet. Plug the head's USB-C into this laptop and press ↻. If it still doesn't show, hold BOOT on the head while you plug it in.");
  else msg("#fwMsg","ok",`Head found on <b>${escA(hd.device)}</b>. Arduino tools found.`);
  if(d.running)fwPoll();
}
async function fwPoll(){clearInterval(FWS.poll);$("#fwLog").hidden=false;$("#fwGo").disabled=true;
  FWS.poll=setInterval(async()=>{const r=await api("fw_status"),L=$("#fwLog"),end=L.scrollTop+L.clientHeight>=L.scrollHeight-20;L.textContent=r.log;if(end)L.scrollTop=L.scrollHeight;
    $("#fwState").textContent=r.running?"uploading…":r.ok?"done ✓":r.ok===false?"failed":"";
    if(!r.running){clearInterval(FWS.poll);$("#fwGo").disabled=false;msg("#fwMsg",r.ok?"ok":"bad",r.ok?"Uploaded. The head is restarting with the new code.":"It didn't upload: the log below says why.")}},700)}
$("#fwGo").onclick=async()=>{const port=$("#fwPort").value,board=$("#fwBoard").value;if(!port)return msg("#fwMsg","warn","Pick the head's USB port.");
  const d=await api("fw_upload",{port,board});if(d.error)return msg("#fwMsg","bad",escA(d.error));msg("#fwMsg","info","Compiling and uploading… keep the head plugged in.");fwPoll()};
$("#fwRefresh").onclick=fwInfo;

// ================= POSES, ANIMATIONS, DANCE, BLENDER LINK =================
// Everything here moves the arm through Arm Doctor's follow loop (follow_frame), the one place the safety rules live:
// safe ranges (clamped and counted), no big jumps, the servos' speed and acceleration limits, the watchdog, the temperature stop.
const PZ={poses:{},sign:{},front:3091,q:null,anim:null,hold:null,teach:null,clamped:{}};
const QK=["q1","q2","q3","q4"],SPD=4096/360;
const pzSleep=ms=>new Promise(r=>setTimeout(r,ms));
function pzDeg(pos){if(!pos)return null;const q={};for(const i of [1,2,3,4]){const st=pos[i]??pos[String(i)];if(st==null)return null;const sg=+PZ.sign[i]||1,z=i==1?PZ.front:2048;q["q"+i]=sg*(st-z)/SPD}return q}
function pzFmt(q){return QK.map(k=>(q[k]>=0?"":"")+Math.round(q[k])).join(" · ")}
function pzSafety(d,box){
  if(!d)return;if(d.busy_with){msg(box,"warn",`The ${escA(d.busy_with)} is driving the arm right now. Stop it there first.`);return}
  if(d.error){msg(box,"bad",escA(d.error));return}
  const c=d.clamped||{},n=Object.entries(c).filter(([k,v])=>v>0);
  if(n.length&&JSON.stringify(c)!==JSON.stringify(PZ.clamped)){PZ.clamped=c;msg(box,"warn","Held at the safe range edge: "+n.map(([k,v])=>`J${k} (${v}×)`).join(", ")+". That joint can't go further than its saved safe range.")}
}
const PZ_GO={safe:25,normal:45,fast:80};       // °/s at most for Go, by speed mode
$("#pzSpeed").onchange=async e=>{try{const r=await api("speed_mode",{mode:e.target.value});PZ.mode=r.mode}catch(x){}};
async function pzLoad(){
  try{const m=await api("speed_mode");PZ.mode=m.mode;$("#pzSpeed").value=m.mode}catch(e){}
  try{const d=await api("poses");PZ.poses=d.poses||{}}catch(e){}
  try{const f=await api("follow_settings");PZ.sign=f.sign||{};PZ.front=f.front||3091}catch(e){}
  try{const r=await api("files");$("#pzRec").innerHTML=(r.recordings||[]).map(n=>`<option>${escA(n)}</option>`).join("")||"<option value=''>no recordings yet</option>"}catch(e){}
  pzDraw();dzMovesDraw();
}
function pzDraw(){
  $("#pzRows").innerHTML=Object.entries(PZ.poses).map(([n,v])=>`<tr><td><b>${escA(n)}</b>${v.builtin?"":" <small>(yours)</small>"}${v.taught?` <small>taught ${escA(v.taught)}</small>`:""}</td><td>${pzFmt(v.q)}</td>
    <td style="white-space:nowrap"><button data-go="${escA(n)}">Go</button> <button data-teach="${escA(n)}">Teach</button>${v.prev||(!v.builtin)||v.taught?` <button data-undo="${escA(n)}">Undo</button>`:""}${v.builtin?"":` <button data-del="${escA(n)}">Delete</button>`}</td></tr>`).join("");
  $$("[data-go]").forEach(b=>b.onclick=()=>pzGo(b.dataset.go));
  $$("[data-teach]").forEach(b=>b.onclick=()=>pzTeachStart(b.dataset.teach));
  $$("[data-undo]").forEach(b=>b.onclick=async()=>{const r=await api("pose_undo",{name:b.dataset.undo});if(r.error)return msg("#pzMsg","bad",escA(r.error));PZ.poses=r.poses;pzDraw();msg("#pzMsg","ok",`${escA(b.dataset.undo)} is back to its previous values.`)});
  $$("[data-del]").forEach(b=>b.onclick=async()=>{if(!confirm("Delete the pose "+b.dataset.del+"?"))return;const r=await api("pose_delete",{name:b.dataset.del});if(r.error)return msg("#pzMsg","bad",escA(r.error));PZ.poses=r.poses;pzDraw()});
}
async function pzEnsure(box){                 // the follow loop running (it glides upright first), ready for frames
  const st=await api("link_status");if(st.following&&/Following/.test(st.msg||""))return true;
  const r=await api("link_start",{limit:40});if(r.error){msg(box,"bad",escA(r.error));return false}
  msg(box,"info","Gliding upright first…");
  for(let k=0;k<60;k++){await pzSleep(250);const s2=await api("link_status");if(s2.error){msg(box,"bad",escA(s2.error));return false}if(s2.following&&/Following/.test(s2.msg||""))return true;if(!s2.following&&k>4){msg(box,"bad",escA(s2.msg||"The arm didn't start."));return false}}
  msg(box,"bad","The arm didn't get ready in 15 s.");return false
}
async function pzFrame(q,src,fast,box){const d=await api("follow_frame",{q,source:src,fast:!!fast});pzSafety(d,box);if(d.pos)PZ.q=pzDeg(d.pos)||PZ.q;return d}
const foldish=q=>q&&q.q3>115&&q.q2<-25;
function pzStopMotion(){clearInterval(PZ.hold);PZ.hold=null;PZ.anim=null}
async function pzGo(name,box="#pzMsg"){
  if(DZ.on)dzStop(false);pzStopMotion();
  const goal=PZ.poses[name]&&PZ.poses[name].q;if(!goal)return;
  if(!await pzEnsure(box))return;
  const r0=await pzFrame(PZ.q||{q1:0,q2:0,q3:0,q4:0},"poses",false,box);if(r0.busy_with)return;
  let from={...(PZ.q||{q1:0,q2:0,q3:0,q4:0})};
  const legs=(foldish(goal)||foldish(from))&&name!=="bunny"&&PZ.poses.bunny?[{...PZ.poses.bunny.q,q1:from.q1},goal]:[goal];
  const tok={};PZ.anim=tok;$("#pzState").textContent="moving to "+name+"…";
  for(const to of legs){
    const T=Math.max(0.8,Math.max(...QK.map(k=>Math.abs(to[k]-from[k])))/(PZ_GO[PZ.mode]||45));   // the speed mode's pace at most, eased in and out
    const t0=performance.now();
    while(PZ.anim===tok){const u=Math.min(1,(performance.now()-t0)/1000/T),e=u*u*(3-2*u),q={};for(const k of QK)q[k]=from[k]+(to[k]-from[k])*e;
      const d=await pzFrame(q,"poses",false,box);if(d.busy_with||d.error||!d.following){PZ.anim=null;$("#pzState").textContent="";return}
      if(u>=1)break;await pzSleep(50)}
    if(PZ.anim!==tok)return;from={...to};
  }
  $("#pzState").textContent=`holding ${name}`;msg(box,"ok",`At ${escA(name)}, holding.`);
  PZ.hold=setInterval(()=>api("follow_frame",{q:goal,source:"poses"}).then(d=>pzSafety(d,box)),500);   // keep the watchdog fed while it holds
}
async function pzTeachStart(name){
  if(!confirm("Teach mode turns the torque off and the arm goes limp. Hold the arm before you press OK."))return;
  if(DZ.on)dzStop(false);pzStopMotion();
  await api("torque",{on:false});
  PZ.teach=name||"";$("#pzTeach").hidden=false;$("#pzTeachName").textContent=name?`Teaching: ${name}`:"New pose";$("#pzTeachSave").hidden=!name;$("#pzTeachNew").value="";
  msg("#pzMsg","warn","Torque is off. Pose the arm by hand, then save.");
}
async function pzTeachSave(name){
  if(!name)return msg("#pzMsg","warn","Give the new pose a name.");
  const st=await api("status");if(st.error)return msg("#pzMsg","bad",escA(st.error));
  const pos={};for(const i of [1,2,3,4]){const r=st.rows&&(st.rows[i]||st.rows[String(i)]);if(!r)return msg("#pzMsg","bad",`J${i} didn't answer. Check the 12 V and the cables.`);pos[i]=r.pos}
  const q=pzDeg(pos),r=await api("pose_save",{name,q});
  if(r.error)return msg("#pzMsg","bad",escA(r.error));
  PZ.poses=r.poses;pzDraw();$("#pzTeach").hidden=true;PZ.teach=null;
  msg("#pzMsg","ok",`Saved ${escA(name)}: ${pzFmt(q)}°. Torque is still off. Press Go on any pose to move again. Undo puts back the previous values.`);
}
$("#pzNew").onclick=()=>pzTeachStart("");
$("#pzTeachSave").onclick=()=>pzTeachSave(PZ.teach);
$("#pzTeachSaveNew").onclick=()=>pzTeachSave($("#pzTeachNew").value.trim().toLowerCase());
$("#pzTeachCancel").onclick=()=>{$("#pzTeach").hidden=true;PZ.teach=null;msg("#pzMsg","","")};
$("#pzRelease").onclick=async()=>{if(DZ.on)dzStop(false);pzStopMotion();await api("follow_stop");$("#pzState").textContent="";msg("#pzMsg","info","Gliding upright, then holding. ■ Torque OFF relaxes it.")};
$("#pzPlay").onclick=async()=>{const n=$("#pzRec").value;if(!n)return;if(DZ.on)dzStop(false);pzStopMotion();
  const st=await api("link_status");if(st.following){await api("follow_stop");for(let k=0;k<40;k++){await pzSleep(250);if(!(await api("link_status")).following)break}}
  const d=await api("play",{name:n,limit:40});if(d.error)return msg("#pzRecMsg","bad",escA(d.error));msg("#pzRecMsg","warn",`<b>Keep hands clear.</b> Playing ${escA(n)} (${(+d.seconds).toFixed(1)} s) after a slow move to its start.`)};
$("#pzStop").onclick=async()=>{await api("job_stop",{});await api("torque",{on:false});msg("#pzRecMsg","info","Stopped. Torque off.")};

// ---------------- dance: beat from the microphone or a set tempo, small moves layered on Bunny ----------------
const DZ={on:false,ctx:null,stream:null,an:null,data:null,avg:0,last:0,beats:[],n:0,beatT:0,timer:null,turn:0,moves:{hop:true,wiggle:true,turn:true,face:true,grip:true}};
const DZ_LABEL={hop:"Hops",wiggle:"Butt wiggle",turn:"Base turns",face:"Faces",grip:"Gripper"};
const DZ_FACES=["happy","love","wink","surprised","happy","curious"];
function dzMovesDraw(){$("#dzMoves").innerHTML=Object.keys(DZ.moves).map(k=>`<label><input type="checkbox" data-dz="${k}" ${DZ.moves[k]?"checked":""}> ${DZ_LABEL[k]}</label>`).join(" ");
  $$("[data-dz]").forEach(c=>c.onchange=()=>DZ.moves[c.dataset.dz]=c.checked)}
async function dzStart(){
  if(DZ.on)return;pzStopMotion();
  const base=PZ.poses.bunny&&PZ.poses.bunny.q;if(!base)return msg("#dzMsg","bad","No Bunny pose.");
  if($("#dzSrc").value=="mic"){
    try{DZ.stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:false,noiseSuppression:false,autoGainControl:false}})}
    catch(e){return msg("#dzMsg","bad","No microphone ("+escA(e.message)+"). Pick Set tempo, or allow the microphone.")}
    DZ.ctx=new (window.AudioContext||window.webkitAudioContext)();const src=DZ.ctx.createMediaStreamSource(DZ.stream);
    DZ.an=DZ.ctx.createAnalyser();DZ.an.fftSize=1024;DZ.an.smoothingTimeConstant=0.2;src.connect(DZ.an);DZ.data=new Uint8Array(DZ.an.frequencyBinCount);
  }
  // go to Bunny first (through the safety layer like any pose), then dance from there
  await pzGo("bunny","#dzMsg");if(!PZ.hold)return;pzStopMotion();
  Object.assign(DZ,{on:true,avg:0,last:0,beats:[],n:0,beatT:-9,turn:0});$("#dzState").textContent="dancing";msg("#dzMsg","ok","Dancing. Stop to end it.");
  const t0=performance.now();
  DZ.timer=setInterval(()=>{const now=(performance.now()-t0)/1000;dzListen(now);dzFrame(now,base)},50);
}
function dzListen(now){                      // a beat: the bass gets much louder than its recent average
  if($("#dzSrc").value=="bpm"){const per=60/Math.max(60,Math.min(160,+$("#dzBpm").value||100));if(now-DZ.last>=per){DZ.last=now;dzBeat(now)}return}
  if(!DZ.an)return;DZ.an.getByteFrequencyData(DZ.data);const binHz=DZ.ctx.sampleRate/DZ.an.fftSize,top=Math.max(2,Math.round(150/binHz));
  let e=0;for(let i=1;i<=top;i++)e+=DZ.data[i];e/=top;
  const was=DZ.avg;DZ.avg=DZ.avg*0.9+e*0.1;
  if(e>40&&e>was*1.35&&now-DZ.last>0.28){DZ.beats.push(now-DZ.last);if(DZ.beats.length>8)DZ.beats.shift();DZ.last=now;dzBeat(now)}
}
function dzBeat(now){
  DZ.n++;DZ.beatT=now;const b=$("#dzBeat");b.style.background="var(--accent)";setTimeout(()=>b.style.background="#ccc",120);
  if(DZ.moves.turn&&DZ.n%4==1)DZ.turn=DZ.turn>0?-1:1;                  // the base swings to the other side every 4 beats
  // the head: at most one command per beat, eased by the head itself (so its 5 V isn't pulled by everything at once)
  if(!(CX.st&&CX.st.connected))return;
  if(DZ.moves.face&&DZ.n%4==0)api("head_send",{line:"FACE "+DZ_FACES[(DZ.n/4)%DZ_FACES.length]});
  else if(DZ.moves.grip&&DZ.n%2==1)api("head_send",{line:"EARS "+(DZ.n%4==1?12:2)});
  const per=DZ.beats.length?DZ.beats.slice().sort((a,b)=>a-b)[DZ.beats.length>>1]:0;
  $("#dzState").textContent=per>0.25&&per<1.2?`dancing · about ${Math.round(60/per)} BPM`:"dancing";
}
function dzFrame(now,base){
  const k=+$("#dzSize").value||1,u=(now-DZ.beatT)/0.32,p=u>=0&&u<1?Math.sin(Math.PI*u):0,side=DZ.n%2?1:-1;
  const q={...base};
  if(DZ.moves.hop){q.q3-=9*k*p;q.q2+=4*k*p}                               // a little pop up on the beat
  if(DZ.moves.wiggle){q.q2+=side*4*k*p}                                   // the "butt": shoulder leans one way, then the other
  q.q4=base.q4-((q.q2-base.q2)+(q.q3-base.q3));                         // the head stays level through hops and wiggles
  if(DZ.moves.turn){DZ.tq=(DZ.tq||0)+((DZ.turn*14*k)-(DZ.tq||0))*0.08;q.q1=base.q1+DZ.tq}   // eased swing at the base
  api("follow_frame",{q,source:"dance",fast:true}).then(d=>{pzSafety(d,"#dzMsg");if(d.busy_with||d.error||d.following===false)dzStop(false)});
}
function dzStop(home=true){
  clearInterval(DZ.timer);DZ.timer=null;DZ.on=false;DZ.tq=0;
  if(DZ.stream){DZ.stream.getTracks().forEach(t=>t.stop());DZ.stream=null}if(DZ.ctx){DZ.ctx.close();DZ.ctx=null;DZ.an=null}
  $("#dzState").textContent="";if(home){pzGo("bunny","#dzMsg");if(CX.st&&CX.st.connected)api("head_send",{line:"CENTER"})}
}
$("#dzGo").onclick=dzStart;$("#dzStop").onclick=()=>dzStop(true);
setInterval(async()=>{if($("#posesMode").style.display!="block")return;try{const s=await api("link_status");
  $("#blState").textContent=s.source=="blender"&&s.age<1.5?"Blender is driving the arm.":s.following?`The ${s.source||"follow tab"} is driving the arm.`:"Nothing is driving the arm."}catch(e){}},1500);
</script></body></html>"""


def _local(path, body=b"{}", timeout=1.5):
    """POST to an Arm Doctor on this laptop. No proxy: Windows' system proxy would get 127.0.0.1 otherwise."""
    import urllib.request
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return op.open(urllib.request.Request(f"http://{HOST}:{PORT_HTTP}{path}", data=body, method="POST"), timeout=timeout)


def _port_in_use():
    """Is anything listening on Arm Doctor's port? A plain connect: refused means free."""
    import socket
    sk = socket.socket(socket.AF_INET, socket.SOCK_STREAM); sk.settimeout(0.7)
    try:
        sk.connect((HOST, PORT_HTTP)); return True
    except OSError:
        return False
    finally:
        sk.close()


def _other_copy():
    """Something on our port: an Arm Doctor answers hello with its pid; anything else gives {"app": "?"}. Free: None."""
    if not _port_in_use(): return None
    try: return json.loads(_local("/api/hello").read() or b"{}")
    except Exception: return {"app": "?"}


def _quiet(cmd, timeout=15):
    import subprocess
    flags = {"creationflags": 0x08000000} if os.name == "nt" else {}     # CREATE_NO_WINDOW
    try: return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout, **flags).stdout or ""
    except Exception: return ""


def _port_owner():
    """Process id listening on our port, or None."""
    if os.name == "nt":
        for line in _quiet(["netstat", "-ano", "-p", "TCP"]).splitlines():
            w = line.split()
            if len(w) >= 5 and w[1].endswith(f":{PORT_HTTP}") and w[3].upper() == "LISTENING" and w[4].isdigit(): return int(w[4])
        return None
    out = _quiet(["lsof", "-t", f"-iTCP:{PORT_HTTP}", "-sTCP:LISTEN"]).split()
    return int(out[0]) if out and out[0].isdigit() else None


def _proc_cmdline(pid):
    if os.name == "nt":
        return _quiet(["powershell", "-NoProfile", "-Command",
                       f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"]).strip()
    return _quiet(["ps", "-o", "args=", "-p", str(int(pid))]).strip()


def _proc_kill(pid):
    if os.name == "nt": _quiet(["taskkill", "/PID", str(int(pid)), "/F", "/T"])
    else:
        import signal
        try: os.kill(int(pid), signal.SIGKILL)
        except Exception: pass


def _wait_free(seconds):
    for _ in range(int(seconds / 0.25)):
        if not _port_in_use(): return True
        time.sleep(0.25)
    return not _port_in_use()


def _take_over():
    """Close an older Arm Doctor that is still running (a hidden window, an old console), so it lets go of the arm and
    the head. If it won't close, end it, but only if it really is Arm Doctor (its command line says arm_doctor.py).
    Returns None when the port is free, else why it isn't."""
    other = _other_copy()
    if not other: return None
    if other.get("app") == "arm-doctor":
        print("An older Arm Doctor is still running. Closing it so it lets go of the arm and the head…")
        try: _local("/api/quit", timeout=3)
        except Exception: pass
        if _wait_free(6): return None
    else:
        print(f"Something is using Arm Doctor's port ({PORT_HTTP}) and doesn't answer. Checking what it is…")
    pid = other.get("pid") if isinstance(other.get("pid"), int) else _port_owner()
    if not pid: return None if _wait_free(2) else "something on this laptop holds the port, and Windows won't say what"
    cmd = _proc_cmdline(pid)
    if "arm_doctor" not in cmd.lower():
        return f"another program (process {pid}: {cmd[:80] or 'unknown'}) is using port {PORT_HTTP}"
    print(f"It didn't close by itself: ending it (process {pid}).")
    _proc_kill(pid)
    return None if _wait_free(6) else f"the old Arm Doctor (process {pid}) didn't end"


def _on_close_signals():
    """Ctrl+C, closing the console window, or Windows logging off: let go of everything first."""
    import atexit, signal
    atexit.register(cleanup)
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            try: signal.signal(getattr(signal, name), lambda *_: shutdown())
            except Exception: pass
    if os.name == "nt":
        try:
            import ctypes
            HANDLER = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
            def on_event(ev):               # 2 = the console window was closed, 5/6 = log off / shut down
                cleanup(); return 0
            _on_close_signals.keep = HANDLER(on_event)
            ctypes.windll.kernel32.SetConsoleCtrlHandler(_on_close_signals.keep, True)
        except Exception: pass


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"   # on Windows that flag lets a second copy take the same port: never share it
    daemon_threads = True


def main():
    why = _take_over()
    if why:
        sys.exit(f"Can't start: {why}. Restart the laptop if it keeps happening, and tell me what this said.")
    try: srv = Server((HOST, PORT_HTTP), H)
    except OSError as e: sys.exit(f"Can't start on port {PORT_HTTP}: {e}. Close the other Arm Doctor, then try again.")
    url = f"http://{HOST}:{PORT_HTTP}/"
    _on_close_signals()
    print(f"Arm Doctor running at {url}" + ("  (DEMO: fake servos)" if DEMO else ""))
    h = head_link.get(DEMO)                         # starts looking for the head now, so it's connected before the window opens
    if h.state == "no-bleak": print("Head: " + h.error)
    else: print("Head: Arm Doctor holds the head's Bluetooth link. Connections (top right) scans, connects and disconnects it.")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if "--browser" not in sys.argv:
        try:
            import webview                          # pywebview: Arm Doctor in its own window (Edge WebView2 on Windows)
        except ImportError:
            webview = None
            print("pywebview isn't installed, so Arm Doctor opens in your browser instead. ARM_DOCTOR.bat installs it.")
        if webview:
            print("Arm Doctor is open in its own window. Closing the window lets go of the arm and the head.")
            store = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".window")   # keeps the Follow page's settings between runs
            try:
                webview.create_window("Bunny Arm · Arm Doctor" + (" (demo)" if DEMO else ""), url, width=1440, height=940, min_size=(900, 600))
                try: webview.start(private_mode=False, storage_path=store)
                except TypeError: webview.start()
            except Exception as e:
                print(f"The Arm Doctor window couldn't open ({e}), so it opens in your browser instead.")
            else:
                shutdown()
    print("Keep this window open. Close it (or Ctrl+C) when you're done: that lets go of the arm and the head.")
    try: webbrowser.open(url)
    except Exception: pass
    try:
        while True: time.sleep(1)
    except KeyboardInterrupt:
        pass
    shutdown()


if __name__ == "__main__":
    main()
