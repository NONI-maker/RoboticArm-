# Changelog

Only Vb11 is kept in this repo. Older versions (Vb8–Vb10) are not included.

## Camera control (branch `cameracontrol`, December 2026)

- Follow page in Arm Doctor (`software/follow/`, http://127.0.0.1:8765/follow/): the laptop webcam finds your face and hands (p5.js + ml5.js), and the base turns to follow you.
- Hand signs: a thumbs-up plays a happy move, a middle finger an angry one.
- Moods from the camera (awake, happy, surprised, sleepy, asleep, angry), and optional eyes on a LilyGO T-Display-S3 (`software/follow/TrackEyes/`).
- `arm_doctor.py`: new Follow section (`follow_start`, `follow_frame`, `follow_stop`, `follow_settings`). Same safety rules as playback, plus a watchdog and a temperature stop. Goals go out as one SYNC WRITE broadcast.
- J1: safe travel 1707–4038 and front 3091 (facing the laptop), measured by hand.
- Joint directions: `software/follow_settings.json`.
- Mac launcher: `software/ARM_DOCTOR.command`.

## Vb11 (December 2026), current

### Base v10, lid v11, platter + yoke v4, hub v3, J1 cover v2
- Fixes from the first base print: cracks, loose joins, soft clamp corners, broken J1 pocket wall.
- Every part one solid body, walls at least 0.44 mm, hairline gaps closed.
- Clamp corners rebuilt as a rib grid.
- J1 pocket unchanged except the end wall, now welded in and braced.
- USB-C opening raised to the adapter port. Insert holes Ø4.0 mm with a 0.4 mm lead-in.
- No outer dimension, screw or fit changed.

### Head A v3, wrist bracket v2
- Head checked against real MG90S and XIAO ESP32S3 CAD.
- Screen centred on the head face.
- XIAO USB-C flush with the right side wall, reachable with the head closed.
- Printed hold-downs: XIAO bar, ear servo strap, roll servo strap.
- Wrist bracket prints on its side (U edge down) for layer strength; roll servo on 1.05 mm seat pads.
- Head B added as an alternative (Plate G prints both).

### Arm (from the start of Vb11)
- Four STS3215 C018 (12 V, 30 kg·cm) on one bus, refitted to Feetech's official CAD.
- Shoulder, elbow and wrist pitch held on both sides through the servos' passive horns.
- Real flat-cable routing with channels behind every servo.
