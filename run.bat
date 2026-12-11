@echo off
REM BatteryBar console preview launcher. Creates a local .venv on first run.
REM Usage:  run.bat            live view
REM         run.bat once       one scan
REM         run.bat diag       diagnostics report
REM         run.bat --mock     simulated mice (no hardware touched)
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist .venv\Scripts\python.exe (
  echo First run: setting up a private Python environment in .venv ...
  %PY% -m venv .venv || goto :fail
  .venv\Scripts\python -m pip install --quiet --upgrade pip
  .venv\Scripts\python -m pip install --quiet -r requirements.txt || goto :fail
)
set PYTHONPATH=%~dp0src
.venv\Scripts\python -m batterybar %*
goto :eof
:fail
echo.
echo Setup failed. Make sure Python 3.10+ is installed from python.org ^(tick "Add to PATH"^).
pause
