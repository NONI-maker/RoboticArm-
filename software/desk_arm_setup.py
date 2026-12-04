#!/usr/bin/env python3
"""Desk Arm setup wizard: gives the 4 STS3215 servos their IDs, centres them, and records each joint's safe range.

It asks you what to plug in or move, one step at a time. Keep desk_arm_bus.py in the same folder.

  pip install feetech-servo-sdk pyserial
  python desk_arm_setup.py ids      Phase 2 (bench, before assembly): IDs 1-4, chain test, centre at 2048
  python desk_arm_setup.py range    Phase 7 (arm assembled): move each joint by hand to both ends, save the limits
  python desk_arm_setup.py all      both, one after the other

Output: desk_arm_calibration.json next to this script. desk_arm_bus.py reads it and keeps every move inside the
limits. With your OK, the limits are also written into each servo, so the servo itself refuses to go past them.
Not yet tested on hardware.
"""
import json, os, sys, time
import desk_arm_bus as bus

HERE = os.path.dirname(os.path.abspath(__file__))
CAL_FILE = os.path.join(HERE, "desk_arm_calibration.json")
NAMES = {1: "J1 base yaw", 2: "J2 shoulder", 3: "J3 elbow", 4: "J4 wrist pitch"}
ADDR_MIN_LIMIT, ADDR_MAX_LIMIT = 9, 11          # STS3215 EEPROM angle limits (2 bytes each)
MARGIN = 50                                     # steps kept clear of each end you show it (~4.4 deg)


def ask(msg):
    try:
        return input(f"\n>> {msg} ")
    except EOFError:
        sys.exit("\nStopped.")


def pick_port():
    try:
        from serial.tools import list_ports
        ports = [p for p in list_ports.comports()]
    except Exception:
        ports = []
    if ports:
        print("Serial ports found:")
        for i, p in enumerate(ports, 1):
            print(f"  {i}. {p.device}  {p.description}")
        a = ask("Number of the Waveshare adapter's port (or type the name):").strip()
        if a.isdigit() and 1 <= int(a) <= len(ports):
            return ports[int(a) - 1].device
        return a
    return ask("Port name (e.g. COM5, /dev/tty.usbmodem..., /dev/ttyACM0):").strip()


def find_ids(ph, pk, hi=20):
    ids = []
    for i in range(1, hi + 1):
        _, res, _ = pk.ping(ph, i)
        if res == bus.scs.COMM_SUCCESS:
            ids.append(i)
    return ids


def load_cal():
    try:
        with open(CAL_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def save_cal(cal):
    with open(CAL_FILE, "w") as f:
        json.dump(cal, f, indent=2)
    print(f"Saved {CAL_FILE}")


def do_ids(ph, pk, cal):
    print("\n=== Step 1: give each servo its ID (one servo plugged in at a time) ===")
    print("Every new STS3215 is ID 1. Plug them in one at a time; this sets J1=1, J2=2, J3=3, J4=4.")
    for j in (1, 2, 3, 4):
        while True:
            ask(f"Unplug all servos, plug in ONLY the one for {NAMES[j]}, then press Enter.")
            ids = find_ids(ph, pk)
            if len(ids) == 1:
                break
            print(f"  Found {ids or 'nothing'}. Need exactly one servo. "
                  "Check the 12 V supply, the cable, and that only one servo is connected.")
        old = ids[0]
        if old != j:
            bus.w1(ph, pk, old, bus.ADDR_LOCK, 0, "unlock")
            bus.w1(ph, pk, old, bus.ADDR_ID, j, "write ID")
            time.sleep(0.05)
            bus.w1(ph, pk, j, bus.ADDR_LOCK, 1, "lock")
        _, res, _ = pk.ping(ph, j)
        print(f"  {NAMES[j]}: ID {j} " + ("OK. Write 'J%d' on the case." % j if res == bus.scs.COMM_SUCCESS else "FAILED, run again."))
        if res != bus.scs.COMM_SUCCESS:
            sys.exit(1)

    print("\n=== Step 2: chain all four ===")
    while True:
        ask("Daisy-chain adapter -> J1 -> J2 -> J3 -> J4, then press Enter.")
        ids = find_ids(ph, pk)
        if ids == [1, 2, 3, 4]:
            print("  Found 1, 2, 3, 4. The bus works.")
            break
        print(f"  Found {ids}. Expected [1, 2, 3, 4]: re-seat the cables (each servo's two ports are the same).")

    print("\n=== Step 3: centre every servo at 2048 ===")
    for j in (1, 2, 3, 4):
        bus.w2(ph, pk, j, bus.ADDR_TORQUE_LIMIT, 400, "limit 40%")
    ask("Make sure nothing is attached to the horns, then press Enter to centre all four (slowly).")
    for j in (1, 2, 3, 4):
        bus.move(ph, pk, j, 2048)
    bus.wait_until(ph, pk, {j: 2048 for j in (1, 2, 3, 4)})
    for j in (1, 2, 3, 4):
        print(f"  {NAMES[j]} at {bus.r2(ph, pk, j, bus.ADDR_POS)}")
    for j in (1, 2, 3, 4):
        bus.w1(ph, pk, j, bus.ADDR_TORQUE, 0, "relax")
    print("Done. Leave them centred: during assembly each horn goes on with its joint in the middle position.")
    cal["ids_done"] = time.strftime("%Y-%m-%d %H:%M")
    save_cal(cal)


def do_range(ph, pk, cal):
    print("\n=== Range: show each joint its safe ends ===")
    ids = find_ids(ph, pk)
    if ids != [1, 2, 3, 4]:
        sys.exit(f"Found {ids}, expected [1, 2, 3, 4]. Run 'ids' first or check the cables.")
    for j in (1, 2, 3, 4):
        bus.w1(ph, pk, j, bus.ADDR_TORQUE, 0, "torque off")
    print("Torque is OFF: the arm is loose. Support it with one hand.")
    joints = cal.get("joints", {})
    for j in (1, 2, 3, 4):
        print(f"\n{NAMES[j]}")
        a = b = None
        while a is None:
            ask(f"Move {NAMES[j]} slowly to ONE end: just before it touches the desk, its own body, or a cable pulls tight. Enter.")
            a = bus.r2(ph, pk, j, bus.ADDR_POS)
        while b is None:
            ask(f"Now the OTHER end of {NAMES[j]}. Enter.")
            b = bus.r2(ph, pk, j, bus.ADDR_POS)
        lo, hi = sorted((a, b))
        lo, hi = lo + MARGIN, hi - MARGIN
        if hi - lo < 200:
            print(f"  Range {lo}-{hi} is tiny ({hi - lo} steps). Something is off: redo this joint later.")
        joints[str(j)] = {"name": NAMES[j], "min": lo, "max": hi, "mid": (lo + hi) // 2}
        print(f"  Saved {NAMES[j]}: {lo} to {hi} ({(hi - lo) * 360 / 4096:.0f} deg of travel)")
    cal["joints"] = joints
    cal["range_done"] = time.strftime("%Y-%m-%d %H:%M")
    save_cal(cal)

    a = ask("Also write these limits INTO each servo (it will then refuse to go past them, even with other software)? [y/N]").strip().lower()
    if a == "y":
        for j in (1, 2, 3, 4):
            jj = joints[str(j)]
            bus.w1(ph, pk, j, bus.ADDR_LOCK, 0, "unlock")
            bus.w2(ph, pk, j, ADDR_MIN_LIMIT, jj["min"], "min limit")
            bus.w2(ph, pk, j, ADDR_MAX_LIMIT, jj["max"], "max limit")
            bus.w1(ph, pk, j, bus.ADDR_LOCK, 1, "lock")
            got = (bus.r2(ph, pk, j, ADDR_MIN_LIMIT), bus.r2(ph, pk, j, ADDR_MAX_LIMIT))
            print(f"  {NAMES[j]} limits in servo: {got}")
        print("To undo: run this again and widen them, or write 0 and 4095.")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("ids", "range", "all"):
        sys.exit(__doc__)
    port = pick_port()
    ph, pk = bus.open_bus(port)
    cal = load_cal(); cal["port"] = port
    try:
        if mode in ("ids", "all"):
            do_ids(ph, pk, cal)
        if mode in ("range", "all"):
            if mode == "all":
                ask("Assemble the arm (build guide Phase 6), power it, then press Enter for the range step.")
            do_range(ph, pk, cal)
        print("\nAll done. Next: python desk_arm_bus.py PORT read")
    finally:
        ph.closePort()


if __name__ == "__main__":
    main()
