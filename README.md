# Bunny Arm (RoboticArm)

A 3D-printed desk robot arm with a screen face. Four Feetech STS3215 bus servos drive the arm, two MG90S micro servos drive the wrist roll and the head, and a XIAO ESP32S3 runs the screen in the head. A laptop (Windows or Mac) controls the arm over USB and follows a person with its webcam.

**Current version: Vb11** (base v10, lid v11, 2.0in head, wrist bracket v2). Only Vb11 is kept in this repo.

<p align="center">
  <img src="docs/images/hero_bunny.png" height="420" alt="Bunny Arm Vb11 in the Bunny pose">
  <img src="docs/images/hero_ready.png" height="420" alt="Bunny Arm Vb11 in the Ready pose">
</p>

## Status

| Area | State |
|---|---|
| Mechanical design (Vb11) | Done. All parts printable on a Bambu P2S. |
| Arm (J1–J4) | Built and moving on the first base print (safe ranges recorded). Base v10 / lid v11 is the reprint that fixes the cracks and loose corners of that print. |
| Calibration | J2–J4 safe ranges measured. J1 measured by hand (1707–4038); `desk_arm_calibration.json` still needs a J1 re-sweep. Joint directions set with the Follow page (`software/follow_settings.json`). |
| Head | 2.0in screen head chosen (the 2.8in head A is kept for reference only). Build steps written. Firmware `firmware/head/BunnyHead/`: the face, ears and J5; the camera drives the eyes and ears over Bluetooth from the Follow page. |
| Person following | Working (branch `cameracontrol`): the Follow page in Arm Doctor uses the laptop webcam. The base follows your face; a thumbs-up and a middle finger play moves. Mode 4 follows your hand with IK (one hand, even when two are in view), and mode 5 lets you drag the arm on screen. The head's eyes look at what the arm follows. Head tilt and the mood poses aren't tried on the real arm yet. |

Full list: [docs/known-issues.md](docs/known-issues.md).

## Specs

| | |
|---|---|
| Joints | J1 base yaw, J2 shoulder, J3 elbow, J4 wrist pitch (STS3215 12 V, 30 kg·cm), J5 wrist roll (MG90S), head ear/gripper servo (MG90S) |
| Links | Shoulder to elbow 110 mm, elbow to wrist 100 mm, shoulder axis about 112 mm above the desk |
| Bus | Waveshare Bus Servo Adapter (A), USB-C to the laptop, 1 Mbaud, IDs 1–4 |
| Power | 12 V 5 A brick into the adapter. A 2-wire tap from J4 feeds an LM2596 set to 5.0 V on the forearm for the roll servo and the head. |
| Head | 2.0" IPS TFT 240 × 320, SPI (GMT020-02), XIAO ESP32-C5 on the build (S3 also works), MG90S ear/gripper servo |
| Mass | Printed parts about 317 g, hardware about 427 g |
| Worst shoulder load | 6.85 kg·cm with the arm straight out (23% of stall): pass through it, don't park there |

## Quick start

**Hardware**
1. Buy the parts in [docs/bom.md](docs/bom.md).
2. Print the files in [`hardware/stl/`](hardware/stl) or the ready plates in [`hardware/plates/`](hardware/plates). Settings and orientation: [docs/printing.md](docs/printing.md).
3. Set the servo IDs, then assemble base to wrist: [docs/assembly.md](docs/assembly.md).
4. Wiring and cable lengths: [docs/wiring.md](docs/wiring.md).

**Software** (Windows, Python 3)
1. Plug in 12 V and USB-C.
2. Double-click [`software/ARM_DOCTOR.bat`](software/ARM_DOCTOR.bat). The first run installs `feetech-servo-sdk` and `pyserial` into a local `.venv`.
3. The browser opens Arm Doctor at http://127.0.0.1:8765 with Build, Check and Move tabs.
4. No arm on hand? `python software/arm_doctor.py --demo` runs it with fake servos.

Details: [docs/software.md](docs/software.md).

**3D model:** open [`hardware/viewer/vb11.html`](hardware/viewer/vb11.html) in a browser (download it first; it needs internet for the 3D library). It shows every part, the poses, the cable routes and the BOM.

**Blender:** [`hardware/blender/bunny_arm_rig.blend`](hardware/blender) is the arm rigged with its real parts, every joint held to the safe range; animate it and play it on the arm. Steps: [docs/blender.md](docs/blender.md).

## Repo map

```
README.md               this page
CONTRIBUTING.md         how we work together on this repo
CHANGELOG.md            what changed in each version
docs/
  bom.md                parts to buy
  printing.md           print settings, orientation, plates
  assembly.md           build steps, base to head
  wiring.md             bus, power, head lead, cable lengths
  software.md           Arm Doctor, desk_arm_bus.py, servo IDs, calibration, the control interface
  head.md               the 2.0in head, screen, XIAO, firmware plan
  blender.md            the Blender rig and bridge: animate, check, play on the arm
  pose-reactions.md     the Follow page's pose reactions: the plan, and how it was built and tested
  design-notes.md       how the design works and why (joints, torque, fits, poses)
  known-issues.md       open problems and the to-do list
  images/               renders and build-step pictures
hardware/
  stl/                  every printed part of Vb11, already turned for the bed
    head_option_A_2.8in/ the unused 2.8in head, for reference
    extras/             adapter clamp kit (only for a base without screw posts)
  plates/               ready Bambu P2S plates (.3mf)
  parts.csv             one line per STL: part, colour, size, mass, how it sits
  viewer/vb11.html      interactive 3D model of the whole arm
  blender/              the arm rigged in Blender (real parts, safe-range bone limits, the bridge panel inside)
software/
  arm_doctor.py         local web app: build guide, servo health check, safe range, record and play
  safety_limits.py      every safe range and speed, in one place (Arm Doctor and Blender read it)
  blender/              Blender bridge: panel, rig builder, export
  desk_arm_bus.py       command-line tool (scan, status, move, center, limit, record, play)
  desk_arm_setup.py     interactive ID setup (older tool)
  ARM_DOCTOR.bat        Windows launcher
  ARM_DOCTOR.command    Mac launcher
  follow/               Follow page (camera control): laptop webcam, face and hand tracking, moods
    TrackEyes/          optional eyes on a LilyGO T-Display-S3 (Arduino)
  follow_settings.json  joint directions for the Follow page
  desk_arm_calibration.json   measured safe ranges
  recordings/           recorded moves (CSV, 20 Hz)
  agent_prompts/        step-by-step prompts for running bench sessions with a coding agent
```

## Safety

- Clamp or bolt the base to the table before the arm moves.
- Run `limit 40` (40% torque) at the start of every session. The limit resets at power-off.
- Keep moves slow (speed 400, acceleration 20) and inside the safe range in `desk_arm_calibration.json`.
- Four servos can pull well over 5 A if several stall together. Don't hold the arm straight out for long.
- Set the LM2596 to 5.0 V with a multimeter before anything is connected to its output.

## Credits

STS3215 geometry is from Feetech's official CAD. MG90S and XIAO ESP32S3 geometry from their published CAD. No third-party meshes are included in this repo.
