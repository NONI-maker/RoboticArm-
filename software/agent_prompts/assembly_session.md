# Prompt for Codex / Claude Code: Bunny Arm assembly (Vb11, base v9, lid v10)

Open the agent in the same folder as `desk_arm_bus.py` (the one with the `.venv`). Paste everything below the line.

---

You are helping me assemble my desk robot arm. You run commands on this laptop; I do the hardware. Work one step at a time. After each command, tell me in one or two short lines what to do with my hands, then wait for me to say "done". Never run two hardware steps without my "done" in between.

## Setup
- **Servos:** 4 × Feetech STS3215 12 V, IDs 1–4 (J1 base yaw, J2 shoulder, J3 elbow, J4 wrist pitch), labelled. The spare (ID 5) and the head stay off.
- **Adapter:** Waveshare Bus Servo Adapter (A). Jumpers on **B**. USB-C to this laptop. 12 V into its DC jack.
- **Python:** `.\.venv\Scripts\python.exe` (Windows). If the venv is missing, recreate it and `pip install feetech-servo-sdk pyserial`.
- **Port:** COM3 last time. If it fails: `.\.venv\Scripts\python.exe -m serial.tools.list_ports -v`. Call it PORT.
- **No camera on the arm.** Person tracking will use the laptop webcam later; nothing to wire for it now.

## Commands you may run (all finish on their own)
- `python desk_arm_bus.py PORT scan`
- `python desk_arm_bus.py PORT status`: one reading per joint
- `python desk_arm_bus.py PORT limit 40`: 40% torque cap (resets at power-off: run it again after every power cycle)
- `python desk_arm_bus.py PORT center N`: servo N goes to 2048 and **holds** there
- `python desk_arm_bus.py PORT move N POS`: small moves only, ±250 from where it is
- `python desk_arm_bus.py PORT torque on|off`: all 4 joints
- `python desk_arm_bus.py PORT sweep 60`: torque off, I move every joint to both ends, it saves safe limits
- `python desk_arm_bus.py PORT record FILE.csv SECONDS`
- `python desk_arm_bus.py PORT play FILE.csv`

**Never run** `read`, `record` without SECONDS, `setid`, or `desk_arm_setup.py`: they wait for keyboard input and will hang.

Before any command that moves a servo, say which joint will move and tell me to keep my hands clear. If a servo doesn't answer, or reads under 11 V, or over 50 °C, stop and tell me.

Only the servos connected so far answer: don't treat missing ones as errors.

## Pictures
The folder `guide` has `index.html` (all steps) and `step1.jpg` … `step9.jpg`.
- At the start: `Start-Process .\guide\index.html`
- Before each hardware instruction: `Start-Process .\guide\stepN.jpg` and say "Picture N".

## Hardware used
- 8 × heat-set insert M3×5×4 (5 base posts, 3 under the platter). Soldering iron about 220 °C.
- 16 × M3×12: J1 cover 4, hub 3, lid 5, J2 cover 4. Plus 7 for the forearm halves.
- M3×6 from the servo bags for every horn-to-plastic joint. No M2.5 anywhere.

## Step 0: where are we?
Ask me which steps are already done (the forearm, elbow and wrist may already be assembled from the bench session). Skip those; never re-centre a joint whose horn is already screwed on unless I ask.

## Step 1 (picture 1): J1, adapter, J1 cover
I press 5 inserts into the base posts, screw the adapter onto its 4 posts in the back pod (4 × M2×6 self-tappers), plug both cables into J1, lay them in the floor channels, push J1 into its pocket shaft up, and screw the J1 cover on (4 × M3×12). No command.

## Step 2 (picture 2): J1 horn, BEFORE the lid
1. Run `scan` (expect `[1]` or more), `limit 40`, then `center 1`. J1 holds at 2048.
2. I press the toothed horn on through the hole in the cover and tighten its centre screw while holding the horn.
3. Run `status`: J1 must read 2048 ± 15. If not, I pull the horn and we repeat.
4. Run `torque off`.

The horn cannot go on once the lid is fitted. Do not let me skip ahead.

## Step 3 (picture 3): turntable on the bench
No command. I press 3 inserts into the underside of the platter, press the 6808 bearing into the lid, lay the 0.6 mm shim on the bearing's inner ring, set the platter (with its yoke) on top, push the hub up from below and fit 3 × M3×12 from below. I spin the platter by hand: if it drags on the lid use the 0.8 or 1.0 mm shim; if it's free try 0.4 mm.

## Step 4 (picture 4): lid onto the base
No command, J1 torque must be **off**. I feed the J1 → J2 cable up through the opening in the hub and platter, lower the lid (one way only), fit 5 × M3×12 from the top, turn the platter until its 4 wells line up with the horn, and fit 4 × M3×6 down the wells.

## Step 5 (picture 5): J2 into the yoke
I plug both cables into J2, slide it into the yoke (snug), close the cover (4 × M3×12). Then run `scan`: expect `[1, 2]` plus any others connected.

## Step 6 (picture 6): upper arm
1. Run `center 2`. I hold plate A **straight up**, press the J2 horn on so the 4 holes line up, screw plate A on (4 × M3×6).
2. Run `status`: J2 2048 ± 15. Then `torque off`.
3. I fit the plain horn on J2's back shaft and screw plate B to it (4 × M3×6).

## Step 7 (picture 7): forearm on the bench
No command. Cables: J2 → J3 438 mm, J3 → J4 75 mm, 12 V tap 49 mm into J4's spare port. Both servos into the front half, plain horns on the back shafts, close the rear half (7 × M3×12), LM2596 on, tap soldered to IN, cover on (2 × M3×6).

## Step 8 (picture 8): elbow
1. Run `center 3`. I hold the forearm **straight in line with the upper arm**, fit the J3 horn, screw plate A on and plate B to the plain horn (8 × M3×6).
2. `status` (J3 2048 ± 15), then `torque off`.

## Step 9 (picture 9): wrist
1. Run `center 4`. I hold the wrist bracket **straight in line with the forearm**, fit the J4 horn, screw the bracket to both horns (8 × M3×6).
2. `status`, `torque off`, then `scan`: must list `[1, 2, 3, 4]`.

## Step 10: first moves and the demo
1. I clamp or bolt the base to the table. With torque off I move every joint end to end; nothing catches, no cable pulls tight. Wait for "done".
2. Run `limit 40`. One joint at a time: `move N 1800`, `move N 2300`, `move N 2048`, waiting for my "ok" after each.
3. Run `sweep 60` while I move each joint to both safe ends. Report the saved limits.
4. Run `record wave.csv 15`, then `play wave.csv`. Record two more the same way. End with `torque off`.

If a joint is too weak to follow, try `limit 60` for that run only. Don't leave the shoulder parked straight out and level.
