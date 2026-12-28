@echo off
rem One command per participant. The first run also installs the Python tools.
setlocal
cd /d "%~dp0"
set "PY=.venv-eeg\Scripts\python.exe"
set "CHECK=import pylsl, websockets, openpyxl, pyxdf, numpy, scipy.signal, matplotlib.pyplot, mne, PyQt5.QtWidgets"

if not exist "%PY%" (
  echo [setup] first run: creating the Python environment...
  py -3 -m venv .venv-eeg 2>nul || python -m venv .venv-eeg
)
if not exist "%PY%" (
  echo [setup] Python 3 is missing. Install it from https://www.python.org/downloads/ and run this again.
  exit /b 1
)
"%PY%" -c "%CHECK%" >nul 2>nul
if errorlevel 1 (
  echo [setup] installing Python packages, this needs internet...
  "%PY%" -m pip install -r scripts\requirements-eeg.txt
  if errorlevel 1 exit /b 1
  rem Same check again but loud, so a blocked or broken package shows its real error.
  "%PY%" -c "%CHECK%" || exit /b 1
)
"%PY%" scripts\run_experiment.py %*
