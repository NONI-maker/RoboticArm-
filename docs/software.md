# Software

Everything runs on a laptop (Windows or Mac) with Python 3. It talks to the four STS3215 servos through the Waveshare adapter over USB.

## Setup

```bat
cd software
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`ARM_DOCTOR.bat` (Windows) and `ARM_DOCTOR.command` (Mac) do exactly this the first time you double-click them, then start Arm Doctor.

- Libraries: `feetech-servo-sdk` (imported as `scservo_sdk`, the same package LeRobot uses) and `pyserial`. LeRobot itself is not used.
- Only one program can hold the COM port at a time. Close Arduino IDE, the Feetech tool and any other script first.

## Arm Doctor (web app)

```bat
software\ARM_DOCTOR.bat            :: real arm
python software\arm_doctor.py --demo  :: fake servos, to try the app without the arm
```

Arm Doctor opens in **its own window** (pywebview; `ARM_DOCTOR.bat` installs it). It's the only program that holds the arm's servo port and the head's Bluetooth link, and closing the window lets go of both. Starting it again first closes an older copy that's still running, so nothing stays held and you never need to restart the laptop. Add `--browser` to use a Chrome tab at http://127.0.0.1:8765 instead.

Six tabs:

- **Build:** every assembly step with the laptop buttons for it (scan, set ID, centre, status). The Print step lists every file in `hardware/stl/` for download.
- **Check:** servo health check (bus scan, readings, hand check, move check, report).
- **Move:** measure the safe range, record and play back moves. **Head safe range**: J5 and the ears (step to each end, Save; the head stores it). See [head.md](head.md).
- **Follow:** the camera page (below), inside Arm Doctor.
- **Poses:** every pose (Upright, Bunny, Fold, Mantis, Nap, Reach, Stretch, plus yours) with **Go** (glides there, into and out of Fold through Bunny), **Teach** (torque off, set it by hand, save over the pose or as a new one; **Undo** puts back the previous values; a pose outside the safe range is refused) and Delete for your own. Taught poses are saved in `software/poses.json`, and the Follow tab's moods, pose check and demo use them too. Below: **Animations** (play any recording, including the Blender exports `Demo_hello` and `Test_J1_plus10`), **Dance** (beat from the microphone or a set tempo; hops, butt wiggle, base turns from Bunny, faces and the gripper on the head, at most one head command per beat) and the **Blender live link** status.
- **Head code:** uploads `firmware/head/BunnyHead/BunnyHead.ino` to the head over its own USB-C cable, with the Arduino tools that come with Arduino IDE 2 (`arduino-cli`). Pick the head's USB port (marked "looks like the head") and the board, press Upload, and the log shows the compile and upload. The arm's servo adapter can't be picked here.

**Connections** (right end of the top bar): the head's Bluetooth link and the arm's port in one menu. Scan for heads, pick one, Connect or Disconnect, and see why it isn't connected if it isn't. Arm Doctor remembers the head you picked (`head_settings.json`) and reconnects by itself when the link drops. **Release everything** stops follow, recording and playback (the servo port is free) and disconnects the head; **Quit** does the same and closes Arm Doctor. At the top of the menu: which version is running (branch and commit), whether the servo adapter is free, used by Arm Doctor or held by another program, and any other Arm Doctor (or `desk_arm_bus.py`) still running, with **End it**. **Check for update** looks on GitHub for newer changes on your branch, and **Update and restart** takes them (fast-forward only, so your own changes are never overwritten) and opens Arm Doctor again. **Restart** lets go of the arm and the head and opens it again. Starting Arm Doctor also clears a copy left running in the background: it asks it to close, and ends it if it doesn't, only if its command line is `arm_doctor.py`. The arm's port stays on the left as **Arm port**. Needs the `bleak` package, which `ARM_DOCTOR.bat` installs the first time.

The 3D model button opens `hardware/viewer/vb11.html`. The app finds `hardware/` through the relative path `../hardware`, so keep the repo layout.

**One safety layer.** Everything that moves the arm live (the Follow tab, Poses, Dance, the Blender live link) sends joint angles to Arm Doctor's follow loop, and only the follow loop talks to the servos. It holds every joint inside its saved safe range (anything past it is held at the edge and reported as "clamped"), refuses jumps over 1500 steps, keeps the servos' speed and acceleration limits (speed 400, or 800 for the base and wrist during a dance), parks the arm upright if frames stop for 10 s, and stops at 60 °C. One source drives at a time: frames from another source are ignored until the current one has been quiet for 1 s. Recordings play inside the same safe ranges and at the same speed (400, acceleration 20). Each frame sets the servo speed that gets it to its goal just as the next frame arrives, so moves are smooth instead of stop-and-go, capped by the **Speed** picked in the Poses tab: Safe (~35°/s), Normal (~70°/s, the default) or Fast (~130°/s). Every limit comes from one file, `software/safety_limits.py` (run it to print them); the Blender rig is built from it too. (The collision gate in the bunny-arm folder isn't in this repo yet.)

**Blender bridge**: `hardware/blender/bunny_arm_rig.blend` is the arm with its real parts and a rig held to the safe ranges, with the **Bunny Arm** panel inside (live link, check, send, poses, update limits). Steps in [blender.md](blender.md).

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

## Follow page (camera control)

The Follow page makes the arm follow you with the laptop's webcam. It's Arm Doctor's **Follow** tab, next to Build, Check and Move (it loads the first time you open the tab), and it still opens on its own at http://127.0.0.1:8765/follow/. Switching to another tab keeps it running: the arm and head carry on, the other tabs say "Busy with follow" while the arm follows, and ■ Torque OFF in the top bar always stops it. Use Chrome: the page needs the camera, and the optional T-Display link uses Web Serial.

**How it works**
- The page (`software/follow/`) runs in the browser. It loads p5.js and ml5.js from a CDN, so it needs internet.
- It finds your face (ml5 faceMesh) and your hands (ml5 handPose), runs the moods, and works out the joint angles. In mode 4 it works them out from your hand with inverse kinematics (IK).
- 20 times a second it sends the angles to Arm Doctor (`/api/follow_frame`). Arm Doctor's follow worker turns them into servo steps and drives J1–J4.

**On the page**

The controls under the video, top to bottom: Start following / Play demo / Stop / Torque OFF / the head's status; **Mode**, five cards grouped by what moves the arm (follows your face: 1–3, follows your hand: 4, you move it: 5) with the settings for the chosen mode under them; and **Setup and testing**, folded away, with the Flip buttons, the direction check and the camera and T-Display buttons.

| Control | What it does |
|---|---|
| Start following | Locks the arm where it is, glides to the start pose (base facing you, the rest upright), then follows. |
| Stop | Back to the start pose, holding. |
| ✦ Play demo (top row) | Plays the 3D model's showcase on the real arm and head (below). It starts following first if needed. While it plays the button reads ■ Stop demo with the beat it's on (e.g. ■ Stop demo · 2/9 Asleep: beat 2 is a short nap in the middle of the story, not the end); once it's asleep at the end, ☀ Wake up. |
| Torque OFF (or space) | The arm goes limp. |
| Flip base / Flip head (Setup and testing) | Reverses J1 or J4, live. Saved in `follow_settings.json`. |
| Where it faces ◀ ▶ (modes 1–4) | Fine-tunes where the base points at you. Saved in the browser. |
| Mode 1–5 | 1: base only. 2: + head tilt. 3: + mood poses (bunny, nap). 4: follow my hand (IK). 5: drag the arm. 3–5 need the direction check for J2–J4. You can switch while it follows. |
| Mode 4: follow my hand | The head follows your hand, the same way you move it: left/right turns the base, up/down raises and lowers the head, a bigger hand (closer to the camera) reaches toward you. It moves inside a small box around mode 4's starting pose (3 cm each way, 2 cm up, base ±20°), and the head stays level, facing you. With no hand for 1 s it goes back to the middle. |
| Two hands | Mode 4 follows one hand. It picks the biggest (closest) hand when one first appears, then keeps the hand nearest where that one just was, whatever order the tracker lists them in. It picks again only after the followed hand has been gone for 0.5 s. The followed hand is drawn green and labelled "following"; others are grey. |
| Hand follow × | Mode 4: 1, 1.5, 2, 2.5 or 3 times the box and the base turn (up to ±60°). The arm still stops at the edge of the safe area. Saved in the browser. |
| Mode 5: drag the arm | Drag the blue dots in the side view (reach and height) and the top view (base). Green shows where the arm really is, read from the servos. "Use this pose as the mode 4 starting pose" saves it (only if the whole box around it is safe); "Reset mode 4 starting pose" goes back to 109 mm out, 264 mm up (shoulder −3°, elbow 68°, forearm 65° from vertical). |
| Direction check (Setup and testing) | Per joint: moves to 2048, then 2200 (about 13°); you click which way it went. |
| Hand signs | Modes 1–4, any hand. Thumbs-up: happy move, about 1.2 s (base wiggles ±10° twice while the head nods). Middle finger: angry move (head back 20° and a short shake for 1.2 s, then turned 25° away, head down, while the mood lasts). |
| Keys | c calibrate the camera, m mirror, w pretend wave, 1 / 2 pretend thumbs-up / middle finger, h (mode 4) your hand's distance now is the middle. |
| Head (top row) | Arm Doctor holds the head's link, so this row only shows whether it's connected. Connect or disconnect it in **Connections** at the right end of Arm Doctor's top bar. About 15 times a second the page sends the mood and where the eyes should look (see [head.md](head.md)) to Arm Doctor, which passes them on, whether or not the arm is following. Opened without Arm Doctor, the page connects the head with Web Bluetooth instead (Chrome lists the heads it can see, pick BunnyHead). |
| Head (Setup and testing) | The head's status, Flip eyes left/right and up/down (saved in the browser), test buttons (Happy, Surprised, Sleepy, Centre) and an ear check (Ears 0 / 5 / 10 / 15). A test pauses the camera's lines for 6 s. |
| React to poses (options of modes 1–3) | Turns pose reactions on or off (off at first, saved in the browser). See **Pose reactions** below. |
| Poses (Setup and testing) | Arm pose: Reach (its right / its left), Hide, Mantis facing you, Stretch up. Each moves to one reaction pose and holds it, like Pose check. Also shows the numbers the recogniser sees, for tuning. |
| Demo (Setup and testing) | Speed ½× or 1× (saved in the browser, ½× at first) and Pose check: Upright, Bunny, Fold or Mantis. A pose check needs following on, moves to the pose and holds it; ■ End pose check (top row) goes back to following. |
| Connect T-Display (Setup and testing) | Optional eyes on a LilyGO T-Display-S3 running `follow/TrackEyes/` (Arduino, TFT_eSPI). |

**Demo**

The demo is Noam's showcase from the 3D model (`hardware/viewer/vb11.html`, Play showcase), played on the real arm, with the head's face and ears over Bluetooth. About 55 s at 1×, about 2 minutes at ½×.

| # | Beat | Arm | Face and ears |
|---|---|---|---|
| 1 | Settles to sleep | from upright, through Bunny, into Fold | sleepy, ears close slowly |
| 2 | Asleep | Fold, breathing (the head lifts 4° and back) | sleepy, ears 0 |
| 3 | Wakes up | Fold → Bunny | surprised (ears pop), eyes up, then idle |
| 4 | Hello | Bunny, a nod, then a small base wave (±8°) | hello |
| 5 | Expressive | Bunny, nods with each mood | happy, curious, love |
| 6 | Looks around | base −25°, +25°, back to 0; the eyes lead each turn | idle, eyes left / right / centre |
| 7 | Mantis (gentle) | rears up (head pitched forward), 5 small snaps (head ±5°, base ±5°) | angry, ears snap 4 ↔ 18 |
| 8 | Buddy again | back to Bunny; the head dips for sad | happy, wink, surprised, sad |
| 9 | Bedtime | Bunny → Fold, then stays asleep, breathing | sleepy, ears close slowly |

- Poses (degrees, page convention): Upright 0 / 0 / 0 / 0, Bunny 0 / −80 / 105 / −26, Fold 0 / −45 / 138 / 0 (the model's Fold with the elbow 2° more open, and the wrist straight instead of bent down 60°: at 60° the real head went into the arm. Breathing only lifts the head from there), Mantis −20 / −25 / 40 / 75. The base angles count from Where it faces. J5 never moves; the pen pick-up and the parts tour stay in the 3D model.
- Into and out of Fold always goes through Bunny, as in the model, whose fold route is collision-checked: in the beats, Pose check, Stop demo and Stop. Stop from Fold goes to Bunny first, then Arm Doctor glides the arm upright.
- Each move goes in a straight line between poses (all joints arrive together), at most 30°/s per joint at 1× (the servos do about 35°/s at speed 400). The hello wave and the mantis snaps use the happy move's allowance (base and wrist up to about 50°/s, Arm Doctor at speed 800).
- The demo starts once Arm Doctor has finished gliding the arm up (its status reads Following). It needs the direction check for J2–J4.
- While it plays, the page sends the head the demo's own lines (`FACE`, `EARS`, `LOOK`, `EMOTE <name> still`) instead of the camera's `E` lines; they come back when the demo ends or stops. Without the head, the arm plays alone.
- What the demo did and why it ended (a button, Torque OFF, or following stopping underneath it, e.g. the watchdog when the tab was hidden) shows as `[demo]` lines in Chrome's console (View → Developer → JavaScript Console), and in `DEMO.log`. If following stops, the status line says why.
- After Bedtime it stays folded, torque on, until Wake up (through Bunny, back to following), Stop or Torque OFF. Arm Doctor's safety rules don't change: if the page closes, the watchdog unfolds it to upright after 10 s.

**Pose reactions** (modes 1–3, "React to poses" on)

(Design and test notes: [pose-reactions.md](pose-reactions.md).) Like key poses in animation: hold one of these body poses for 0.4 s and the arm goes all the way into its own pose, holds it while you hold yours, and comes back about 1 s after you drop it. Made for sitting at the desk.

| Your pose | Recognised when | The arm | Face and ears |
|---|---|---|---|
| One hand up | one wrist above your nose (or, if the hand is above the picture, its elbow above your shoulder), the other hand low | turns toward the raised hand (at least 30°, following it), leans 10°, looks up 25° | curious, ears 18°, eyes up toward it |
| Hands over face | both wrists (or both hands, from the hand tracker) within about half a shoulder-width of your nose | through Bunny into Fold (wrist 0°), stays hidden | sleepy, ears close. When your hands drop: surprised (peekaboo), out through Bunny, back |
| Arms crossed (X) | both wrists below your shoulders and crossed past your middle, elbows wider than the wrists | mantis, facing you, with 5 small snaps every 4.5 s | angry, ears snap 18° ↔ 4° |
| Both hands up | both wrists above your nose (or both elbows above your shoulders) | straight up, looking up 25° | happy, ears 20° |

- **Seeing:** ml5 bodyPose (MoveNet Lightning) runs only while the switch is on in modes 1–3. Face and hand tracking keep running. If the page drops under 20 frames a second for 5 s, hand tracking pauses until the switch goes off.
- **Recognising:** simple rules in shoulder-widths from the middle of your shoulders, so they work closer or farther. A pose starts after 0.4 s, ends 1 s after it's gone (or you leave the picture), and is easier to stay in than to get into. After a reaction there's a 1 s pause before the next. All limits are under "body poses" in the "things to tweak" block at the top of `sketch.js`.
- **Moving:** the demo's engine at 1× (straight lines, at most 30°/s per joint; the mantis snaps use the fast allowance). Into and out of Fold only through Bunny. Back to the mode's own stance (upright in modes 1–2, Bunny in mode 3), then following takes over. From upright: reach about 2 s, mantis about 4 s, hide about 6 s; from Bunny (mode 3), hide about 2 s.
- **Head:** while reacting, the head gets the reaction's own lines (`FACE`, `EARS`, `LOOK`, `EMOTE <name> still`) instead of the camera's.
- **Watch only:** with following stopped, the switch still shows your skeleton and the pose it sees under the video, without moving the arm. Use it to check the limits on your camera.
- **Not** in modes 4–5, during the demo or a pose check, or before the direction check (J2–J4). Hand signs still change the mood, but don't move the arm while a reaction has it.
- **Pretend poses:** keys 6–9 (6 one hand up, 7 hands over face, 8 arms crossed, 9 both hands up) pretend you hold that pose for 8 s; the same key again ends it.
- Each reaction (and why it ended) shows as `[demo]` lines in Chrome's console.

**Safety in the follow worker** (`_follow` in `arm_doctor.py`)
- 40% torque limit, speed 400, acceleration 20. Exception: while a happy or angry move plays, the base and wrist (J1, J4) run at speed 800, acceleration 50, and go back to 400 / 20 when it ends.
- Every goal is clamped to the safe ranges from `safety_limits.py`: the calibrated steps, J1 also within `J1_SAFE` = 1707–4038 (measured by hand), and each joint within its envelope (J1 ±90°, J2 −90…80°, J3 0…155°, J4 ±80°).
- Jumps of more than 1500 steps are refused.
- Goals go out as one SYNC WRITE broadcast. Servos don't reply to a broadcast; unread replies to single writes used to corrupt the next position reading.
- Watchdog: no frame for 1 s, it holds still; for 10 s, it goes back to the start pose and stops, torque on. Chrome pauses background tabs, so keep the Follow tab in front.
- At 60 °C it goes back to the start pose and stops.
- A joint whose direction isn't set: J2 and J3 stay at 2048, and J4 moves at most ±15°.
- Modes 4 and 5 (on the page): every IK target keeps the elbow at least 17 cm and the wrist at least 19 cm above the desk, the elbow folded at most 125°, the arm not fully stretched, and every joint 80 steps (7°) inside its safe range. A target outside that stops at the last safe point on the way.

**Settings**
- `J1_FRONT` = 3091 in `arm_doctor.py`: the base position that faces the person at the laptop on the build desk. `follow_settings.json` can override it (`j1_front`) and the J1 range (`j1_range`).
- `follow_settings.json` → `sign`: which way each joint turns, set with the direction check and the Flip buttons. On the build arm: J1 −1, J2 −1, J3 +1, J4 −1.
- Saved in the browser (localStorage): Where it faces, the mode, Hand follow ×, mode 4's starting pose, mirror, the camera calibration, the head's eye flips, the demo speed and React to poses.

## Control interface (for new code)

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
| J1 base yaw | 1 | 69 | 4036 | **Not valid.** J1 wrapped past 0/4095 during the sweep. Measured by hand since: 1707–4038, with 3091 facing the laptop (the Follow page uses these). Re-run the safe range so this file matches. |
| J2 shoulder | 2 | 758 | 3291 | |
| J3 elbow | 3 | 220 | 3717 | |
| J4 wrist pitch | 4 | 617 | 3641 | |

**Zero pose (2048 everywhere):** J1 facing forward, J2 upper arm straight up, J3 forearm in line with the upper arm, J4 wrist in line with the forearm.

**Positive direction:** set for the Follow page with its direction check and Flip buttons, and saved in `follow_settings.json` → `sign`. For other code, check it the same way: power on, `limit 40`, `move N 2148` (about +9°) for each joint, note which way it turns, `center N`.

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

`recordings/j1rangeandmiddie.csv` is the hand-recorded J1 measurement behind `J1_SAFE` and `J1_FRONT`: it starts facing the laptop (3091) and turns the base to both ends (1708–4036), with J2–J4 upright. It's a record of the measurement, not for playback.

### Safety checks to keep in any new code

- Start every session with `limit 40`.
- Clamp every goal to the safe range.
- Refuse jumps of more than 1500 steps between samples (Arm Doctor does this on playback).
- Keep the shoulder out of the arm-straight-out pose for long (see [design-notes.md](design-notes.md)).

## Head firmware

`firmware/head/BunnyHead/BunnyHead.ino`: the face, the ears and J5, and the Bluetooth link to the Follow page. See [head.md](head.md).

## Agent prompts

[`software/agent_prompts/`](../software/agent_prompts) holds step-by-step prompts for running bench sessions with a coding agent (Codex or Claude Code) on the laptop: ID setup, assembly, servo health check, and "no servos found" diagnosis. The agent runs the commands, you do the hands-on part.
