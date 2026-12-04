@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Setting up Python the first time...
  python -m venv .venv || py -m venv .venv
  ".venv\Scripts\python.exe" -m pip install feetech-servo-sdk pyserial
)
".venv\Scripts\python.exe" arm_doctor.py %*
pause
