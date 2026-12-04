#!/usr/bin/env python3
"""Desk Arm bus tool: set up, test and record the 4 Feetech STS3215 servos (J1-J4) on the Waveshare adapter.

Install:  pip install feetech-servo-sdk pyserial
Port:     Windows "COM5" etc. (Device Manager), macOS "/dev/tty.usbmodem...", Linux "/dev/ttyACM0" or "/dev/ttyUSB0"

Commands (run one at a time):
  python desk_arm_bus.py PORT scan                    find every servo on the bus (IDs 1-20)
  python desk_arm_bus.py PORT setid OLD NEW           change one servo's ID. ONLY ONE SERVO PLUGGED IN
  python desk_arm_bus.py PORT center ID               slowly move servo ID to 2048 (mid). Do this before fitting the horn
  python desk_arm_bus.py PORT limit PCT [IDS...]      torque limit in % (default IDs 1-4), e.g. limit 50
  python desk_arm_bus.py PORT read                    live positions, voltage, temperature, load (Ctrl-C to stop)
  python desk_arm_bus.py PORT move ID POS             move ID to POS (0-4095) slowly
  python desk_arm_bus.py PORT torque on|off           all 4 joints; OFF = you can move the arm by hand
  python desk_arm_bus.py PORT record FILE.csv         torque off, pose the arm by hand, samples at 20 Hz until Ctrl-C
  python desk_arm_bus.py PORT play FILE.csv           torque on, plays the recording back (moves to the first pose slowly first)

One-shot commands (finish on their own, safe for Claude Code / scripts):
  python desk_arm_bus.py PORT status                  one reading of position, voltage, temperature, load for J1-J4
  python desk_arm_bus.py PORT record FILE.csv SECONDS torque off, records for SECONDS, then stops by itself
  python desk_arm_bus.py PORT sweep SECONDS           torque off; move every joint by hand to both ends within SECONDS;
                                                      saves min/max (50 steps inside each end) to desk_arm_calibration.json

First-time setup (IDs, centring, safe ranges): run desk_arm_setup.py. Once it has saved
desk_arm_calibration.json, every move and playback here stays inside those ranges.

Written against feetech-servo-sdk 1.0.0 (the version LeRobot uses). Not yet tested on hardware: start with a
torque limit, the arm off the desk edge, and a hand near the power plug.
"""
import csv, json, os, sys, time
import scservo_sdk as scs

BAUD = 1_000_000
JOINTS = [1, 2, 3, 4]                     # J1 base, J2 shoulder, J3 elbow, J4 wrist pitch
# STS3215 control table (same addresses LeRobot uses for sts3215)
ADDR_ID, ADDR_TORQUE, ADDR_ACC, ADDR_GOAL = 5, 40, 41, 42
ADDR_SPEED, ADDR_TORQUE_LIMIT, ADDR_LOCK = 46, 48, 55
ADDR_POS, ADDR_LOAD, ADDR_VOLT, ADDR_TEMP = 56, 60, 62, 63
SLOW_SPEED, SLOW_ACC = 400, 20            # steps/s and acceleration for safe moves

# Safe ranges from desk_arm_setup.py (if it has been run). Every move and playback is clamped to them.
LIMITS = {}
try:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'desk_arm_calibration.json')) as _f:
        LIMITS = {int(k): (v['min'], v['max']) for k, v in json.load(_f).get('joints', {}).items()}
except Exception:
    pass


def clamp(i, pos):
    lo, hi = LIMITS.get(i, (0, 4095))
    return max(lo, min(hi, int(pos)))


def open_bus(port):
    ph = scs.PortHandler(port)
    pk = scs.PacketHandler(0)             # 0 = STS series byte order
    try:
        opened = ph.openPort()
    except Exception as e:
        opened = False
        print(e)
    if not opened:
        sys.exit(f"Can't open {port}. Check the port name and that nothing else (LeRobot, Feetech tool) has it open.")
    if not ph.setBaudRate(BAUD):
        sys.exit(f"Can't set {BAUD} baud on {port}.")
    return ph, pk


def ok(pk, res, err, what):
    if res != scs.COMM_SUCCESS:
        print(f"  {what}: {pk.getTxRxResult(res)}"); return False
    if err:
        print(f"  {what}: servo error {pk.getRxPacketError(err)}")
    return True


def w1(ph, pk, i, a, v, what): return ok(pk, *pk.write1ByteTxRx(ph, i, a, v), what)
def w2(ph, pk, i, a, v, what): return ok(pk, *pk.write2ByteTxRx(ph, i, a, v), what)


def r2(ph, pk, i, a):
    v, res, err = pk.read2ByteTxRx(ph, i, a)
    return v if res == scs.COMM_SUCCESS else None


def r1(ph, pk, i, a):
    v, res, err = pk.read1ByteTxRx(ph, i, a)
    return v if res == scs.COMM_SUCCESS else None


def scan(ph, pk):
    found = []
    for i in range(1, 21):
        model, res, err = pk.ping(ph, i)
        if res == scs.COMM_SUCCESS:
            found.append(i); print(f"  ID {i}: model {model}, position {r2(ph, pk, i, ADDR_POS)}")
    print(f"Found {len(found)} servo(s): {found}" if found else "No servos found. Check power (12 V), the cable, and the port.")
    return found


def setid(ph, pk, old, new):
    found = scan(ph, pk)
    if found != [old]:
        sys.exit("Plug in exactly ONE servo (the one with ID %d) and try again." % old)
    w1(ph, pk, old, ADDR_LOCK, 0, "unlock EEPROM")
    w1(ph, pk, old, ADDR_ID, new, "write ID")
    time.sleep(0.05)
    w1(ph, pk, new, ADDR_LOCK, 1, "lock EEPROM")
    model, res, err = pk.ping(ph, new)
    print(f"ID {old} -> {new}: " + ("done. Write the ID on the case." if res == scs.COMM_SUCCESS else "FAILED, run scan."))


def move(ph, pk, i, pos):
    pos = clamp(i, pos)
    w1(ph, pk, i, ADDR_TORQUE, 1, f"torque on {i}")
    w1(ph, pk, i, ADDR_ACC, SLOW_ACC, f"acceleration {i}")
    w2(ph, pk, i, ADDR_SPEED, SLOW_SPEED, f"speed {i}")
    w2(ph, pk, i, ADDR_GOAL, pos, f"goal {i}")


def wait_until(ph, pk, targets, tol=15, timeout=8):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if all((p := r2(ph, pk, i, ADDR_POS)) is not None and abs(p - g) <= tol for i, g in targets.items()):
            return True
        time.sleep(0.05)
    print("  (timed out waiting: something may be blocked or the torque limit is too low)")
    return False


def read_loop(ph, pk):
    print("Ctrl-C to stop")
    try:
        while True:
            parts = []
            for i in JOINTS:
                p, v, t, l = r2(ph, pk, i, ADDR_POS), r1(ph, pk, i, ADDR_VOLT), r1(ph, pk, i, ADDR_TEMP), r2(ph, pk, i, ADDR_LOAD)
                parts.append(f"J{i} {p if p is not None else '----':>4} {v/10 if v else 0:4.1f}V {t or 0:2d}C load {l or 0:4d}")
            print(" | ".join(parts), end="\r", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        print()


def status(ph, pk):
    for i in JOINTS:
        p, v, t, l = r2(ph, pk, i, ADDR_POS), r1(ph, pk, i, ADDR_VOLT), r1(ph, pk, i, ADDR_TEMP), r2(ph, pk, i, ADDR_LOAD)
        if p is None: print(f"  J{i}: no answer"); continue
        print(f"  J{i}: position {p:4d}  {v/10 if v else 0:4.1f} V  {t or 0:2d} C  load {l or 0}")


def sweep(ph, pk, seconds, margin=50):
    for i in JOINTS: w1(ph, pk, i, ADDR_TORQUE, 0, f"torque off {i}")
    print(f"Torque OFF. For the next {seconds:.0f} s move each joint slowly by hand to BOTH ends of its safe travel.")
    lo = {i: 4095 for i in JOINTS}; hi = {i: 0 for i in JOINTS}; t0 = time.time()
    while time.time() - t0 < seconds:
        for i in JOINTS:
            p = r2(ph, pk, i, ADDR_POS)
            if p is not None: lo[i] = min(lo[i], p); hi[i] = max(hi[i], p)
        time.sleep(0.05)
    cal = {"joints": {}}
    for i in JOINTS:
        if hi[i] - lo[i] < 2 * margin + 20: print(f"  J{i}: only {hi[i]-lo[i]} steps seen, not saved: run sweep again and move it further"); continue
        cal["joints"][str(i)] = {"min": lo[i] + margin, "max": hi[i] - margin}
        print(f"  J{i}: {lo[i]}..{hi[i]}  -> safe {lo[i]+margin}..{hi[i]-margin}")
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "desk_arm_calibration.json")
    old = {}
    try:
        with open(path) as f: old = json.load(f)
    except Exception: pass
    old.setdefault("joints", {}).update(cal["joints"])
    with open(path, "w") as f: json.dump(old, f, indent=2)
    print(f"Saved {path}. move and play now stay inside these limits.")


def record(ph, pk, path, seconds=None):
    for i in JOINTS: w1(ph, pk, i, ADDR_TORQUE, 0, f"torque off {i}")
    print("Torque OFF: pose the arm by hand. Recording at 20 Hz, " + (f"for {seconds:.0f} s." if seconds else "Ctrl-C to stop."))
    rows, t0 = [], time.time()
    try:
        while seconds is None or time.time() - t0 < seconds:
            pos = [r2(ph, pk, i, ADDR_POS) for i in JOINTS]
            if None not in pos:
                rows.append([round(time.time() - t0, 3)] + pos)
                print(f"  {rows[-1]}", end="\r", flush=True)
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    with open(path, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["t"] + [f"J{i}" for i in JOINTS]); w.writerows(rows)
    print(f"\nSaved {len(rows)} samples to {path}")


def play(ph, pk, path):
    with open(path) as f:
        rows = [[float(r[0])] + [int(x) for x in r[1:]] for r in list(csv.reader(f))[1:]]
    if not rows: sys.exit("Empty recording.")
    print("Moving slowly to the first pose ...")
    for i, p in zip(JOINTS, rows[0][1:]): move(ph, pk, i, p)
    wait_until(ph, pk, dict(zip(JOINTS, rows[0][1:])))
    for i in JOINTS:
        w1(ph, pk, i, ADDR_ACC, 0, f"acc {i}"); w2(ph, pk, i, ADDR_SPEED, 0, f"speed {i}")   # 0 = max: follow the samples
    print("Playing ...")
    t0 = time.time()
    for r in rows:
        while time.time() - t0 < r[0]: time.sleep(0.002)
        for i, p in zip(JOINTS, r[1:]): pk.write2ByteTxOnly(ph, i, ADDR_GOAL, clamp(i, p))
    print("Done (torque stays on; run 'torque off' to relax).")


def main():
    if len(sys.argv) < 3: sys.exit(__doc__)
    port, cmd, args = sys.argv[1], sys.argv[2], sys.argv[3:]
    ph, pk = open_bus(port)
    try:
        if cmd == "scan": scan(ph, pk)
        elif cmd == "setid": setid(ph, pk, int(args[0]), int(args[1]))
        elif cmd == "center":
            i = int(args[0]); move(ph, pk, i, 2048); wait_until(ph, pk, {i: 2048}); print(f"ID {i} at {r2(ph, pk, i, ADDR_POS)}")
        elif cmd == "limit":
            pct = max(5, min(100, int(args[0]))); ids = [int(a) for a in args[1:]] or JOINTS
            for i in ids: w2(ph, pk, i, ADDR_TORQUE_LIMIT, pct * 10, f"torque limit {i}")
            print(f"Torque limit {pct}% on {ids} (resets at power-off)")
        elif cmd == "read": read_loop(ph, pk)
        elif cmd == "move": move(ph, pk, int(args[0]), int(args[1]))
        elif cmd == "torque":
            on = 1 if args and args[0] == "on" else 0
            for i in JOINTS: w1(ph, pk, i, ADDR_TORQUE, on, f"torque {i}")
            print("Torque " + ("ON" if on else "OFF"))
        elif cmd == "record": record(ph, pk, args[0], float(args[1]) if len(args) > 1 else None)
        elif cmd == "status": status(ph, pk)
        elif cmd == "sweep": sweep(ph, pk, float(args[0]) if args else 60)
        elif cmd == "play": play(ph, pk, args[0])
        else: sys.exit(__doc__)
    finally:
        ph.closePort()


if __name__ == "__main__":
    main()
