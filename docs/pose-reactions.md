# Plan: the arm reacts to your poses

> The approved plan (Dec 8, 2026) for the Follow page's pose reactions. It is built: [software.md](software.md), **Pose reactions**, describes how it works now, and [As built](#as-built) at the end lists where the build differs from this plan.

## Context

Today the arm follows you smoothly: the base turns to your face, the head tilts, and two hand signs (thumbs up, middle finger) change its mood. You want it to work more like key poses in animation: when you strike one of a few clear body poses, the arm goes **all the way** into a matching pose of its own, holds it while you hold yours, and goes back to following about 1 s after you drop it.

Your choices: these poses first (one hand up, hands over face, arms crossed), you'll be **sitting at the desk**, reactions work **on top of modes 1–3**, and the arm **goes back after about 1 s**.

## The poses

| Your pose | How the page recognises it (sitting at the desk) | The arm | Face and ears |
| --- | --- | --- | --- |
| **One hand up** | one wrist above your nose (or, if it's above the top of the picture, that elbow above your shoulder); the other hand low | turns toward the hand you raised (at least 30°, following where your hand is), leans 10° toward it, head looks up 25° | curious, ears up 18°, eyes look up toward it |
| **Hands over face** | both hands at your face (wrists within about half a shoulder-width of your nose), usually with the face tracker losing your face | folds down **through Bunny into Fold** (wrist 0°) and stays hidden | sleepy, ears close to 0. **When your hands drop:** surprised emote (ears pop), unfolds through Bunny, back to following: peekaboo |
| **Arms crossed (X)** | both wrists below your shoulders and crossed past your middle, elbows wider than wrists | rears into the **mantis** pose, facing you, with small snaps while you hold it | angry, ears snap 18° ↔ 4° |
| **Both hands up** (the example in the original request) | both wrists above your nose, or both elbows above your shoulders | stretches all the way up: upright, head looking up 25° | happy, ears up 20° |

How long the arm takes to get there (it moves at most 30°/s per joint, the same as the demo):

- **From upright (modes 1–2):** reach about 2 s, mantis about 3 s, hide about 6 s (upright → Bunny → Fold).
- **From Bunny (mode 3):** hide about 1.5 s.
- "One hand up" turns toward wherever your raised hand is, using the same camera-to-angle maths as face following, and the existing **m** left/right flip.

## How it works

### 1. Seeing your body

- Add ml5's **bodyPose** (MoveNet Lightning, the small fast model) to the Follow page. It is part of ml5 1.2.1, which the page already loads, and gives 17 points with a confidence each: nose, eyes, ears, shoulders, elbows, wrists, hips.
- It loads and runs **only while pose reactions are on**, so the page is as light as today when they're off. Face and hand tracking keep running: the eyes and the thumbs-up mood still work.
- The page shows its frame rate. If three trackers together get too slow on your Mac (under about 20 frames a second), hand tracking pauses while pose reactions are on.
- When reactions are on, the video shows your skeleton (shoulders, elbows, wrists, nose) and which pose it thinks you're in.

### 2. Recognising a pose

- Simple measurements, no training: everything is measured in shoulder-widths from the middle of your shoulders, so it works whether you sit closer or farther.
- Built for sitting framing: when a raised hand leaves the top of the picture, its elbow counts instead.
- A pose counts after you hold it **0.4 s** (hand signs use 0.3 s). It ends when it's gone for **1 s**, or when you leave the picture for 1 s.
- Looser limits to stay in a pose than to enter it, so it doesn't flicker at the edge.
- Every limit sits in one table at the top of the file ("things to tweak"), with notes, for tuning on your camera.

### 3. Moving the arm

- Reuses the demo's engine (`demoRun`, `demoBuild`, `demoRoute`, `moveTime` in `software/follow/sketch.js`): a new **react** phase moves to the pose, holds it (with small moves on top: mantis snaps, a little bob for the reach), then leaves.
- The reaction's base angle counts from where the arm was facing you when the pose started.
- **Leaving:** out of Fold through Bunny when needed (the demo's exit), then back to following in your mode: upright for modes 1–2, Bunny for mode 3. Going straight from one pose to another also routes through Bunny when Fold is involved.
- **Head:** while reacting, the head gets the reaction's own lines (`FACE`, `EARS`, `LOOK`, `EMOTE <name> still`), like the demo; the camera's lines come back when it ends. This needs the firmware with `EMOTE … still` uploaded. Without the head, the arm reacts alone.
- The hand signs still change the mood, but they don't move the arm while a reaction has it.

### 4. Where it lives

- A **"React to poses"** switch in the options of modes 1, 2 and 3. It's off at first and the page remembers it. With it on, mode 1 and 2 also move the shoulder and elbow during a reaction, so the switch says so.
- Off in modes 4 (follow my hand) and 5 (drag), where your hands already do something else.
- Needs the direction check for J2–J4, like the demo. It doesn't react while the demo or a pose check is running.
- The status line says what's happening, e.g. "pose: hands over face → hiding" or "pose: one hand up (0.2 s more)".

## Safety

- Arm Doctor doesn't change: 40% torque, safe ranges, jumps over 1,500 steps refused, the watchdog and the 60 °C stop.
- Every move goes through the demo's engine: straight lines at most 30°/s per joint, into and out of Fold only through Bunny, wrist 0° in Fold. The new reach and stretch poses stay well inside the safe ranges (J2 about 1934, J4 about 2332).
- A pose has to be held 0.4 s, so passing through one by accident (scratching your face) doesn't trigger it. After a reaction ends there's a 1 s pause before a new one can start, so it can't flip back and forth.
- Space / Torque OFF works at any moment, as always.

## Changes

- `software/follow/sketch.js`:
  - bodyPose loading and the skeleton drawing
  - the recogniser (`readPose`), next to `readSign`
  - the pose table (your pose → arm pose → head lines)
  - the **react** phase in the demo engine
  - the "React to poses" switch
  - Setup and testing → **Poses** row: buttons to send the arm into each reaction pose (like Pose check), and **pretend** keys to fake each pose for testing without standing up
  - the status lines
- `software/follow/index.html`: small styles for the switch.
- Docs: `docs/software.md` (the poses, the switch, tuning), `CHANGELOG.md`, `docs/known-issues.md`.
- No change to Arm Doctor or the head firmware.

## Verification (before the real arm)

- **The recogniser on its own:** made-up skeletons for each pose, for close sitting framing (hands leaving the top of the picture), for near misses (a hand at your chin, one arm across your chest), and for sitting still. Each must give the right answer.
- **The page in headless Chrome** with demo Arm Doctor, a fake camera and a fake head, playing a pose sequence over time. Check:
  - the 0.4 s hold and the 1 s let-go
  - the right arm pose each time
  - Fold only through Bunny, and the peekaboo pop-up
  - no camera lines to the head during a reaction
  - every value inside the safe ranges, with no refused jumps
  - the switch off in modes 4–5 and during the demo
- **Side-view pictures** of each reaction pose.

## Rollout on your arm

1. **Watch only:** turn on React to poses with following stopped. The skeleton and the recognised pose show on screen without the arm moving, so we can tune the limits to your camera and chair.
2. **Each arm pose on its own,** from the Poses row, hand near the space bar.
3. **Live, in mode 2,** one pose at a time; then mode 3.

## Later (not in this step)

- **Teach your own poses:** record a few seconds of any pose and pick what the arm does; the page then recognises it by comparing against what you recorded. Good for poses that are hard to describe with rules.

## As built

Where the Follow page differs from the plan above (Dec 9, 2026):

- **Timings measured** with Arm Doctor's demo mode: from upright, reach 1.7 s, mantis 3.7 s, hide 6.3 s, stretch 1.4 s; from Bunny (mode 3), hide 1.9 s. Each reaction starts about 0.45 s after the pose and lets go about 1 s after you drop it.
- **The recogniser** is `poseRead` (not `readPose`), next to `readSign`. Hands over face also counts when the hand tracker sees two hands at your face, as a second opinion.
- **Mantis snaps** come in bursts: 5 snaps, then a 1.5 s rest, again while you keep your arms crossed.
- **Dropping "hands over face" early:** if the arm hadn't reached Fold yet, it comes straight back up (still with the peekaboo face) instead of first going down to Bunny.
- **Pretend keys** 6–9 (one hand up, hands over face, arms crossed, both hands up) hold a pose for 8 s; the same key again ends it.
- **Setup and testing → Poses** also shows the numbers the recogniser sees (shoulder width, how far each wrist is above your nose, whether your face is seen, frames a second), for tuning.
- **Tested:** 16 made-up skeletons (each pose, hands above the picture, sitting closer, near misses) all read correctly; in headless Chrome with fake servos, a fake body tracker and a fake head, every value stayed inside the safe ranges with no refused jumps, every move into or out of Fold passed Bunny, and the head got no camera lines during a reaction. Not yet tried on the real arm and camera: see [known-issues.md](known-issues.md).
