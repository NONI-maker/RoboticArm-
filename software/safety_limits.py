"""The arm's safe ranges and speeds, in one place.

Everything that moves the arm reads its limits from here: Arm Doctor's follow loop (poses, dance, recordings,
the Follow tab, the Blender live link), recording playback, pose saving, and the Blender rig (its bone limits
and the speed check are built from the same numbers, see software/blender/). Change a limit here or in the two
files below, and every one of them changes with it.

Where the numbers come from:
  desk_arm_calibration.json   each servo's measured travel in steps (Arm Doctor > Calibrate, 50 steps inside the ends)
  follow_settings.json        each servo's direction ("sign", from the direction check), optional "j1_range", "j1_front",
                              and optional "envelope": {"1": [-120, 90]} to widen or tighten a joint's envelope (degrees)
  ENVELOPE_DEG below          the 3D model's joint ranges (hardware/viewer/vb11.html JOINTS), over which the cable loops
                              were checked (docs/wiring.md); J3 opened to 0 because the real arm runs upright (J3 = 0)
  J1_SAFE / J1_FRONT          the base's travel and front, measured by hand (Dec 4)

A joint's safe range is the tighter of its measured steps and its envelope (once its direction is known, so degrees
can be turned into steps; until then the measured steps alone). The calibration file's steps for J2-J4 are close to
the servos' whole travel (J3 would fold 160 deg backwards), so the envelope is what really holds them. Head roll (J5) and the ears are clamped by the head itself, inside the
range saved on it (Arm Doctor > Move > Head safe range); HEAD_DEFAULT is what it uses until that's set.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CAL_PATH = os.path.join(HERE, "desk_arm_calibration.json")
FOLLOW_SETTINGS = os.path.join(HERE, "follow_settings.json")

JOINTS = [1, 2, 3, 4]
STEPS_PER_TURN = 4096
STEPS_PER_DEG = STEPS_PER_TURN / 360
J1_SAFE = (1707, 4038)        # the base's safe travel, measured by hand (Jin, Dec 4); follow_settings.json "j1_range" overrides
J1_FRONT = 3091               # base position that faces the person at the laptop; follow_settings.json "j1_front" overrides
ENVELOPE_DEG = {1: (-90, 90), 2: (-90, 80), 3: (0, 155), 4: (-80, 80)}   # vb11.html JOINTS (q1..q4), J3 from 0 (upright)
MAX_JUMP_STEPS = 1500         # a bigger step between two goals is refused (it reads as a 0/4095 crossing)
RATE_HZ = 20                  # goals per second (follow loop, recordings)

# Servo speed and acceleration (STS3215 registers: speed in steps/s, acceleration in 100 steps/s²)
SLOW_SPEED, SLOW_ACC = 400, 20                       # gliding to a pose or home, teaching, the first move of a recording
FAST_JOINTS, FAST_SPEED, FAST_ACC = (1, 4), 800, 50  # base + wrist, while a page asks for fast (the dance)
ACC_UNIT = 100                                       # steps/s² per acceleration unit (Feetech STS)
# Live moves and recordings: each frame sets the speed that gets the servo to its goal just as the next frame comes
# (smooth, no stop-and-go), never above the mode's cap. Pick the mode in Arm Doctor > Poses (follow_settings.json "speed_mode").
SPEED_MODES = {"safe": (400, 30), "normal": (800, 60), "fast": (1500, 100)}   # cap (steps/s, ~35 / 70 / 130 deg/s), acceleration
DEFAULT_SPEED_MODE = "normal"

# Head (J5 roll, ears): clamped on the head, in the degrees its ROLL and EARS commands take.
# Firmware defaults (BunnyHead.ino): roll servo 30 / 90 / 150 (= -60..60 around straight), ears 90 -> 115 (0..25).
HEAD_DEFAULT = {"roll": (-60.0, 60.0), "ears": (0.0, 25.0)}
HEAD_SPEED = {"roll": 90.0, "ears": 160.0}           # deg/s the head eases at (ROLL_SPEED, EAR_SPEED)


def load_follow_settings():
    try:
        with open(FOLLOW_SETTINGS) as f: s = json.load(f)
    except Exception:
        s = {}
    s.setdefault("sign", {})
    return s


def load_limits():
    """Measured travel per servo in steps (calibration file), {id: (min, max)}. Calibration and jogging use this."""
    try:
        with open(CAL_PATH) as f:
            return {int(k): (v["min"], v["max"]) for k, v in json.load(f).get("joints", {}).items()}
    except Exception:
        return {}


def follow_zero(s=None):
    """Servo position for 0 deg on each joint: the base faces you; the others are straight up (2048)."""
    s = s if s is not None else load_follow_settings()
    return {1: int(s.get("j1_front", J1_FRONT)), 2: 2048, 3: 2048, 4: 2048}


def envelope(s=None):
    s = s if s is not None else load_follow_settings()
    out = {i: tuple(float(x) for x in ENVELOPE_DEG[i]) for i in JOINTS}
    for k, v in (s.get("envelope") or {}).items():
        try:
            if int(k) in out and len(v) == 2: out[int(k)] = (float(min(v)), float(max(v)))
        except (TypeError, ValueError):
            pass
    return out


def signs(s=None):
    s = s if s is not None else load_follow_settings()
    return {i: int(s["sign"].get(str(i), 0)) for i in JOINTS}


def follow_limits(s=None):
    """The safe range per joint in steps, {id: (lo, hi)}: measured travel, the base's hand-measured travel, and the
    envelope where the joint's direction is known. Every motion source is clamped to this."""
    s = s if s is not None else load_follow_settings()
    lim = load_limits()
    j1 = s.get("j1_range") or J1_SAFE
    lo, hi = lim.get(1, tuple(j1))
    lim[1] = (max(lo, int(j1[0])), min(hi, int(j1[1])))
    zero, sg, env = follow_zero(s), signs(s), envelope(s)
    for i in JOINTS:
        lo, hi = lim.get(i, (0, STEPS_PER_TURN - 1))
        if sg[i] in (1, -1):
            a, b = (zero[i] + sg[i] * d * STEPS_PER_DEG for d in env[i])
            lo, hi = max(lo, int(round(min(a, b)))), min(hi, int(round(max(a, b))))
        lim[i] = (int(lo), int(hi))
    return lim


def deg_limits(s=None):
    """The same safe range per joint in degrees (0 = upright / facing you, + as Arm Doctor and the rig count),
    {id: (lo, hi)}. A joint whose direction isn't checked yet gets its envelope."""
    s = s if s is not None else load_follow_settings()
    lim, zero, sg = follow_limits(s), follow_zero(s), signs(s)
    out = {}
    for i in JOINTS:
        if sg[i] not in (1, -1):
            out[i] = envelope(s)[i]; continue
        a, b = ((p - zero[i]) / (sg[i] * STEPS_PER_DEG) for p in lim[i])
        out[i] = (round(min(a, b), 2), round(max(a, b), 2))
    return out


def speed_mode(s=None):
    s = s if s is not None else load_follow_settings()
    m = s.get("speed_mode", DEFAULT_SPEED_MODE)
    return m if m in SPEED_MODES else DEFAULT_SPEED_MODE


def caps(i, mode=None, fast=False):
    """(speed cap in steps/s, acceleration register) for joint i in this mode; the dance's fast flag lifts J1/J4."""
    spd, acc = SPEED_MODES[mode or speed_mode()]
    if fast and i in FAST_JOINTS: spd, acc = max(spd, FAST_SPEED), max(acc, FAST_ACC)
    return spd, acc


def speed_deg_s(i, fast=False, mode=None):
    return caps(i, mode, fast)[0] / STEPS_PER_DEG


def acc_deg_s2(i, fast=False, mode=None):
    return caps(i, mode, fast)[1] * ACC_UNIT / STEPS_PER_DEG


def head_range(saved=None):
    """Head roll and ears range in head degrees. saved: the head's own RANGE reply as servo angles
    {"roll": {"min", "zero", "max"}, "ears": {"zero", "max"}} (Arm Doctor keeps the last one it saw)."""
    if not saved:
        return {k: tuple(v) for k, v in HEAD_DEFAULT.items()}
    r, e = saved["roll"], saved["ears"]
    a, b = r["min"] - r["zero"], r["max"] - r["zero"]       # ROLL_DIR is +1 in BunnyHead.ino
    return {"roll": (min(a, b), max(a, b)), "ears": (0.0, abs(e["max"] - e["zero"]))}


def summary(saved_head=None):
    """Everything above as one JSON-ready dict (Arm Doctor's /api/limits, the Blender rig)."""
    s = load_follow_settings()
    lim, deg, zero, sg = follow_limits(s), deg_limits(s), follow_zero(s), signs(s)
    return {
        "source": "software/safety_limits.py",
        "joints": {str(i): {"steps": list(lim[i]), "deg": list(deg[i]), "zero_steps": zero[i], "sign": sg[i],
                            "envelope_deg": list(envelope(s)[i]), "max_deg_s": round(speed_deg_s(i, mode=speed_mode(s)), 1),
                            "max_deg_s_fast": round(speed_deg_s(i, True, speed_mode(s)), 1),
                            "max_deg_s2": round(acc_deg_s2(i, mode=speed_mode(s)), 1)}
                   for i in JOINTS},
        "speed_mode": speed_mode(s), "speed_modes": {k: round(v[0] / STEPS_PER_DEG) for k, v in SPEED_MODES.items()},
        "head": {k: list(v) for k, v in head_range(saved_head).items()},
        "head_saved": bool(saved_head),
        "head_speed": HEAD_SPEED,
        "max_jump_steps": MAX_JUMP_STEPS, "rate_hz": RATE_HZ, "steps_per_turn": STEPS_PER_TURN,
    }


if __name__ == "__main__":
    print(json.dumps(summary(), indent=1))
