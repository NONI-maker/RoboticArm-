# Design notes (Vb11)

How the arm is put together and why. Read this before changing a part.

## Layout

- **Base:** a black tub (D-shaped plinth centred on J1) holds the J1 servo in a closed pocket under a screwed cover, the bus adapter on 4 posts in the back pod, and the cable channels. USB-C, DC jack and terminal open through the back wall.
- **Turntable:** a 6808-2RS bearing sits in the lid. The platter and the J2 yoke are one printed part. A hub comes up through the bearing from below and screws into 3 inserts in the platter. A thin shim ring (0.4–1.0 mm) on the bearing's inner ring sets the gap between the platter and the lid. The J1 horn screws to the platter through 4 wells.
- **Shoulder, elbow, wrist pitch:** each joint is held on **both sides** of its servo, like the SO-101: plate A screws to the servo horn, plate B screws to the second (passive) horn on the servo's rear idler shaft. No extra bearings or bolts, and both sides can't go out of line.
- **Forearm:** two halves with J3 and J4 at each end, closed with 7 × M3×12. The LM2596 rides on the outer side under a vented cover.
- **Wrist bracket:** carries the J5 roll MG90S, seated on 1.05 mm pads and held by a printed strap.
- **Head:** 2.0in screen, XIAO and ear servo in a 69 × 54 mm shell; see [head.md](head.md).

Servos are held by snug pockets (0.15–0.2 mm clearance per side), a seat wall round the horn and a cover on the rear face. Their own mounting holes are not used.

## Kinematics

| | |
|---|---|
| J2 axis | 24 mm forward of J1, about 112 mm up |
| Upper arm (J2 → J3) | 110 mm |
| Forearm (J3 → J4) | 100 mm |
| J4 → J5 roll | 55 mm |

## Static torque

From the model (printed parts at 0.5 g per cm³, 55 g per STS3215, 13.4 g per MG90S). STS3215 C018 stall is 30 kg·cm at 12 V.

| Pose | J2 shoulder | J3 elbow | J4 wrist |
|---|---:|---:|---:|
| Arm out, level | 6.85 kg·cm (23%) | 3.19 | 0.98 |
| Arm out, head forward | 6.20 | 2.54 | 0.33 |
| Ready | 3.86 (13%) | 3.21 | 0.98 |
| Reach | 6.27 | 3.22 | 0.99 |

Arm straight out is a pose to pass through, not to park in.

## What was checked in the model

- **Fit:** all printed parts are boolean solids. At the zero pose nothing printed overlaps except intended contacts (screws in plastic, plugs in sockets).
- **Motion:** 13 named poses, the same poses at every 15° of base yaw, the moves between them and the emote extremes all pass a solid-intersection test with nothing below the desk.
- **Cables:** every run is modelled as a solid tube and tested against every part at 273 poses.
- **STS3215 shape:** taken from Feetech's official CAD, including the raised label plate and the rear block with pins; every pocket has recesses for them.
- **Head:** checked against the real MG90S and XIAO ESP32S3 CAD.

## Base v10 (current)

The first base print cracked at the corners, had loose joins and the J1 pocket wall broke. Base v10 fixed those **without changing any outer dimension, screw or fit**:

- Every part is one solid body with walls at least 0.44 mm; hairline gaps that slicers turn into cracks were closed.
- Clamp corners are a rib grid (solid beams, not infill), so a table clamp doesn't crush them.
- The J1 pocket is unchanged except the marked end wall, which is now welded to the tub and braced with gussets.
- D plinth centred on J1.
- Lid inner ring fully joined to the lid.
- USB-C opening raised to line up with the adapter port.
- Insert holes Ø4.0 mm with a 0.4 mm lead-in (were too big).
- Checked after the fix: no fit got worse, the USB plug path is clear, outer sizes unchanged, slices clean.

![Base v10 changes](images/base_v10_changes.png)

## Rules for changing parts

- **J1 pocket:** don't change it. It fits.
- Keep every printed plate under 200 g, and parts as light as they can be.
- No new hardware to buy unless it's discussed first. Reuse what's in [bom.md](bom.md).
- Think about layer lines: print parts so the load runs along the layers (see the wrist bracket).
- After any change, re-check fits against the mating parts and slice it to look for gaps and loose islands.
- Bump the part's version in its file name and add a line to [CHANGELOG.md](../CHANGELOG.md).
