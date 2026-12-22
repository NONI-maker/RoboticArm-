#!/bin/bash
# Arm Doctor on a Mac: double-click this file. The first run creates .venv and installs requirements.txt,
# then Arm Doctor opens at http://127.0.0.1:8765 (Follow page: http://127.0.0.1:8765/follow/).
# Keep the Terminal window open while you use it; close it (or Ctrl+C) to stop.
cd "$(dirname "$0")" || exit 1
if [ ! -x ".venv/bin/python" ]; then
  echo "Setting up Python the first time..."
  python3 -m venv .venv || { echo "Couldn't find python3."; read -n1; exit 1; }
  ".venv/bin/python" -m pip install -r requirements.txt || { echo "Install failed (no internet?)."; read -n1; exit 1; }
fi
while true; do   # Restart and Update in Arm Doctor exit with 3: start it again
".venv/bin/python" -c "import bleak" 2>/dev/null || ".venv/bin/python" -m pip install bleak   # Bluetooth for the head, once
".venv/bin/python" -c "import webview" 2>/dev/null || ".venv/bin/python" -m pip install pywebview   # Arm Doctor in its own window, once
echo "Serial ports on this Mac:"
".venv/bin/python" -m serial.tools.list_ports -v
echo
ARM_DOCTOR_LOOP=1 ".venv/bin/python" -u arm_doctor.py "$@"
[ $? -eq 3 ] || break
done
