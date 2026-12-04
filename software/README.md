# Laptop software

- `ARM_DOCTOR.bat`: double-click on Windows. First run creates `.venv` and installs `requirements.txt`, then opens Arm Doctor at http://127.0.0.1:8765.
- `ARM_DOCTOR.command`: the same for a Mac.
- `arm_doctor.py`: the web app (Build, Check, Move, and the Follow page). `--demo` runs it with fake servos.
- `follow/`: the Follow page (http://127.0.0.1:8765/follow/): the laptop webcam drives the arm: face following, hand signs, follow my hand (IK) and drag the arm. `follow/TrackEyes/` is optional firmware for eyes on a LilyGO T-Display-S3.
- `follow_settings.json`: which way each joint turns, for the Follow page (set with its direction check and Flip buttons).
- `desk_arm_bus.py`: command-line tool (`scan`, `status`, `limit`, `center`, `move`, `torque`, `sweep`, `record`, `play`).
- `desk_arm_setup.py`: older interactive setup script.
- `desk_arm_calibration.json`: safe ranges per joint (J1 needs a re-sweep).
- `recordings/`: recorded moves, 20 Hz CSV in servo steps.
- `app_img/`: pictures for the Build tab.
- `agent_prompts/`: prompts for bench sessions with a coding agent.

Arm Doctor reads `../hardware/stl/` and `../hardware/viewer/vb11.html`, so keep this folder inside the repo.

Full guide: [docs/software.md](../docs/software.md).
