# Known issues and to-do

Pick something, open an issue for it (or comment on the existing one), and say you're on it.

## Calibration and control

- [ ] **J1 safe range is invalid.** J1 wrapped past 0/4095 during the sweep. Re-run the safe range, keeping J1 within ±90° (1024–3072).
- [ ] **Joint directions not measured.** Move each joint +100 steps and note which way it turns; fill in [software.md](software.md).
- [ ] Record a Rest / Fold pose on the real arm and add it to `software/`.
- [ ] Map the model poses (Bunny, Ready, Look…) to servo steps once directions are known.

## Head

- [ ] Choose head A or head B after printing Plate G.
- [ ] Measure head B's screen offset.
- [ ] Write the head firmware (XIAO ESP32S3): screen, ear servo, roll servo, Wi-Fi link. Open decisions are listed in [head.md](head.md).
- [ ] Decide the XIAO pin map and add it to [wiring.md](wiring.md).

## Person following

- [ ] Where the laptop sits relative to the arm (behind or beside, distance, camera height vs the base). Needed for the follow code.
- [ ] Follow loop: webcam → person position → J1 yaw (and J2/J3 for height) → `desk_arm_bus`-style moves with the safety checks in [software.md](software.md).

## Simulation (idea)

- [ ] URDF of Vb11 from the 3D model (joint axes and link lengths are in [design-notes.md](design-notes.md)), then Isaac Sim or another simulator.

## Docs

- [ ] Some agent prompts in `software/agent_prompts/` were written for base v9 / lid v10. The steps still apply to base v10 (same screws and posts).
- [ ] The STL files are in their print-plate positions, not centred. Slicers re-centre them on import.
