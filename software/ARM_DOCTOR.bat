@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Setting up Python the first time...
  python -m venv .venv || py -m venv .venv
  ".venv\Scripts\python.exe" -m pip install feetech-servo-sdk pyserial
)
rem Restart and Update in Arm Doctor come back here (exit code 3) and start it again.
:start
rem bleak = Bluetooth from Python (Arm Doctor holds the head). pywebview = Arm Doctor in its own window. Each installed once.
".venv\Scripts\python.exe" -c "import bleak" 2>nul || ".venv\Scripts\python.exe" -m pip install bleak
".venv\Scripts\python.exe" -c "import webview" 2>nul || ".venv\Scripts\python.exe" -m pip install pywebview
set ARM_DOCTOR_LOOP=1
".venv\Scripts\python.exe" arm_doctor.py %*
if %errorlevel%==3 goto start
pause
