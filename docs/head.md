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

## Firmware: `firmware/head/BunnyHead/`

Noam's `BunnyHead.ino` draws the dot-matrix bunny face (the same faces as the 3D viewer), blinks, moves the eyes, and drives the ear/gripper servo (D4) and the J5 roll servo (D5) smoothly and inside limits. The laptop does the person tracking with its own webcam; there is no camera on the arm or in the head.

**Board on the build: XIAO ESP32-C5.** The code also runs on the XIAO ESP32S3; the pins are named by the XIAO pads. Arduino IDE settings:

| Setting | Value |
|---|---|
| Board | XIAO_ESP32C5 (or XIAO_ESP32S3) |
| esp32 by Espressif | 3.3.5 or newer (tested with 3.3.12) |
| PSRAM | Enabled (S3: OPI PSRAM) |
| USB CDC On Boot | Enabled |
| Libraries | Adafruit ST7735 and ST7789 Library, Adafruit GFX Library |

Pins: screen SCL D8, SDA D10, RES D3, DC D0, CS D1; ear servo D4; roll servo D5. Servo power comes from the LM2596 5 V on the forearm, so on USB alone the servos don't move.

### How the camera drives it

The head has no cable to the laptop: USB-C is for flashing only, and the arm's only USB-C cable goes to the base. **Arm Doctor holds the head's one Bluetooth LE link** (`software/head_link.py`): it finds BunnyHead when it starts, pings it every 2 s, and connects again by itself if the link drops or the head goes quiet for 7 s. The Follow page and the Move tab send their lines to Arm Doctor, so neither connects anything and a reload changes nothing. About 15 times a second the Follow page sends one line:

```
E <mood> <gx> <gy>        e.g.  E happy 0.12 -0.30
```

- **Eyes** (`gx`, `gy`, −1..1): where the target is *relative to where the head points*. The eyes get to you first and settle back to centre once the arm faces you. The target is your face in modes 1–3 and the followed hand in mode 4. About 20° off-centre is the full look sideways (`EYE_RANGE` in `sketch.js`).
- **Face and ears** change when the mood changes. J5 roll never moves for the camera.

| Mood | Face | Ears (0 closed … `EAR_MAX` 25) |
|---|---|---|
| awake | idle | `EAR_REST` 8 |
| happy | happy, with the happy wiggle | `EAR_HAPPY` 18 |
| surprised | surprised, ears pop wide | back to 8 |
| sleepy | sleepy | `EAR_SLEEPY` 3, slowly |
| asleep | sleepy | 0, slowly |
| angry | angry | 0 |

- No line for 2 s (`LINK_TIMEOUT`): the eyes wander on their own and the ears go back to rest.
- A manual command (`FACE`, `EMOTE`, `EARS`, `ROLL`, `LOOK`, `CENTER`) takes over until the camera's next line. The Follow page's head test buttons pause the camera for 6 s for this.
- During the Follow page's demo the page sends no `E` lines; it sends the demo's own `FACE`, `EARS`, `LOOK` and `EMOTE <name> still` lines (see [software.md](software.md), Demo).

### Bluetooth link

The head advertises as **BunnyHead** with the Nordic UART service. It takes **one link at a time**: once Arm Doctor (or a phone app such as nRF Connect) is connected, it stops advertising, so nothing else can latch on, and it advertises again when that link closes. If a link goes quiet for 9 s (the laptop slept, Arm Doctor was killed, Windows kept a dead link), the head drops it from its side and advertises again, so Arm Doctor's next try finds it free. If the link still won't close 30 s later, the head restarts itself (STATUS then says `boot software`). Servos start one at a time after Bluetooth and the screen are up, and the Head safe range steps glide at 60°/s instead of jumping, so the 5 V from the LM2596 doesn't dip and restart the head.

| | UUID | |
|---|---|---|
| Service | `6E400001-B5A3-F393-E0A9-E50E24DCCA9E` | |
| RX | `6E400002-B5A3-F393-E0A9-E50E24DCCA9E` | write text lines here, newline-terminated (a line may arrive in pieces) |
| TX | `6E400003-B5A3-F393-E0A9-E50E24DCCA9E` | answers come back as notifications, newline-terminated |

Incoming lines go through a queue to the main loop, so Bluetooth never runs a command in the middle of drawing a frame. Noam's optional Wi-Fi (UDP port 4210) is still there, off unless `WIFI_SSID` is filled in.

### Commands (USB serial 115200, Bluetooth, or UDP)

| Command | |
|---|---|
| `FACE <name>` | idle happy hello curious sleepy surprised sad focus wink angry love |
| `EMOTE <name>` | face + ears + roll together: hello happy curious surprised sad sleepy love |
| `EMOTE <name> still` | the same, face and ears only: J5 stays where it is (the Follow page's demo uses this) |
| `EARS <deg>` | ear spread, 0 (closed) .. widest (from the saved range) |
| `ROLL <deg>` | head roll inside the saved range (0 = straight) |
| `LOOK <gx> <gy>` / `LOOK off` | where the eyes look / wander on their own |
| `CENTER` | ears closed, roll straight, face idle |
| `STATUS` | face, ears, roll, Bluetooth links, camera mood, Wi-Fi, and why it last started (`boot brownout` = the servos pulled its power down) |
| `PING` | `pong face <name> ears <deg> mood <mood>` |
| `SERVO ROLL\|EARS <deg>` | step one servo to a raw angle (0–180), ignoring the range: for finding its ends |
| `RANGE` | `range roll <end> <straight> <end> ears <closed> <widest>` (servo degrees) |
| `RANGE ROLL <end> <straight> <end>` / `RANGE EARS <closed> <widest>` / `RANGE RESET` | save the safe range on the head (kept through power-offs) |
| `E <mood> <gx> <gy>` | the Follow page's line (above) |

Connect, disconnect or pick a head in Arm Doctor's **Connections** menu (right end of the top bar); it says why the head isn't connected. If the head won't connect: power it from the arm (12 V on), close any old Arm Doctor or Follow tab in Chrome and any phone app that holds it, and if Windows Settings → Bluetooth & devices lists BunnyHead, remove it there (Arm Doctor connects without pairing). New head code goes in over USB from Arm Doctor's **Head code** tab. The Move tab's head line shows why the head last started; `brownout` means the servos pulled its power down.

### Head safe range (J5 and the ears)

Arm Doctor → Move → **Head safe range**. The Follow page can stay open: each step holds its camera lines for 8 s.

1. Wait for the head line to say connected (Arm Doctor connects it by itself; use Connections in the top bar if it doesn't).
2. J5: step it (◀ 10 / ◀ 2 / 2 ▶ / 10 ▶) to one end and press **One end**, to the other end and press **Other end**, to straight and press **Straight**. Stop before the head lead pulls or anything touches.
3. Ears: step to closed and press **Closed**, to the widest safe spread and press **Widest**.
4. **Save head range**. The head keeps it in its flash and never goes past it; **Test** runs end, straight, other end, then the ears.

Until it's set, the head uses the defaults at the top of `BunnyHead.ino` (J5 30° · 90° · 150°, ears 90° → 115°).
