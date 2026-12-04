# Codex: servo health check before final assembly

The servos were forced by hand while torque was on. Check that all 4 are healthy before I close everything up. You run the commands; I do the hands-on part. One step at a time: after each command, tell me in one short line what you saw and what to do, then wait for my "done" or "ok". Never run two moving steps without my reply in between.

## Setup
- Folder: this one (with `desk_arm_bus.py` and `.venv`). Python: `.\.venv\Scripts\python.exe`
- Port: COM3. If it fails, find it with `.\.venv\Scripts\python.exe -m serial.tools.list_ports -v`
- Run like: `.\.venv\Scripts\python.exe desk_arm_bus.py COM3 status`
- Allowed: `scan`, `status`, `limit 40`, `torque off`, `center N`, `move N POS` (only 1900, 2048, 2200)
- **Never run** `read`, `setid`, `sweep`, `record`, `play` or `desk_arm_setup.py`.
- Before anything that moves, name the joint and tell me to keep hands clear.

## Stop and tell me if
- a servo doesn't answer, or any output says `servo error` (write the exact text down for me)
- voltage under 11 V, or temperature over 45 C
- a move prints `timed out waiting`
- a position after a move is more than 15 off the target

## Steps
1. **Power cycle first.** Ask me to unplug the 12 V for 5 seconds and plug it back in (this clears any overload lock). Wait for "done".
2. `scan`: expect `[1, 2, 3, 4]`.
3. `status`: report a table of J1–J4: position, volts, temperature, load. All should be about 12 V and room temperature.
4. `limit 40`, then `torque off`.
5. **Hand check.** Ask me to turn each joint slowly by hand through its range, one at a time, and tell you for each: smooth / notchy / grinding / clicking. Wait for my answer for all 4.
6. **Move check, one joint at a time, J4 first, then J3, J2, J1.** For each joint N:
   - `move N 1900`, wait for my "ok"
   - `move N 2200`, wait for my "ok"
   - `center N`, then `status`: N must read 2048 ± 15
   - ask me: "moved smoothly, no noise?" and wait
7. `status` once more: compare temperatures with step 3. More than 10 C hotter on one joint is a warning.
8. `torque off`.

## Report
End with one short table: joint | answers | volts | temp start → end | hand check | moves | verdict (OK / WATCH / REPLACE).
- **REPLACE** if it grinds, clicks, misses its target, or shows a servo error after the power cycle.
- **WATCH** if it's notchy but moves fine. The spare (ID 5) can replace any bad joint later.
