# Software

Everything runs on a Windows laptop with Python 3. It talks to the four STS3215 servos through the Waveshare adapter over USB.

## Setup

```bat
cd software
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`ARM_DOCTOR.bat` does exactly this the first time you double-click it, then starts Arm Doctor.

- Libraries: `feetech-servo-sdk` (imported as `scservo_sdk`, the same package LeRobot uses) and `pyserial`. LeRobot itself is not used.
- Only one program can hold the COM port at a time. Close Arduino IDE, the Feetech tool and any other script first.

## Arm Doctor (web app)

```bat
software\ARM_DOCTOR.bat            :: real arm
python software\arm_doctor.py --demo  :: fake servos, to try the app without the arm
```

Opens http://127.0.0.1:8765 with three tabs:

- **Build:** every assembly step with the laptop buttons for it (scan, set ID, centre, status). The Print step lists every file in `hardware/stl/` for download.
- **Check:** servo health check (bus scan, readings, hand check, move check, report).
- **Move:** measure the safe range, record and play back moves.

The 3D model button opens `hardware/viewer/vb11.html`. The app finds `hardware/` through the relative path `../hardware`, so keep the repo layout.

## desk_arm_bus.py (command line)

Run from `software/`, e.g. `.venv\Scripts\python.exe desk_arm_bus.py COM3 status`.

| Command | What it does |
|---|---|
| `scan` | Lists every servo that answers (IDs 1–20) |
| `setid OLD NEW` | Changes one servo's ID. **Only one servo plugged in.** |
| `status` | One reading of position, voltage, temperature, load for J1–J4 |
| `limit PCT [IDS…]` | Torque limit in %. Resets at power-off: run `limit 40` every session. |
| `center ID` | Slowly moves to 2048 and holds |
| `move ID POS` | Slowly moves to POS (0–4095), clamped to the safe range |
| `torque on` / `torque off` | All four joints. Off = move the arm by hand. |
| `sweep SECONDS` | Torque off; move each joint by hand to both ends; saves the safe range to `desk_arm_calibration.json` (50 steps inside each end) |
| `record FILE.csv [SECONDS]` | Torque off, records at 20 Hz. Without SECONDS it runs until Ctrl-C. |
| `play FILE.csv` | Moves slowly to the first pose, then plays the recording |
| `read` | Live readings until Ctrl-C |

`desk_arm_setup.py` is the older interactive setup script. Arm Doctor and `desk_arm_bus.py` replace it.

## Control interface (for new code, e.g. person following)

| Item | Value |
|---|---|
| Port | `COM3` on the build laptop |
| Baud | 1,000,000 |
| Protocol | `PacketHandler(0)` (STS byte order) |
| Registers | goal position 42, acceleration 41, speed 46, torque enable 40, torque limit 48, lock 55, present position 56, load 60, voltage 62, temperature 63 |
| Scale | 4096 steps per turn, about 11.38 steps per degree. **2048 = 0°** on every joint. Positions wrap at 0/4095. |
| Safe moves | speed 400, acceleration 20 |

### Joints and safe ranges

From `desk_arm_calibration.json`:

| Joint | ID | Safe min | Safe max | Note |
|---|---|---:|---:|---|
| J1 base yaw | 1 | 69 | 4036 | **Not valid.** J1 wrapped past 0/4095 during the sweep. Re-run the safe range. Until then keep J1 within 1024–3072 (±90°). |
| J2 shoulder | 2 | 758 | 3291 | |
| J3 elbow | 3 | 220 | 3717 | |
| J4 wrist pitch | 4 | 617 | 3641 | |

**Zero pose (2048 everywhere):** J1 facing forward, J2 upper arm straight up, J3 forearm in line with the upper arm, J4 wrist in line with the forearm.

**Positive direction: not measured yet.** Don't assume it. To find it: power on, `limit 40`, `move N 2148` (about +9°) for each joint, note which way it turns, `center N`. Then fill in the table above.

### Poses

Named poses from the 3D model, in degrees from the zero pose (q1–q4 = J1–J4, q5 = roll, qg = gripper). They assume the model's sign convention, which still has to be matched to the real servo directions.

| Pose | q1 | q2 | q3 | q4 | q5 | qg |
|---|---:|---:|---:|---:|---:|---:|
| Bunny | 0 | −80 | 105 | −26 | 90 | 10 |
| Fold | 0 | −45 | 140 | 60 | 90 | 0 |
| Rest | 0 | −15 | 105 | 60 | 0 | 0 |
| Ready | 0 | 10 | 75 | 15 | 0 | 10 |
| Reach | 0 | 55 | 30 | 0 | 0 | 18 |
| Pick | 35 | 22.6 | 87.7 | 69.7 | 0 | 22 |
| Look | −30 | 5 | 60 | −20 | 0 | 4 |

Conversion once directions are known: `steps = 2048 + sign × degrees × 4096 / 360`.

### Recordings

`recordings/test.csv` is a clean 20 Hz recording (`t,J1,J2,J3,J4` in steps). It's the only one known safe to play.

### Safety checks to keep in any new code

- Start every session with `limit 40`.
- Clamp every goal to the safe range.
- Refuse jumps of more than 1500 steps between samples (Arm Doctor does this on playback).
- Keep the shoulder out of the arm-straight-out pose for long (see [design-notes.md](design-notes.md)).

## Head firmware

Not written yet. See [head.md](head.md) for what's decided and what's open.

## Agent prompts

[`software/agent_prompts/`](../software/agent_prompts) holds step-by-step prompts for running bench sessions with a coding agent (Codex or Claude Code) on the laptop: ID setup, assembly, servo health check, and "no servos found" diagnosis. The agent runs the commands, you do the hands-on part.
