@echo off
setlocal
title Clean Mic
cd /d "%~dp0"
set "OUT=%~dp0CleanMic-Setup.exe"
for %%P in (1 2 3) do if not exist "CleanMic-Setup.part%%P" goto missing
echo Putting the installer together. This takes a few seconds...
copy /b /y "CleanMic-Setup.part1"+"CleanMic-Setup.part2"+"CleanMic-Setup.part3" "%OUT%" >nul
set "SIZE=0"
for %%F in ("%OUT%") do set "SIZE=%%~zF"
if not "%SIZE%"=="282441416" goto damaged
echo Starting setup...
start "" "%OUT%"
exit /b 0

:missing
echo.
echo Some files are missing. Right-click the ZIP you downloaded, choose "Extract All",
echo then open "Install Clean Mic" in the extracted folder.
echo.
pause
exit /b 1

:damaged
echo.
echo The installer is incomplete. Check that you have 1 GB of free space, then download the ZIP again.
echo.
pause
exit /b 1
