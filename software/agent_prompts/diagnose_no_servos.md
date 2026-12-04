# Codex: why don't the servos answer?

Diagnose why no servos answer. **Do NOT move any servo.** One step at a time: after each step tell me in one short line what you found and what I should do, then wait for my "done".

## Context
- Feetech STS3215 12 V bus servos, IDs 1–4, chained adapter → J1 → J2 → J3 → J4.
- Waveshare Bus Servo Adapter (A), CH343 USB chip. Jumpers should be on **B**.
- This folder has `desk_arm_bus.py` and `.venv`. Python: `.\.venv\Scripts\python.exe`
- It all worked earlier today. Since then I took the base apart and switched to a new 12 V 5 A supply (centre positive). `scan` now says "No servos found".

## Steps
1. **Port.** Run `.\.venv\Scripts\python.exe -m serial.tools.list_ports -v`. Tell me which COM port is the CH343. Use it as PORT from now on. If no CH343 is listed, tell me to try another USB port or cable and stop.
2. **Scan.** `.\.venv\Scripts\python.exe desk_arm_bus.py PORT scan`
3. **Wide scan.** If none found: write and run a small **read-only** script (ping only, no writes, finishes on its own) that tries baud rates 1000000, 500000 and 115200, IDs 0–253, and prints any ID that answers.
4. **Hardware checks.** If still none, ask me these one at a time and re-run the scan after each:
   - a. Is there a light on the adapter with 12 V plugged in?
   - b. Are both jumper caps on **B**?
   - c. Unplug 12 V, reseat the adapter-to-J1 cable at both ends, plug 12 V back in.
   - d. Swap back to the old 12 V 2 A supply.
   - e. Unplug the chain at J1 and connect **only one servo** straight to the adapter. Scan. Then try each of the 4 servos alone, one at a time.
5. **Verdict.** One line: supply / adapter / cable / one servo pulling the bus down / jumpers / port. If step 4e found one servo that answers alone and the chain doesn't, name the cable or servo just after it as the suspect.

## Never run
`setid`, `read`, `record` without SECONDS, `sweep`, `play`, `move`, `center`, or `desk_arm_setup.py`.
