# Bill of materials (Vb11)

Everything you need besides the printed parts. Printed parts are in [printing.md](printing.md) and [`hardware/parts.csv`](../hardware/parts.csv).

Model totals: printed parts about **317 g** (at 0.5 g per cm³), hardware about **427 g**.


## Motion

| Qty | Item | Spec | Where it goes |
|---:|---|---|---|
| 4 | Feetech STS3215 C018 bus servo (12 V, 1:345) | 45.2 × 24.7 × 35 mm (same case as C001), about 55 g, 30 kg·cm stall / 2.7 A at 12 V, 4–14 V | J1 base yaw, J2 shoulder, J3 elbow, J4 wrist pitch |
| 2 | MG90S micro servo (metal gear) | 22.8 × 12.2 × 22.5 mm, 13.4 g, 5 V | J5 wrist roll (hangs under the wrist web) and the head ears; both driven by the XIAO |
| 2 | MG90S horns | come with the servo | Double-arm horn on the driven jaw, round Ø20 horn under the head (J5) |
| 4 | STS3215 horn disc, 25T | ships with the servo; Ø20, four holes on a 9.9 mm square | One per servo; the next link bolts to it with 4 × M3×6 (servo bag) |
| 3 | STS3215 passive horn (rear idler shaft) | the second horn in the servo box; Ø20 | J2, J3, J4 back shafts: plate B, the forearm and the wrist bracket screw to it with 4 × M3×6 |

## Bearings

| Qty | Item | Spec | Where it goes |
|---:|---|---|---|
| 1 | 6808-2RS bearing | 40 × 52 × 7 | Turntable |
| 1 | 625ZZ bearing | 5 × 16 × 5 | Gripper idler jaw: held by a printed sleeve on an M3×12 (no M5 bolt) |

## Fasteners

| Qty | Item | Spec | Where it goes |
|---:|---|---|---|
| 2 | M2×4 cap screw | ISO 4762 socket head | horn screw (J5) ×2 |
| 4 | M2×5 cap screw | ISO 4762 socket head | servo ear screw ×2, horn screw ×2 |
| 2 | M2×6 cap screw | ISO 4762 socket head | servo ear screw (self-tapping) ×2 |
| 24 | M3×12 cap screw | ISO 4762 socket head | lid screw ×5 (from the top, into inserts), J1 cover ×4, hub → platter ×3, yoke-cover screw ×4, case screw ×7, gripper idler ×1 |
| 8 | M3 heat-set threaded insert (HANGLIFE M3×5×4, pack of 100) | brass, OD 5.0 mm, length 4.0 mm; printed hole Ø4.0 with a 0.4 mm lead-in; press in with a soldering iron at about 220 °C | Lid posts in the base ×5 (lid screws), platter underside ×3 (hub screws); spares for later insert holes |
| 1 | Servo-kit screws | each STS3215 ships with M3×6 horn screws, the M3 horn-centre screw and M2×6 self-tapping case screws | Every horn joint uses the M3×6 from the servo bags: J1 horn → platter ×4, plates A/B and wrist bracket → horns ×24; one centre screw per horn; head: 4 × M2×6 self-tappers through the 2 screen clamp bars into the posts, 4 × M2×6 from the sides to close the head; head v3: + 1 × M2×6 XIAO bar, 2 × M2×6 ear-servo strap, 2 × M2×6 roll-servo strap |

## Electronics

| Qty | Item | Spec | Where it goes |
|---:|---|---|---|
| 1 | Waveshare Bus Servo Adapter (A) | 42 × 33 mm, USB-C to the PC, DC input | Sits in the base pod on 4 posts, 4 × M2×6 (older v8 base: glue-in clamp kit). USB-C, DC jack and terminal at the back. Jumpers on B |
| 1 | 12 V 5 A power supply, 5.5 × 2.1 mm plug, centre + | any 12 V brick of 3 A or more, centre positive (we use a SANSUN 12 V 5 A) | Into the adapter DC jack; the whole arm runs from it |
| 1 | 2.0in IPS TFT display, 240 × 320, SPI (GMT020-02) | board 62 × 38 mm, glass 49.7 × 37.2 mm, 7-pin 2.54 mm header | Face. Glass in the pocket behind the head-front window, held by 2 printed clamp bars (4 × M2×6) |
| 1 | XIAO ESP32S3 | 21 × 17.8 mm | Head: screen, ears and wrist roll. The laptop tells it what to do over Wi-Fi; USB only for flashing |
| 1 | 5 V buck module | LM2596, 43 × 21 mm, set to 5.0 V before mounting | Forearm outer side: clicks onto 2 pins and 2 snap hooks, vented cover with 2 × M3×6. 5 V for the roll servo and the head |
| 1 | USB-C cable, slim plug | plug body ≤ 12 × 7 mm; the 13 × 7.5 window lines up with the adapter port | Adapter to the PC, plugged straight through the base wall |

## Cables

| Qty | Item | Spec | Where it goes |
|---:|---|---|---|
| 4 | 3-pin bus servo cable (5264 plugs both ends) | one ships with each servo; lengths below include 20 mm spare | Flat, plug to plug: adapter→J1 152 mm, J1→J2 247, J2→J3 438, J3→J4 75 mm. J2→J3 needs a splice: keep the pin order straight (pin 1 to pin 1), mark and tape it, keep it out of the channels |
| 1 | Power tap, 2 wires | 49 mm, 5264 plug on one end, data wire cut and insulated | J4 spare port → LM2596 on the forearm (12 V) |
| 1 | Head lead, 3 wires + 3-pin plug | about 100 mm | 5 V, GND and the roll-servo signal from the wrist up into the head. Unplug it to run the head on its own |
| 1 | Heat-shrink tube 3:1, Ø4 | 150 mm, black | 8 mm strain-relief cuffs at the ends of the five joint loops |
| 4 | Zip tie 2.5 × 100 mm | nylon | Tie point in the base where the J1 twist loop starts; spares |

## Other

| Qty | Item | Spec | Where it goes |
|---:|---|---|---|
| 4 | Rubber feet, Ø16 | stick-on, sit in 1.2 mm recesses | Base underside |
| 4 | Filament | PLA (black base, white, light grey), TPU 95A for the 2 tip pads | about 500 g printed including supports |

## Tools

- Soldering iron at about 220 °C (heat-set inserts, screen and power wires)
- 2.0 and 2.5 mm hex keys, a thin screwdriver (the J1 horn screws go down narrow wells)
- Multimeter (set the LM2596 to 5.0 V **before** connecting anything to it)
- Windows laptop with Python 3 (servo setup and control)

## Notes

- Don't mix 7.4 V and 12 V STS3215 servos on one bus. All four arm servos are the 12 V C018.
- Every STS3215 ships as ID 1. Set IDs 1–4 one servo at a time before assembly ([software.md](software.md)).
- The bus only answers with the 12 V supply plugged into the adapter, even if USB is connected.
- The head uses the 2.0in screen. The 2.8in Waveshare head (A) is kept in `hardware/stl/head_option_A_2.8in/` but isn't used.
