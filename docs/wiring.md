# Wiring and cables (Vb11)

## Overview

```
Laptop ──USB-C──► Waveshare Bus Servo Adapter (A) ◄── 12 V 5 A brick (5.5 × 2.1, centre +)
                     │ jumpers on B, 1 Mbaud
                     ▼
                   J1 (ID 1) ──► J2 (ID 2) ──► J3 (ID 3) ──► J4 (ID 4)
                                                               │ spare port
                                                               ▼ 2-wire 12 V tap (data wire cut)
                                                          LM2596 → 5.0 V
                                                           │            │
                                                 J5 roll MG90S     3-pin head lead (5 V, GND, roll signal)
                                                                        │
                                                                        ▼
                                                         Head: XIAO ESP32S3, 2.0" screen, ear MG90S
```

- One 12 V supply powers everything. The bus only answers with 12 V plugged in.
- The head (XIAO ESP32-C5 on the build) talks to the laptop over **Bluetooth LE**, held by Arm Doctor (`software/head_link.py`). No data wire runs down the arm; USB-C on the head is for flashing only.
- The J5 roll servo is powered from the LM2596; its signal comes from the XIAO through the head lead.

![Bus adapter connectors](images/bus_adapter_connectors.png)

## Bus adapter

- Waveshare Bus Servo Adapter (A), CH343 USB chip. Both jumper caps on **B**.
- On Windows it shows up as a COM port (COM3 on the build laptop). Find it with `python -m serial.tools.list_ports -v`.
- Protocol: Feetech STS (`PacketHandler(0)`), 1,000,000 baud.

## Cable runs

All bus cables are the servos' own flat 3-wire cables (4.6 × 1.5 mm, 5264 plugs). They only bend the flat way and twist on free lengths. Lengths are plug to plug; each loop tolerates ±10 mm.

| Run | Length | Route |
|---|---:|---|
| Bus 1: adapter → J1 | 152 mm | From the adapter port, loose round the far end of J1, into the floor channel under it and up into the socket. |
| Bus 2: J1 → J2 | 247 mm | Second J1 socket, out of the floor channel, over the servo top and up the platter slot (base loop, twists ±90° with the turntable). Then along the tunnel under the yoke, one 45° fold, up the channel behind J2. |
| Bus 3: J2 → J3 | 438 mm | Second J2 socket, down its channel, out low on the yoke cover. Free loop below plate B, along the 6.0 × 2.3 mm groove inside plate B, free loop round the elbow into the forearm side outlet, one 45° fold, down behind J3. **Needs a splice.** |
| Bus 4: J3 → J4 | 75 mm | Straight channel behind both servos, socket to socket. |
| 12 V tap: J4 → LM2596 | 49 mm | J4 spare socket, up into the gap, one fold, out the second side outlet to the LM2596 input. **Cut and insulate the data wire.** |
| Head lead | about 100 mm | 3 wires (5 V, GND, roll signal) from the wrist through the bracket web slot and the kidney slot in the head floor. Unplug it to run the head alone. |

Joint loops checked over their full range: J1 ±90° (tightest bend 5 mm), J2 −90…80° (7 mm), J3 20…155° (5 mm).

## Rules

- **Splices** (J2 → J3): keep the pin order straight (pin 1 to pin 1), mark and tape it, keep it out of the channels.
- Shrink an 8 mm heat-shrink cuff where each loop leaves its anchor.
- Zip-tie the J1 twist loop at the tie point in the base.
- Covers that won't sit flat almost always mean a wire is out of its channel.
- First power-up: covers off, torque limit on, sweep each joint slowly and watch every loop. None should kink, rub a screw head or pull tight.

## Head wiring

The screen wiring and XIAO pin map are not fixed yet (no head firmware). When you decide them, add a pin table here. Things already decided:

- Screen: 2.0" IPS TFT, 240 × 320, SPI (GMT020-02), 7-pin header. No touch.
- XIAO ESP32S3 with pre-soldered pins.
- Ear servo and roll servo signals both come from the XIAO.
