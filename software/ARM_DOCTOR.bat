@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Setting up Python the first time...
  python -m venv .venv || py -m venv .venv
  ".venv\Scripts\python.exe" -m pip install feetech-servo-sdk pyserial bleak
)
rem bleak = Bluetooth from Python: Arm Doctor holds the head's link. Installed once if this .venv is older than it.
".venv\Scripts\python.exe" -c "import bleak" 2>nul || ".venv\Scripts\python.exe" -m pip install bleak
".venv\Scripts\python.exe" arm_doctor.py %*
pause
