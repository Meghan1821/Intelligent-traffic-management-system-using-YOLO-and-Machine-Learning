@echo off
rem Double-click to open the traffic control panel.
rem The first run on a new computer installs what the project needs.
title AI Traffic Control
pushd "%~dp0"
set "PY=.venv\Scripts\python.exe"

if exist "%PY%" goto check
echo Setting up the project. This happens only once and can take several minutes.
py -3 -m venv .venv 2>nul || python -m venv .venv
if not exist "%PY%" goto nopython

:check
"%PY%" -c "import sys, importlib.util as u; sys.exit(not all(map(u.find_spec, ['cv2', 'PIL', 'numpy', 'customtkinter', 'ultralytics'])))"
if not errorlevel 1 goto run
echo Installing the required packages. Please keep this window open.
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 goto failed

:run
echo Opening AI Traffic Control. Keep this window open while you use it.
"%PY%" traffic_simulation_GUI.py %*
if errorlevel 1 goto failed
popd
exit /b 0

:nopython
echo.
echo Python was not found. Install Python 3.9 or newer from https://www.python.org/downloads/
echo and then double-click this file again.
pause
popd
exit /b 1

:failed
echo.
echo Something went wrong. The message above says what happened.
pause
popd
exit /b 1
