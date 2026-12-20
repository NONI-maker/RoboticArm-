# Blender bridge

The arm in Blender, built from its real parts, with every joint held to the same safe range Arm Doctor uses. Animate it, check it, and play it on the real arm.

## What's in it

- `hardware/blender/bunny_arm_rig.blend`: all 110 parts from the 3D model (printed parts, servos, horns, screws), the head on J5 and both jaws on the ears. One bone per joint (`J1_Base_yaw` … `J6_Ears`); each turns about its own axis only, and its rotation limit is the joint's safe range. The idler jaw follows the driven one. Poses (the arm's own from Arm Doctor, plus the model's Rest, Ready, Pick, Look) are on the `Poses` action with timeline markers; `Demo_hello` and `Test_J1_plus10` are ready-made actions.
- The **Bunny Arm** panel, inside the .blend (`software/blender/bunny_bridge.py`).
- `software/safety_limits.py`: the one file every limit comes from. Arm Doctor's follow loop, recording playback and pose saving read it, and the rig is built from it. Run `python software/safety_limits.py` to print them.

Current limits (degrees, 0 = upright / facing you): J1 −83…90, J2 −90…80, J3 0…147, J4 −80…80, J5 roll −60…60 and ears 0…25 (the head's default range until you save yours on the head). Every bus joint: about 35°/s and 176°/s², the speed and acceleration Arm Doctor sets.

## Open it

1. Blender 4.2 or newer. Open `hardware/blender/bunny_arm_rig.blend` from the repo.
2. Blender shows a bar about running scripts: press **Allow Execution**. (Or install the panel for every file: Edit → Preferences → Add-ons → ⌄ → Install from Disk → `software/blender/bunny_bridge.py`.)
3. In the 3D view press **N** and pick the **Bunny Arm** tab.

## Animate

Select the rig, go to Pose Mode and rotate bones; each one stops at its safe range. One action per motion. Ease keys in and out: the servos can't turn around instantly.

## Panel

- **Safe limits**: each joint's range and speed. **Update limits** reads them from Arm Doctor (the same file, plus the head's saved range) and puts them on the bones. Press it after you redo Calibrate / Safe range in Arm Doctor or save the head's range. If Arm Doctor isn't running it reads the repo folder (Repo field; the default is the repo the .blend sits in).
- **Poses**: **Get poses from Arm Doctor** lists the arm's poses (yours included). **Pose the rig** puts the rig in one (keys it if Auto Keying is on). Type a name and **Save** to store the rig's J1–J4 as a pose in Arm Doctor (refused if it's outside the safe range; Undo in the Poses tab puts the old one back).
- **Live link**: Start ARM_DOCTOR.bat first, arm plugged in and 12 V on. **Start live link** (the arm glides upright first), then pose the rig or **Play on the arm**. **Head too** also sends J5 roll and the ears (at most 5 lines a second). **Stop**: the arm glides upright and holds.
- **Action**: **Check action** marks every stretch the servos can't follow: `! J2 fast` (faster than ~35°/s: the arm lags) and `! J2 sharp` (turns around faster than it can: the arm rounds it off) as timeline markers, with details in the Text editor under **Bunny check**. **Send to Arm Doctor** saves the action as a recording named after it (J1–J4 plus the head's roll and ears); play it in Arm Doctor → Poses → Animations. With **Slow to what the servos can do** on (the default), the recording holds what the arm will really do, including the time it needs to catch up after the last key.

## Safety

Blender never talks to the servos. Arm Doctor checks everything again: each joint inside its safe range (held at the edge and counted), no jump over 1500 steps, the safe speed and acceleration, one driver at a time, the watchdog and the temperature stop. The head clamps roll and ears to the range saved on it. Recordings play at the same safe speed.

First play of anything new: 40% torque, arm clear, a hand near the power.

## Rebuild the file

After a change to the 3D model (`hardware/viewer/vb11.html`), the poses or `rig_base.json`:

```
blender -b -P software/blender/build_all.py
```

(or `python software/blender/build_all.py` with `pip install bpy`). It asks a running Arm Doctor for the head's saved range. A limit change alone doesn't need a rebuild: press Update limits.

Export without Arm Doctor running:

```
blender -b hardware/blender/bunny_arm_rig.blend -P software/blender/export_anim.py -- --action Demo_hello --out software/recordings/Demo_hello
```

## Files

| File | What it does |
|---|---|
| `software/safety_limits.py` | every safe range, direction and speed (Arm Doctor and Blender) |
| `software/blender/bunny_bridge.py` | the panel; its check and export functions also work outside Blender |
| `software/blender/build_all.py` | builds `bunny_arm_rig.blend` from the repo |
| `software/blender/rig_base.json` | joint positions and axes, poses, actions, where the parts come from (no limits) |
| `software/blender/viewer_to_parts.py`, `build_rig.py`, `meshio_mm.py` | parts out of `vb11.html`, the armature, STL reading |
| `software/blender/export_anim.py` | one action to a recording from the command line |
