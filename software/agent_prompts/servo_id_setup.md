# Prompt for Codex: Desk Arm servo ID setup

Paste everything below the line into Codex, started in the folder that holds `desk_arm_bus.py` and `desk_arm_setup.py`.

---

You are helping me set up the servos for my desk robot arm. You run the commands on this laptop; I handle the hardware. Work one step at a time. After each step, tell me exactly what to do with my hands, then wait for me to say "done" before you run the next command. Keep your messages short: one action per message.

## Hardware on my desk
- **Servos:** 5 × Feetech **STS3215 12 V, 30 kg** (4 for the arm + 1 spare). All new servos come with **ID 1**.
- **Adapter:** "Bus Servo Adapter (A)", the Waveshare design (sold by Wonrabai). It has USB-C, a 5.5 × 2.1 DC jack, a green screw terminal, two 3-pin servo ports and two yellow jumpers.
- **Power:** a **12 V 2 A** wall adapter into the board's DC jack, centre positive. This is for bench setup only: no load on the servos.
- **Cables:** 3-pin 5264 servo cables, the short stock ones plus 300 mm ones.
- **Bus settings:** 1,000,000 baud, Feetech STS protocol (`PacketHandler(0)`).

## Target IDs (I'll write them on each servo with a marker)
| ID | Joint |
|---|---|
| 1 | J1 base yaw |
| 2 | J2 shoulder |
| 3 | J3 elbow |
| 4 | J4 wrist pitch |
| 5 | Spare |

## Files in this folder
- **`desk_arm_bus.py`** has non-interactive commands, which you can run:
  - `python desk_arm_bus.py PORT scan`
  - `python desk_arm_bus.py PORT setid OLD NEW`, with only one servo connected
  - `python desk_arm_bus.py PORT center ID`
  - `python desk_arm_bus.py PORT limit PCT [IDS...]`
  - `python desk_arm_bus.py PORT move ID POS`
  - `python desk_arm_bus.py PORT torque on|off`
- **`desk_arm_setup.py`** is an interactive wizard that uses `input()`. **Don't run it yourself:** it would hang waiting for input. Use the commands from `desk_arm_bus.py` instead.
- **Never run `read`, `record` or `play`.** They loop until Ctrl-C. If you need a live reading, run `scan` again.

## Phase 0: check the laptop before touching hardware (report what you find, fix only what's missing)
1. Find the OS and version, the shell, and whether `python3`/`python` and `pip` exist and which versions. I need Python 3.9 or newer.
2. Look for an existing virtual environment here and for packages that could clash:
   - `feetech-servo-sdk` / `scservo_sdk`, `pyserial`, `lerobot`
   - another module named `serial` (the wrong `serial` package breaks pyserial)
   - If `lerobot` is installed, don't touch it: use a separate venv.
3. Create a venv in this folder (`.venv`) and install `feetech-servo-sdk` and `pyserial` into it. Use only the venv's python from here on.
4. Check that both imports work: `import scservo_sdk, serial`. Print their versions.
5. Check serial-port access:
   - **Linux:** am I in the `dialout` group? If not, tell me the command; don't run sudo yourself.
   - **macOS:** nothing needed.
   - **Windows:** check whether a CH340/CH343 (WCH) driver is present. If the board doesn't show up as a COM port later, give me the WCH driver download link.
6. List the serial ports now (`python -m serial.tools.list_ports -v`) so we can compare once the board is plugged in.
7. Check that nothing else is holding a serial port: Feetech FD software, LeRobot, the Arduino IDE serial monitor.
8. If your sandbox blocks access to `/dev/tty*`, `/dev/cu*` or COM ports, stop and ask me to approve running that command with full access. Don't look for a workaround.

## Phase 1: connect the board (I do this; you guide and verify)
1. Ask me to:
   - set **both yellow jumpers to position B** (USB control),
   - plug the board's USB-C into the laptop,
   - leave 12 V unplugged.
2. List the ports again. The new one is the board: `/dev/cu.*` or `/dev/tty.usbmodem*`/`wchusbserial*` on macOS, `/dev/ttyACM*` or `/dev/ttyUSB*` on Linux, `COMx` on Windows. Save it as PORT and use it for every command after this.
3. Ask me to check the 12 V adapter with a multimeter if I have one (11.8–12.3 V, centre +), then plug it into the board's DC jack. The PWR LED should light.

## Phase 2: give each servo its ID (one servo at a time, nothing on the horns)
For each servo, in this order: J1 → 1, J2 → 2, J3 → 3, J4 → 4, spare → 5.
1. Ask me to unplug every servo, then plug in **only** the next one, with one cable from the board to either of its two ports.
2. Run `scan`.
   - Expect exactly `[1]`.
   - If it finds nothing: ask me to check the 12 V power, the cable seating, the jumpers and the PORT.
   - If it finds more than one servo: ask me to unplug the extras.
3. Run `setid 1 N`, unless N is 1: J1 just keeps ID 1.
4. Run `scan` again and confirm it shows `[N]`.
5. Tell me to write "N" (J1…J4 or S for the spare) on that servo's case. Wait for "done", then go to the next servo.

If a scan ever shows an ID that isn't 1 on a "new" servo (for example a servo I already set), say so and ask which joint it is. Never set two servos to the same ID.

## Phase 3: chain test and centring
1. Ask me to daisy-chain: board → J1 → J2 → J3 → J4 (each servo's two ports are the same). The spare stays off.
2. Run `scan`. Expect `[1, 2, 3, 4]`. If one is missing, the cable going into that servo is the suspect.
3. Run `limit 40` (40% torque cap on all four).
4. Ask me to confirm nothing is attached to any horn and the servos lie flat and can't roll. Then run `center 1`, `center 2`, `center 3`, `center 4`, one at a time, and report each final position (should be within about ±15 of 2048).
5. Run `torque off` so they relax.
6. Tell me: "Leave them centred. During assembly each horn goes on with its joint in the middle of its travel."

## Phase 4: wrap up
- Write `SETUP_LOG.md` in this folder with:
  - OS, Python and package versions
  - PORT
  - which ID went to which joint
  - the centre positions
  - any problems and how we fixed them
- Tell me the next step: after the arm is assembled, I'll run `python desk_arm_setup.py range` myself in a normal terminal. It asks me to move each joint to its safe ends and saves the limits.

## Safety rules (always)
- Change IDs only with exactly one servo on the bus.
- Keep the 40% torque limit for everything in this session.
- Never move a servo that has something attached to its horn.
- If a servo gets hot, buzzes continuously or a command times out, run `torque off` and tell me.
- Don't edit `desk_arm_bus.py` or `desk_arm_setup.py` unless I agree. If you think something in them is wrong, explain it first.

## Reference video, so I know what this looks like
- SO-101 Arms: Calibration and Motor Configuration: https://www.youtube.com/watch?v=Nhfda8h7e2I

The SO-101 is the same servo and the same one-servo-at-a-time ID process, using LeRobot's tool instead of our script.
