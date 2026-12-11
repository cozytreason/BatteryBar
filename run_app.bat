@echo off
REM Run the BatteryBar desktop app from source (no build needed).
REM   run_app.bat          real devices
REM   run_app.bat --demo   three simulated devices, to try the look
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist .venv\Scripts\python.exe (
  echo First run: setting up a private Python environment in .venv ...
  %PY% -m venv .venv || goto :fail
)
.venv\Scripts\python -c "import PySide6" 2>nul || (
  echo Installing the app's window toolkit ^(one time, about 1 minute^) ...
  .venv\Scripts\python -m pip install --quiet --upgrade pip
  .venv\Scripts\python -m pip install --quiet -r requirements-app.txt || goto :fail
)
set PYTHONPATH=%~dp0src
start "" .venv\Scripts\pythonw -m batterybar.gui %*
goto :eof
:fail
echo.
echo Setup failed. Make sure Python 3.10+ is installed from python.org ^(tick "Add to PATH"^).
pause
