# Working on Bunny Arm

## Ground rules

- `main` always holds the current, printable version (now Vb11). Don't push half-finished parts to `main`.
- Work on a branch, open a pull request, and ask for a review before merging.
- One change per pull request: a part fix, a doc fix, a new script.
- Ask before buying new hardware. The design reuses what's in [docs/bom.md](docs/bom.md).

## Branches

| Prefix | For |
|---|---|
| `hw/` | printed parts (e.g. `hw/forearm-v2`) |
| `sw/` | laptop code (e.g. `sw/person-follow`) |
| `fw/` | head firmware (e.g. `fw/head-screen`) |
| `docs/` | documentation only |

## Changing a printed part

1. Bump the version in the file name (`12_wrist_bracket_v2.stl` → `12_wrist_bracket_v3.stl`) and delete the old one in the same pull request. Git keeps the history.
2. Keep it turned for the bed, as all other STLs are.
3. Check it still fits its mating parts and slice it (no gaps, no loose islands, plate under 200 g).
4. Update `hardware/parts.csv`, [docs/printing.md](docs/printing.md) and a line in [CHANGELOG.md](CHANGELOG.md).
5. Add a picture to `docs/images/` if the change is visible.
6. If you changed geometry, the 3D viewer (`hardware/viewer/vb11.html`) is now out of date: say so in the pull request.

## Changing code

- Python 3, standard library plus what's in `software/requirements.txt`.
- Test with `python software/arm_doctor.py --demo` when you don't have the arm.
- Keep the safety checks: torque limit, clamp to the safe range, refuse big jumps, slow speed. See [docs/software.md](docs/software.md).
- Never commit `.venv/`, COM-port logs or personal recordings you don't want shared.

## Issues

Use issues for bugs, print failures (add a photo), and ideas. The open list is in [docs/known-issues.md](docs/known-issues.md).
