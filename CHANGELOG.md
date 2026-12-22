# Changelog

Only Vb11 is kept in this repo. Older versions (Vb8–Vb10) are not included.

## One link to the head (branch `experiments`, December 2026)

- Smooth motion again: live moves and recordings set each servo's speed per frame (it arrives as the next frame comes, so no stop-and-go), capped by a **Speed** choice in the Poses tab (Safe, Normal, Fast). The safe ranges and jump check are unchanged.
- Head link: the head drops a link that's been quiet for 9 s and advertises again (Arm Doctor gives up on it at 10 s), and restarts itself if a dead link won't close in 30 s. Arm Doctor waits for Windows to let go of the old link before the next try, and Connections shows what happened (drops, failed tries, with times).
- Arm Doctor starts even when it wrongly thought an old copy was running (a Windows system proxy or a timeout made it refuse with nothing open). A copy that really is left running is closed, and ended if it won't close, only when its command line is `arm_doctor.py`. Closing Arm Doctor can't hang in the background any more.
- **Connections** menu: version, what holds the servo adapter, other copies still running (**End it**), **Check for update** / **Update and restart** (needs git, or GitHub Desktop's own copy, which it finds), and **Restart**. `ARM_DOCTOR.bat` and `.command` start Arm Doctor again after a restart.
- Arm Doctor now holds the head's Bluetooth link itself (`software/head_link.py`, Python `bleak`). It finds BunnyHead when it starts, pings it every 2 s, and connects again by itself when the link drops or the head goes quiet for 7 s (for example after a brownout restart).
- The Follow page and the Move tab no longer connect the head. They send their lines to Arm Doctor (`/api/head_status`, `/api/head_send`, `/api/head_reconnect`), so both can be open at once and a page reload changes nothing. The head's button only asks Arm Doctor to connect again.
- Arm Doctor's top bar shows the head's link next to the arm's. The Move tab's head line shows the head's last start reason (`brownout` = the servos pulled its power down) and how often the link dropped.
- A step in Head safe range holds the Follow page's camera lines for 8 s, so the two pages don't fight over the ears.
- The Follow page opened on its own (without Arm Doctor) still connects the head with Web Bluetooth, as before.
- `ARM_DOCTOR.bat` / `.command` install `bleak` once if the `.venv` doesn't have it. No change to the head firmware.
- Arm Doctor opens in its own window (pywebview) instead of a Chrome tab. It's the only program holding the servo port and the head's link: closing the window, Ctrl+C or closing the console lets go of both, and starting Arm Doctor again closes an older copy that's still running first.
- **Connections** menu at the right end of the top bar: scan for heads, pick one, connect, disconnect, clear reasons when it can't connect (not found, held by something else, Bluetooth off), Release everything and Quit. The picked head is remembered in `head_settings.json`. The Move and Follow tabs show the head's status only.
- `BunnyHead.ino`: one Bluetooth link at a time (stops advertising once connected, advertises again on disconnect, or after 15 s of silence on a dead link). Servos start one at a time at the end of setup instead of both at once while Bluetooth and the screen start, and `SERVO` jogs glide at 60°/s instead of jumping, so the 5 V doesn't dip and brown out the head. Arm Doctor backs off between failed connect tries (2 s up to 10 s).
- **Poses** tab: Go to any pose, Teach (torque off, pose by hand, save over or as new, Undo), poses outside the safe range refused; `poses.json` is shared with the Follow tab. Animations list (with the Blender exports `Demo_hello` and `Test_J1_plus10`), **Dance** to the microphone's beat or a set tempo, and the Blender live link status.
- One safety layer for live moves: the follow loop clamps to the safe ranges and reports it, one source drives at a time (Follow, Poses, Dance, Blender).
- **Blender bridge** (`hardware/blender/bunny_arm_rig.blend`, `software/blender/`): the arm in Blender from its real parts (all 110 from the 3D model, head on J5 and both jaws), one bone per joint with its rotation limit set to the arm's safe range, and the bridge inside the file: live link (head roll and ears too), Check action (too fast or too sharp for the servos, as timeline markers), Send to Arm Doctor (becomes a recording, head included), the arm's poses both ways, and Update limits. How-to: `docs/blender.md`.
- **One file for every limit** (`software/safety_limits.py`): Arm Doctor's follow loop, recording playback, pose saving and the Blender rig all read their safe ranges and speeds from it. Each joint's safe range is now the tighter of its calibrated steps and the model's range (J1 ±90, J2 −90…80, J3 0…155, J4 ±80; the cable loops were checked over these). Before, J2–J4 were held only by the calibration file, which allows almost the servos' whole turn. `follow_settings.json` → `envelope` can widen or tighten a joint.
- Recordings now play at the same safe speed and acceleration as live moves (speed 400, acceleration 20) instead of the servos' full speed, inside the same safe ranges, and play the head's roll and ears if a `.head.csv` sits next to them. `/api/limits` and `/api/recording_save` are new (the Blender bridge uses them).
- **Head code** tab: uploads `BunnyHead.ino` to the head over its USB-C cable with the Arduino IDE 2 tools (`arduino-cli`), with the log on the page. The Arm port menu marks which port is the servo adapter and which is the head's USB.
- The Follow page is now Arm Doctor's **Follow** tab (next to Build, Check and Move), so everything is on one page. It loads the first time you open the tab and keeps running when you switch tabs; ■ Torque OFF in the top bar stops it, and space does too while the tab shows. `/follow/` still opens on its own.

## Head safe range (December 2026)

- Arm Doctor → Move → **Head safe range**: J5 (head roll) and the ears over Bluetooth. Step each servo to its ends and straight / closed, Save; the head keeps the range in flash.
- Bluetooth steadier: the head keeps advertising while connected (Windows can hold its own link after pairing, Chrome still gets in), short pauses between notifications and in the main loop (the C5 has one core). Arm Doctor retries the first connect and reconnects by itself if the link drops. `STATUS` and the boot line say why the head last started (`brownout` = power dip from the servos).
- `BunnyHead.ino`: `SERVO ROLL|EARS <deg>` (raw step for finding the ends), `RANGE` (read / save / reset). `ROLL_LIMIT`, `EAR_ZERO`, `EAR_DIR`, `EAR_MAX` are now the saved range; the old values are the defaults.

## Camera control (branch `cameracontrol`, December 2026)

- Follow page in Arm Doctor (`software/follow/`, http://127.0.0.1:8765/follow/): the laptop webcam finds your face and hands (p5.js + ml5.js), and the base turns to follow you.
- Hand signs: a thumbs-up plays a happy move, a middle finger an angry one.
- Moods from the camera (awake, happy, surprised, sleepy, asleep, angry), and optional eyes on a LilyGO T-Display-S3 (`software/follow/TrackEyes/`).
- `arm_doctor.py`: new Follow section (`follow_start`, `follow_frame`, `follow_stop`, `follow_settings`). Same safety rules as playback, plus a watchdog and a temperature stop. Goals go out as one SYNC WRITE broadcast.
- J1: safe travel 1707–4038 and front 3091 (facing the laptop), measured by hand.
- Joint directions: `software/follow_settings.json`.
- Mac launcher: `software/ARM_DOCTOR.command`.
- Happy move twice as fast (about 1.2 s); the angry move is bigger and easier to see. While a move plays, J1 and J4 run at speed 800 / acceleration 50, then go back to 400 / 20.
- Mode 4, follow my hand: inverse kinematics moves the head with your hand (left/right, up/down, closer/farther) inside a small safe box, head level. Hand follow × (1–3) scales the box and the base turn.
- Two hands in view: mode 4 locks onto one (the closest when it first appears) and keeps it until it's gone for 0.5 s.
- Mode 5, drag the arm: side and top views with the real arm drawn live (green), blue handles to drag it, and a button to keep the pose as mode 4's starting pose. Default is more upright: forearm 65° from vertical.
- J4 direction flipped to −1 after checking on the real arm.
- The head joins in over Bluetooth: Connect head on the Follow page links Chrome to the head (BunnyHead, Nordic UART service). The eyes look at what the arm follows (your face, or your hand in mode 4), relative to where the head points; the face and ears follow the mood; J5 never moves for the camera. Head test buttons and an ear check in Setup and testing.
- `BunnyHead.ino`: Bluetooth LE alongside USB (and Noam's optional Wi-Fi), answers sent back to the sender, `PING`, mood-driven ears, a 2 s watchdog when the camera goes quiet. The head on the build is a XIAO ESP32-C5.
- Arm Doctor's Build tab parts list brought up to date on the build laptop's copy.
- Follow page controls tidied: Start / Stop / Torque OFF on their own row, the five modes as cards grouped by what moves the arm (face, hand, you), only the chosen mode's settings shown, and the Flip buttons, direction check and camera buttons folded into Setup and testing. "Moves" is now "mode" on screen.
- Pose reactions on the Follow page (modes 1–3, "React to poses"): hold one hand up, hands over your face, arms crossed, or both hands up for 0.4 s and the arm goes all the way into its own pose (reach toward the hand, hide in Fold with a peekaboo, angry mantis, stretch up), coming back about 1 s after you drop it. ml5 bodyPose (MoveNet Lightning), only while the switch is on; rules in shoulder-widths, tuned for sitting at the desk. Uses the demo's engine (into and out of Fold only through Bunny). Setup and testing → Poses: each reaction pose on its own; keys 6–9 pretend a pose. No change to Arm Doctor or the head firmware.
- Demo on the Follow page: ✦ Play demo plays Noam's 3D-model showcase on the real arm and head (asleep in Fold, wakes, hello, moods, looks around, a gentle mantis, buddy again, back to sleep), about 55 s at 1×, ½× by default. In Fold the wrist stays straight (0°), not the model's 60°, which pushed the real head into the arm. Into and out of Fold only through Bunny; Stop demo, Wake up, Pose check (Upright, Bunny, Fold, Mantis) in Setup and testing. The button shows the beat it's on ("■ Stop demo · 2/9 Asleep"), and `[demo]` lines in Chrome's console say why a demo ended. No change to Arm Doctor.
- `BunnyHead.ino`: `EMOTE <name> still` plays an emote's face and ears without moving J5.

## Vb11 (December 2026), current

### Head: 2.0in screen chosen (Dec 4)
- The head with the 2.0in IPS TFT (GMT020-02) is the one in use: 69 × 54 mm face, 44 × 34 window, screen held by 2 printed clamp bars.
- Same back layout as head A v3: XIAO pocket with USB-C flush in the right side, ear MG90S on pads with a strap, gripper idler post.
- Head files renumbered: `13_head_front_2in`, `14_head_back_2in`, `15_xiao_bar`, `16_ear_servo_strap`, `24_screen_clamp_L/R`. The 2.8in head A moved to `head_option_A_2.8in/`.
- Build steps 11–16 added (roll servo, screen, XIAO and ear servo, closing the head and jaws, head onto the arm, whole-arm check). 3D viewer updated.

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
