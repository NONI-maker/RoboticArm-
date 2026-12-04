# Head

The head is its own module: it runs on 5 V alone and joins the arm with 2 screws on the roll horn and one 3-pin plug.

## Parts

- **Screen:** 2.0" IPS TFT, 240 × 320, SPI (GMT020-02 panel). Board 62 × 38 mm, glass 49.7 × 37.2 mm, 7-pin 2.54 mm header on the left. No touch.
- Seeed XIAO ESP32S3 with pre-soldered pins.
- MG90S ear/gripper servo in the head. The second MG90S (J5 roll) sits in the wrist bracket under the head.
- Gripper jaws: driven jaw on the ear servo horn, idler jaw on a 625ZZ, TPU tip pads.

## The 2.0in head (chosen)

![2.0in head](images/head_2in.png)

| | |
|---|---|
| Files | `13_head_front_2in`, `14_head_back_2in`, `15_xiao_bar`, `16_ear_servo_strap`, `24_screen_clamp_L`, `24_screen_clamp_R` |
| Shell | 69 × 54 mm face |
| Screen | Glass in a pocket behind a 44 × 34 window, board held by 2 printed clamp bars (4 × M2×6 into posts) |
| XIAO | Pocket in the back wall, USB-C flush in the right side wall, hold-down bar (1 × M2×6) |
| Ear servo | On seat pads through the back wall, strap across its bottom (2 × M2×6) |
| Closing | Back slides into the front on its side blocks, 2 × M2×6 from each side |
| Gripper | Same idler post and jaws as before |

Build steps: [assembly.md](assembly.md), steps 11–15.

Still to check on the real part: where the picture sits in the window (the screen's offset), and that your module's board size and header side match (62 × 38, header on the left).

## Head A (2.8in, not used)

The first head was built around the Waveshare 2.8" resistive touch LCD (85.3 × 57.4 mm face). It's kept in `hardware/stl/head_option_A_2.8in/` for reference only.

![Head A vs the 2.0in head](images/heads_A_vs_B.png)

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
