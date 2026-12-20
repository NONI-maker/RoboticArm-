# Known issues and to-do

Pick something, open an issue for it (or comment on the existing one), and say you're on it.

## Calibration and control

- [ ] **J1 safe range in `desk_arm_calibration.json` is invalid.** J1 wrapped past 0/4095 during the sweep. Measured by hand since: 1707–4038 (the Follow page uses this as `J1_SAFE`). Re-run the safe range so the file matches.
- [x] **Joint directions.** Set with the Follow page's direction check and Flip buttons, saved in `software/follow_settings.json`.
- [ ] Record a Rest / Fold pose on the real arm and add it to `software/`. (The Follow page's Pose check can now move to Fold.)
- [ ] Map the model poses (Bunny, Ready, Look…) to servo steps once directions are known.

## Head

- [x] Head chosen: the 2.0in screen head.
- [x] Head firmware (`firmware/head/BunnyHead/`): screen, ear servo, roll servo; the camera drives it over Bluetooth from the Follow page. See [head.md](head.md).
- [ ] Head safe range on the real head (Arm Doctor → Move → Head safe range): J5 ends and straight, ears closed and widest. Then the mood-driven ears on the arm.
- [ ] Head restarts (`started by: power-on`) when a servo moves fast with only USB powering the head: test with the arm's 12 V on; consider slower step moves in Head safe range.
- [x] ~~After a page reload, Chrome needs a click on Connect head again.~~ Arm Doctor now holds the head's link (`head_link.py`); pages don't connect it. Test on the real head: pull from `experiments`.
- [ ] Head on the servo bus (no radio): the head ESP32 listens on the bus data line. Only `head_link.py` would change.
- [ ] Decide the XIAO pin map and add it to [wiring.md](wiring.md).

## Person following

- [x] Where the laptop sits: the base faces the person at the laptop at J1 = 3091 (`J1_FRONT` in `arm_doctor.py`) on the build desk.
- [x] Follow loop: the Follow page (`software/follow/`) finds your face with the webcam, and Arm Doctor drives J1 with the safety checks in [software.md](software.md).
- [ ] Try mode 2 (head tilt) and mode 3 (bunny / nap poses on J2–J3) on the real arm.
- [x] Mode 4 (follow my hand, IK) and mode 5 (drag the arm) run on the real arm; J4 direction fixed to −1.
- [ ] On the real arm: the faster happy move, the angry move, Hand follow × above 1, and two hands in view.
- [x] Head eyes and ears from the camera, over Bluetooth from the Follow page.
- [ ] Pose reactions on the real arm and camera: first watch only (switch on, following stopped) to check each pose is recognised from your chair, then each reaction pose from Setup and testing → Poses, then live in mode 2, then mode 3. Tested so far with made-up skeletons and in headless Chrome with fake servos, a fake body tracker and a fake head.
- [ ] Arms crossed sitting close: crossed wrists can fall below the bottom of the laptop camera's picture. Cross them high on your chest, or sit a little back.
- [ ] The demo on the real arm: Pose check first (Bunny, Fold, Bunny, Mantis, Upright, one at a time), then the demo at ½×, then 1×. The full run is tested with Arm Doctor's fake servos and a fake head; on the real arm, beats 1–3 have run so far (Dec 7).
- [ ] The 3D model's Fold (head bent down 60°) pushes the real head into the arm. The Follow page's Fold keeps the wrist at 0°; the model's Fold and its collision check should be updated to match.
- [ ] Upload the head firmware with `EMOTE … still` before playing the demo with the head (older firmware answers "err unknown emote" and the emotes' faces don't play; the `FACE` lines still do).

## Simulation (idea)

- [ ] URDF of Vb11 from the 3D model (joint axes and link lengths are in [design-notes.md](design-notes.md)), then Isaac Sim or another simulator.

## Docs

- [ ] Some agent prompts in `software/agent_prompts/` were written for base v9 / lid v10. The steps still apply to base v10 (same screws and posts).
- [ ] The STL files are in their print-plate positions, not centred. Slicers re-centre them on import.
