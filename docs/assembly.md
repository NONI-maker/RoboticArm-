# Assembly (Vb11)

Build in this order: servo IDs, base, turntable, shoulder, upper arm, forearm, elbow, wrist, first moves, then the roll servo and the 2.0in head (built on the bench, joined last).

In the pictures, parts being fitted are solid and parts already in place are see-through.

## Before you start

**You need:** 8 heat-set inserts, M3×12 screws (24), the M3×6 screws from the servo bags, M2 screws for the head (see [bom.md](bom.md)), a thin screwdriver, a soldering iron.

**The horn rule.** Every STS3215 horn goes on with the servo held at its centre (2048). For each joint N:

1. On the laptop: `limit 40`, then `center N` (the servo moves to 2048 and holds).
2. Hold the part straight (the zero pose below), press the horn on, screw the part to it.
3. `status`: joint N must read **2048 ± 15**. If not, pull the horn and repeat.
4. `torque off`.

Commands are run with `desk_arm_bus.py` (see [software.md](software.md)), for example `.\.venv\Scripts\python.exe desk_arm_bus.py COM3 center 3`. The Arm Doctor app has the same buttons in its Build tab.

**Zero pose (all joints at 2048):** J1 facing forward, J2 upper arm straight up, J3 forearm in line with the upper arm, J4 wrist in line with the forearm.

## 0. Servo IDs

All STS3215 ship as ID 1. Connect **one servo at a time** to the adapter (12 V plugged in), scan, and set its ID:

| ID | Joint |
|---|---|
| 1 | J1 base yaw |
| 2 | J2 shoulder |
| 3 | J3 elbow |
| 4 | J4 wrist pitch |
| 5 | spare |

Write the ID on each case with a marker. Arm Doctor's Build tab has a Scan / Set ID step for this; on the command line it's `scan` then `setid 1 N`.

## 1. J1, adapter and J1 cover

![Step 1](images/build_steps/step1.jpg)

- Press 5 heat-set inserts into the tops of the 5 lid posts (soldering iron, about 220 °C).
- Set the bus adapter on its 4 posts in the back pod and fix it with 4 × M2×6 self-tappers (2 on a diagonal are enough). USB-C, DC jack and terminal sit at the back.
- Plug both bus cables into J1. Lay them flat in the floor channels, out through the wide opening in the end wall.
- Push J1 into its pocket, shaft up. It sits flat on the shaped floor.
- J1 cover on top, 4 × M3×12.

Cable: adapter → J1, 152 mm.

## 2. J1 horn (before the lid)

![Step 2](images/build_steps/step2.jpg)

- `limit 40`, `center 1`.
- Press the horn onto the shaft through the hole in the cover. Hold it and tighten its centre screw.
- `status` (J1 2048 ± 15), `torque off`.

The horn **cannot** go on once the lid is fitted.

## 3. Turntable (on the bench)

![Step 3](images/build_steps/step3.jpg)

- Press 3 inserts into the underside of the platter.
- Press the 6808 bearing into the lid.
- Lay the **0.6 mm** shim ring on the bearing's inner ring.
- Set the platter (with its yoke) on top.
- Push the hub up through the bearing from below. 3 × M3×12 from below.
- Turn the platter by hand. Drags on the lid: use the 0.8 or 1.0 mm shim. Spins freely: try the 0.4 mm shim for less wobble.

## 4. Lid onto the base

![Step 4](images/build_steps/step4.jpg)

- Feed the J1 → J2 cable, plug first, up through the opening in the hub and platter.
- Lower the lid onto the base. It only seats one way.
- 5 × M3×12 lid screws from the top.
- Turn the platter until its 4 wells line up with the horn. 4 × M3×6 (servo bag) down the wells into the horn (thin screwdriver).

## 5. J2 into the yoke

![Step 5](images/build_steps/step5.jpg)

- Plug both cables into J2.
- Slide J2 into the yoke, plugs down. It is a snug fit: sand lightly if it won't go by hand.
- Close the yoke cover, 4 × M3×12. If it doesn't sit flat, a wire is out of its channel.

Cable: J1 → J2, 247 mm.

## 6. Upper arm

![Step 6](images/build_steps/step6.jpg)

- `center 2`. Hold plate A straight up. Horn on so its 4 holes line up with plate A. Screw plate A on (4 × M3×6).
- `status`, `torque off`.
- Fit the plain (passive) horn on J2's back shaft. Plate B onto it: its round spigot goes through the hole in the yoke cover, 4 × M3×6 from the outside.
- Lay the bus cable in the groove on the inside of plate B.

## 7. Forearm (on the bench)

![Step 7](images/build_steps/step7.jpg)

- J2 → J3 cable (438 mm) into J3, J3 → J4 link (75 mm), 12 V tap (49 mm) into J4's spare port.
- Both servos into the front half, plugs toward the middle.
- Fit the plain horns on the back shafts of J3 and J4 **now**.
- Close the rear half, 7 × M3×12.
- Set the LM2596 to 5.0 V **first**, then click it onto its 2 pins and 2 snap hooks on the forearm side. Tap to IN, output wires taped for now. Cover on (2 × M3×6).

## 8. Elbow

![Step 8](images/build_steps/step8.jpg)

- `center 3`. Forearm between the plates, straight in line with the upper arm.
- J3 horn on, plate A to it (4 × M3×6). Plate B's spigot through the rear-half hole onto J3's plain horn (4 × M3×6).
- `status`, `torque off`.

## 9. Wrist

![Step 9](images/build_steps/step9.jpg)

- `center 4`. Wrist bracket straight in line with the forearm.
- J4 horn on, bracket screwed to both horns (4 + 4 × M3×6).
- `status`, `torque off`, `scan` → `[1, 2, 3, 4]`.

## 10. First moves

- Clamp or bolt the base to the table.
- Torque off: move every joint by hand end to end. Nothing catches, no cable pulls tight.
- `limit 40`, then small moves on one joint at a time (`move N 1900`, `move N 2200`, `center N`).
- Measure the safe range (Arm Doctor → Move → Safe range, or `sweep 60`) and move each joint to both ends while it runs. **J1: stay inside ±90° (1024–3072)** so it doesn't wrap past 0/4095.
- Record and play a short move to check everything (`record wave.csv 15`, `play wave.csv`).

## 11. Roll servo (J5) and 5 V

![Step 11](images/build_steps/step10.jpg)

- Check the LM2596 output reads 5.0 V before anything is connected to it.
- Push the MG90S up into the wrist bracket, spline through the web window, ears on the seat pads (2 × M2×5).
- Roll strap across the servo bottom into the 2 posts (2 × M2×6).
- Roll servo red and brown to the LM2596 output.
- Make up the 3-wire head lead (5 V, GND, roll signal) with a 3-pin plug, up through the web slot.
- Don't fit the round horn yet (step 15).

## 12. Screen into the head front

![Step 12](images/build_steps/step11.jpg)

- Solder or plug the screen's 7 wires on first.
- Head front face down. Screen in glass first, header on the left; the glass sits in its pocket behind the 44 × 34 window.
- The 2 clamp bars across the back of the board, 4 × M2×6 into the posts. Snug only: the glass cracks if forced.

## 13. XIAO and ear servo into the head back

![Step 13](images/build_steps/step12.jpg)

- XIAO into its back-wall pocket, USB-C out through the right-side port. Hold-down bar over it: tongue into the slot, 1 × M2×6.
- Ear MG90S through the back wall onto its seat pads (2 × M2×6 ear screws), strap across its bottom (2 × M2×6).
- Wire the screen, the ear servo and the head lead to the XIAO (pin map in [head.md](head.md) once it's fixed).
- Flash the XIAO over USB-C now. The port stays reachable from the side once the head is closed.

## 14. Close the head, fit the jaws

![Step 14](images/build_steps/step13.jpg)

- Slide the back into the front on its side blocks, no wire pinched. 2 × M2×6 from each side.
- Screw the double-arm horn to the driven jaw (2 × M2×5), press it onto the ear servo spline.
- Idler jaw: 625ZZ into the jaw, printed sleeve through the bearing (flange up), M3×12 into the post until the inner ring is clamped. The jaw must spin freely.
- TPU pads into both jaw tips.
- To test the head alone, feed 5 V into the head lead.

## 15. Head onto the arm

![Step 15](images/build_steps/step14.jpg)

- Centre the roll servo from the XIAO (90°). No firmware yet: fit the horn facing forward and re-seat it later.
- Press the round MG90S horn onto the roll spline.
- Feed the head lead up through the kidney slot in the head floor and plug it in.
- Set the head on the horn facing forward and screw the floor to the horn from inside (2 × M2×4).

## 16. Whole-arm check

- Torque off: move J4 by hand end to end with the head on. Nothing catches, the head lead doesn't pull.
- Turn the head by hand ±90° (power off): the lead must not pull tight.
- `limit 40`, then measure the safe range again: the head changes the safe ends of J3 and J4.
- Power the head and check the face, ears and roll.

## Cables

Lengths plug to plug, the loops tolerate ±10 mm: adapter → J1 152 mm, J1 → J2 247 mm, J2 → J3 438 mm (needs a splice), J3 → J4 75 mm, 12 V tap J4 → LM2596 49 mm. Routing is in [wiring.md](wiring.md).
