# Known issues and to-do

Pick something, open an issue for it (or comment on the existing one), and say you're on it.

## Calibration and control

- [ ] **J1 safe range in `desk_arm_calibration.json` is invalid.** J1 wrapped past 0/4095 during the sweep. Measured by hand since: 1707–4038 (the Follow page uses this as `J1_SAFE`). Re-run the safe range so the file matches.
- [x] **Joint directions.** Set with the Follow page's direction check and Flip buttons, saved in `software/follow_settings.json`.
- [ ] Record a Rest / Fold pose on the real arm and add it to `software/`.
- [ ] Map the model poses (Bunny, Ready, Look…) to servo steps once directions are known.

## Head

- [x] Head chosen: the 2.0in screen head.
- [x] Head firmware (`firmware/head/BunnyHead/`): screen, ear servo, roll servo; the camera drives it over Bluetooth from the Follow page. See [head.md](head.md).
- [ ] Ear check on the real head: `EAR_ZERO`, `EAR_DIR`, `EAR_MAX` (Follow page, Setup and testing, Head test, Ears). Then the mood-driven ears on the arm.
- [ ] J5 straight at boot (`ROLL_ZERO` = 90) before mounting the head.
- [ ] After a page reload, Chrome needs a click on Connect head again (it can't reconnect by itself unless its Web Bluetooth "new permissions backend" is on).
- [ ] Decide the XIAO pin map and add it to [wiring.md](wiring.md).

## Person following

- [x] Where the laptop sits: the base faces the person at the laptop at J1 = 3091 (`J1_FRONT` in `arm_doctor.py`) on the build desk.
- [x] Follow loop: the Follow page (`software/follow/`) finds your face with the webcam, and Arm Doctor drives J1 with the safety checks in [software.md](software.md).
- [ ] Try mode 2 (head tilt) and mode 3 (bunny / nap poses on J2–J3) on the real arm.
- [x] Mode 4 (follow my hand, IK) and mode 5 (drag the arm) run on the real arm; J4 direction fixed to −1.
- [ ] On the real arm: the faster happy move, the angry move, Hand follow × above 1, and two hands in view.
- [x] Head eyes and ears from the camera, over Bluetooth from the Follow page.

## Simulation (idea)

- [ ] URDF of Vb11 from the 3D model (joint axes and link lengths are in [design-notes.md](design-notes.md)), then Isaac Sim or another simulator.

## Docs

- [ ] Some agent prompts in `software/agent_prompts/` were written for base v9 / lid v10. The steps still apply to base v10 (same screws and posts).
- [ ] The STL files are in their print-plate positions, not centred. Slicers re-centre them on import.
