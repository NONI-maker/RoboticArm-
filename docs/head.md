# Head

The head is its own module: it runs on 5 V alone and joins the arm with 2 screws on the roll horn and one 3-pin plug.

## Parts

- Waveshare 2.8" resistive touch LCD (HX8347D driver, XPT2046 touch, SPI, 320 × 240). Board 79.9 × 50.8 mm, holes 74.9 × 45.8, active area 57.6 × 43.2. 5 V in, 3.3 V logic.
- Seeed XIAO ESP32S3 with pre-soldered pins.
- MG90S ear/gripper servo in the head. The second MG90S (J5 roll) sits in the wrist bracket under the head.
- Gripper jaws: driven jaw on the ear servo horn, idler jaw on a 625ZZ, TPU tip pads.

## Head A vs head B

Plate G prints both so you can choose. **Head A is the default** in the 3D model and the main STL set; head B is in `hardware/stl/head_option_B/`.

![Head A vs head B](images/heads_A_vs_B.png)

| | Head A v3 | Head B |
|---|---|---|
| Files | `13_head_front_v3`, `14_head_back_v3`, `15_xiao_bar`, `16_ear_servo_strap` | `head_option_B/*` |
| Size | 85.3 × 57.4 mm face | 69 × 54 mm face |
| Screen | Recessed bezel (window 60 × 46), board on 4 posts, glass against the bezel | Screen held by two printed clamps (L/R) |
| XIAO | Pocket in the back wall, USB-C flush in the right side wall, hold-down bar | Same bar design |
| Closing | Back slides into the front on 4 side blocks, 4 × M2×6 from the sides | |

Fill in the empty cells when B is assembled. Head B's screen position (picture offset) hasn't been measured yet.

## Checked against real CAD

The head was checked against the published CAD of the MG90S and the XIAO ESP32S3 (with its soldered pins) before printing.

![Real CAD check](images/head_real_cad_check.png)

## Firmware: not written yet

Decided:

- The laptop does the person tracking with its own webcam. There is **no camera** on the arm or in the head.
- The laptop tells the XIAO what to do over **Wi-Fi**. USB-C is for flashing only (reachable from the side wall with the head closed).
- The XIAO drives the screen, the ear/gripper servo and the J5 roll servo.

Open (decide together before writing code):

- Wi-Fi protocol between laptop and XIAO (HTTP, WebSocket or UDP; message format).
- Who draws the face: the XIAO draws it, or the laptop sends images. Today the bunny face exists only as an animation in the 3D viewer.
- XIAO pin map for the screen (SPI + touch), ear servo and roll servo. Add it to [wiring.md](wiring.md).
- Framework: Arduino or ESP-IDF.

Proposed layout once it starts: `firmware/head/` for the XIAO code, with a README that lists the pin map and the protocol.
