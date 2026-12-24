@echo off
setlocal
cd /d "%~dp0"
title Clean Mic setup
echo.
echo   Clean Mic setup
echo.

set PY=
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1 && set PY=py -3
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1 && set PY=python
if not defined PY (
  echo   Python 3.11 or newer is needed. Installing it now...
  winget install --id Python.Python.3.12 -e --accept-source-agreements --accept-package-agreements
  echo.
  echo   When Python has finished installing, close this window and run setup.bat again.
  pause
  exit /b 1
)

echo   [1/3] Installing the parts Clean Mic needs...
if not exist .venv %PY% -m venv .venv || goto failed
.venv\Scripts\python -m pip install --quiet --disable-pip-version-check -r requirements.txt || goto failed

echo   [2/3] Getting the speech models...
.venv\Scripts\python -m clean_mic.models || goto failed

echo   [3/3] Checking that everything starts...
.venv\Scripts\python -c "import clean_mic.ui"
if errorlevel 1 (
  echo.
  echo   If the message above mentions a DLL, install the "Microsoft Visual C++ Redistributable, x64" from
  echo   https://aka.ms/vs/17/release/vc_redist.x64.exe and run setup.bat again.
  goto failed
)

echo.
echo   Ready. Double-click start.bat to open Clean Mic.
pause
exit /b 0

:failed
echo.
echo   Setup did not finish. The message above says why.
pause
exit /b 1
