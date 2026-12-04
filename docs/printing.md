# Printing (Vb11)

Every STL in [`hardware/stl/`](../hardware/stl) is already turned the right way for the bed. Drop it on the plate and slice; don't rotate it.

## Settings

Tested on a **Bambu Lab P2S** (256 × 256 mm bed). Any printer with a 220 × 220 mm bed fits every part.

| Setting | Value |
|---|---|
| Layer height | 0.2 mm |
| Walls | 3 (wrist bracket: 4) |
| Infill | 15% gyroid (wrist bracket: 25%) |
| Supports | Organic (tree), **from the build plate only**, only where the part notes say |
| Material | PLA. TPU 95A for the two tip pads (100% infill, ≤ 25 mm/s). PETG is better for the idler sleeve if you have it. |
| Brim | Small parts only |

The heat-set insert holes are Ø4.0 mm with a 0.4 mm lead-in for HANGLIFE M3×5×4 inserts. If your inserts are different, test one hole first.

## Ready plates

Open these in Bambu Studio or PrusaSlicer. They are already arranged and each stays under 200 g.

| Plate | What's on it |
|---|---|
| [`PLATE_1_base_tub_v10_P2S.3mf`](../hardware/plates/PLATE_1_base_tub_v10_P2S.3mf) | Base tub v10 (black) |
| [`PLATE_2_lid_platter_hub_j1cover_P2S.3mf`](../hardware/plates/PLATE_2_lid_platter_hub_j1cover_P2S.3mf) | Lid v11, platter + yoke v4, hub v3, J1 cover v2 |
| [`PLATE_G_heads_A_B_bracket_clamps_P2S.3mf`](../hardware/plates/PLATE_G_heads_A_B_bracket_clamps_P2S.3mf) | Both heads (2.0in and 2.8in), wrist bracket v2 on its U edge, roll strap, adapter clamp kit. To print only the 2.0in head, delete the 2.8in head parts (the larger shell, its bar and strap) before slicing, or print the single STLs. |

The arm plates, forearm, LM2596 cover, jaws, sleeve, pads and shims have no ready plate: put the single STLs on a plate yourself.

![Plate G](images/plate_G_preview.png)

## Wrist bracket orientation

The wrist bracket prints **on its side, with the U (both cheek edges and the web edge) flat on the bed**. Every layer is then a full U, so the cheek-to-web corners never split along a layer line. The STL is already turned this way.

![Wrist bracket print orientation](images/wrist_bracket_print_orientation.png)

## Every part

Sizes are as the part sits on the bed. Mass is from the model at 0.5 g per cm³ (a rough guide).

| File | Part | Colour | Size (mm) | ≈ g | How it sits |
|---|---|---|---|---:|---|
| [`01_base_tub_v10.stl`](../hardware/stl/01_base_tub_v10.stl) | Base tub v10 | black PLA | 166 × 168 × 41.6 | 83.7 | Floor face down. Supports only for the DC-jack hole and the hex pockets. |
| [`02_base_lid_v11.stl`](../hardware/stl/02_base_lid_v11.stl) | Base lid v11 (bearing seat) | white PLA | 156 × 156 × 19.7 | 53.4 | Upside down: top face on the bed, bearing seat open to the bed. Hex traps open to the bed. Only a few cm³ of support under the rib ends and post bosses. |
| [`03_platter_yoke_v4.stl`](../hardware/stl/03_platter_yoke_v4.stl) | Platter + J2 yoke v4 (one piece) | white PLA | 130 × 130 × 70 | 64.9 | Flat underside on the bed, yoke up. No supports needed under the disk. |
| [`04_hub_v3.stl`](../hardware/stl/04_hub_v3.stl) | Hub v3 (clamps the 6808 bearing) | white PLA | 42.6 × 42.6 × 16.5 | 8.8 | Upside down: the cut face on the bed. No supports. |
| [`05_j1_cover_v2.stl`](../hardware/stl/05_j1_cover_v2.stl) | J1 cover v2 | white PLA | 41.6 × 48.8 × 9 | 3.9 | Top face down on the bed. No supports. Prints on the base tub plate. |
| [`06_yoke_cover.stl`](../hardware/stl/06_yoke_cover.stl) | Yoke rear cover (J2) | white PLA | 33.6 × 62.4 × 5.6 | 2.2 | Mating face on the bed. Flat plate with the Ø21.2 passive-horn hole. Inside: recesses for the servo's rear block and pins. |
| [`07_upper_arm_plate_A.stl`](../hardware/stl/07_upper_arm_plate_A.stl) | Upper arm plate A (horn side) | white PLA | 48 × 154 × 7 | 18.1 | Inner face on the bed. Flat plate, no supports. |
| [`08_upper_arm_plate_B.stl`](../hardware/stl/08_upper_arm_plate_B.stl) | Upper arm plate B (passive-horn side) | white PLA | 48 × 154 × 12.6 | 17.1 | Outer face on the bed, the two passive-horn spigots pointing up. No supports: the small steps inside the four screw counterbores bridge. |
| [`09_forearm_front.stl`](../hardware/stl/09_forearm_front.stl) | Forearm front half (J3 + J4 pockets) | white PLA | 48 × 141 × 27.2 | 26.4 | Outer skin on the bed, both servo pockets facing up. Supports in the two Ø18 horn holes. Inside: recesses for the servos' raised top plates. |
| [`10_forearm_rear.stl`](../hardware/stl/10_forearm_rear.stl) | Forearm rear half | white PLA | 48 × 141 × 14 | 13.8 | Outer skin on the bed. The skin is flat now (no pivot bosses), with two Ø21.2 holes for the passive horns. Inside: recesses for the servos' rear blocks and pins. |
| [`11_lm2596_cover.stl`](../hardware/stl/11_lm2596_cover.stl) | LM2596 buck cover (vented) | grey PLA | 37.2 × 55.8 × 17.8 | 3.2 | Vented top on the bed, open side and screw ears up. Prints without supports; the vent slots bridge. |
| [`12_wrist_bracket_v2.stl`](../hardware/stl/12_wrist_bracket_v2.stl) | Wrist bracket v2 (carries the J5 roll MG90S) | white PLA | 67.1 × 53.2 × 37 | 15.3 | On its side: the U (both cheek edges and the web edge) flat on the bed, so every layer is a full U and the cheek-to-web corners are never split between layers. Build-plate supports only under the 2 strap posts. 4 walls, 25% infill recommended. |
| [`13_head_front_2in.stl`](../hardware/stl/13_head_front_2in.stl) | Head front, 2.0in screen (window 44 × 34) | white PLA | 69 × 54 × 22 | 9.6 | Face down on the bed, posts up. No supports. |
| [`14_head_back_2in.stl`](../hardware/stl/14_head_back_2in.stl) | Head back (XIAO pocket, ear servo, idler post) | white PLA | 69 × 54 × 30.3 | 19.8 | Back face down. Supports under the back wall and in the horn recess, as before. |
| [`15_xiao_bar.stl`](../hardware/stl/15_xiao_bar.stl) | XIAO hold-down bar | white PLA | 26.6 × 14.3 × 2.2 | 0.3 | Flat on the bed. No supports. |
| [`16_ear_servo_strap.stl`](../hardware/stl/16_ear_servo_strap.stl) | Ear servo strap | white PLA | 25.2 × 8 × 2 | 0.2 | Flat on the bed. No supports. |
| [`17_roll_servo_strap.stl`](../hardware/stl/17_roll_servo_strap.stl) | Roll servo strap | white PLA | 8 × 28 × 2 | 0.3 | Flat on the bed. No supports. |
| [`18_jaw_driven.stl`](../hardware/stl/18_jaw_driven.stl) | Jaw, driven (on the MG90S horn) | light grey PLA | 26 × 82.8 × 6 | 2.8 | Back face on the bed, pad notch and tooth side facing up. Flat plate, no supports. The horn screw heads sit in counterbores on the bed face. |
| [`19_jaw_idler.stl`](../hardware/stl/19_jaw_idler.stl) | Jaw, idler (on a 625ZZ) | light grey PLA | 25.8 × 81.4 × 6 | 2.4 | Back face on the bed, pad notch and bearing seat facing up. Flat plate, no supports. |
| [`20_idler_sleeve.stl`](../hardware/stl/20_idler_sleeve.stl) | Idler sleeve | white PLA | 7.4 × 7.4 × 6.6 | 0.1 | Flange on the bed, tube up. No supports. PETG wears better than PLA if you have it. |
| [`21_tip_pad_L_TPU.stl`](../hardware/stl/21_tip_pad_L_TPU.stl) | Tip pad L | TPU 95A | 5.1 × 21.8 × 4.8 | 0.4 | Flat, TPU 95A, 100% infill, slow (≤ 25 mm/s). |
| [`22_tip_pad_R_TPU.stl`](../hardware/stl/22_tip_pad_R_TPU.stl) | Tip pad R | TPU 95A | 5.1 × 21.8 × 4.8 | 0.4 | Flat, TPU 95A, 100% infill, slow (≤ 25 mm/s). |
| [`23_bearing_shim_0.4mm.stl`](../hardware/stl/23_bearing_shim_0.4mm.stl) | Bearing shim 0.4 mm (try) | white PLA | 44 × 44 × 0.4 | 0.1 | Flat, 0.2 mm layers. Spare thickness: see the 0.6 mm shim. |
| [`23_bearing_shim_0.6mm.stl`](../hardware/stl/23_bearing_shim_0.6mm.stl) | Bearing shim 0.6 mm (start here) | white PLA | 44 × 44 × 0.6 | 0.1 | Flat. Print all four at 0.2 mm layers. Start with 0.6 (0.4 mm gap). If the platter turns freely, try the 0.4 shim for a tighter 0.2 mm gap; if it drags, go thicker. |
| [`23_bearing_shim_0.8mm.stl`](../hardware/stl/23_bearing_shim_0.8mm.stl) | Bearing shim 0.8 mm (if it drags) | white PLA | 44 × 44 × 0.8 | 0.1 | Flat, 0.2 mm layers. Use if the platter drags on the lid. |
| [`23_bearing_shim_1.0mm.stl`](../hardware/stl/23_bearing_shim_1.0mm.stl) | Bearing shim 1.0 mm (if it drags) | white PLA | 44 × 44 × 1 | 0.1 | Flat, 0.2 mm layers. Use if the platter still drags with 0.8. |
| [`24_screen_clamp_L.stl`](../hardware/stl/24_screen_clamp_L.stl) | Screen clamp bar L | white PLA | 5 × 48.1 × 2 | 0.3 | Flat on the bed. No supports. |
| [`24_screen_clamp_R.stl`](../hardware/stl/24_screen_clamp_R.stl) | Screen clamp bar R | white PLA | 5 × 48.1 × 2 | 0.3 | Flat on the bed. No supports. |

### Head A, 2.8in screen (not used, kept for reference)

| File | Part | Colour | Size (mm) | ≈ g | How it sits |
|---|---|---|---|---:|---|
| [`A_head_front_v3.stl`](../hardware/stl/head_option_A_2.8in/A_head_front_v3.stl) | Head A front v3 (2.8in screen, not used) | white PLA | 85.3 × 57.4 × 22 | 7.8 | Face down on the bed, posts up. No supports. |
| [`A_head_back_v3.stl`](../hardware/stl/head_option_A_2.8in/A_head_back_v3.stl) | Head A back v3 (not used) | white PLA | 85.3 × 57.4 × 30.2 | 22.6 | Back face down. Supports under the back wall and in the horn recess. |
| [`A_xiao_bar.stl`](../hardware/stl/head_option_A_2.8in/A_xiao_bar.stl) | Head A XIAO bar (not used) | white PLA | 26.6 × 14.3 × 2.2 | 0.3 | Flat on the bed. |
| [`A_ear_servo_strap.stl`](../hardware/stl/head_option_A_2.8in/A_ear_servo_strap.stl) | Head A ear servo strap (not used) | white PLA | 25.2 × 8 × 2 | 0.2 | Flat on the bed. |

### Extras (optional)

| File | Part | Colour | Size (mm) | ≈ g | How it sits |
|---|---|---|---|---:|---|
| [`adapter_clamp_block_L.stl`](../hardware/stl/extras/adapter_clamp_block_L.stl) | Adapter clamp block L (optional) | white PLA | 14 × 7.9 × 8.8 | 0.4 | Only for a base without adapter screw posts (v8). Flat side down. |
| [`adapter_clamp_block_R.stl`](../hardware/stl/extras/adapter_clamp_block_R.stl) | Adapter clamp block R (optional) | white PLA | 14 × 7.9 × 8.8 | 0.4 | Same as block L. |
| [`adapter_clamp_tab_L.stl`](../hardware/stl/extras/adapter_clamp_tab_L.stl) | Adapter clamp tab L (optional) | white PLA | 9.2 × 12.9 × 4 | 0.2 | Same as block L. |
| [`adapter_clamp_tab_R.stl`](../hardware/stl/extras/adapter_clamp_tab_R.stl) | Adapter clamp tab R (optional) | white PLA | 9.2 × 12.9 × 4 | 0.2 | Same as block L. |

## Print one of each, except

- Bearing shims: print all four (0.4, 0.6, 0.8, 1.0 mm). Start with 0.6; swap after the turntable test in [assembly.md](assembly.md).
- Head A (2.8in): don't print it. The 2.0in head is the one in use.
- Extras: only if your base has no screw posts for the bus adapter (the v8 base). Base v10 has posts.

## Before the big parts

Test-fit first: print the yoke cover or a forearm half and push a servo in. It should slide in by hand with no rattle (0.15–0.2 mm per side). Press one heat-set insert into a test hole.
