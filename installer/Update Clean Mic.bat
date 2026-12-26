@echo off
setlocal
title Clean Mic update
cd /d "%~dp0"
set "APP=%LOCALAPPDATA%\Programs\Clean Mic"
set "DATA=%LOCALAPPDATA%\CleanMic"
set "REPORT=%USERPROFILE%\Clean Mic report.txt"
if not exist "files\app\clean_mic\ui.py" goto extract
if not exist "%APP%\CleanMic.exe" goto notinstalled

echo Looking for the record Windows kept of the crash...
echo Clean Mic report> "%REPORT%"
powershell -NoProfile -Command "$o=@(); $o+=(Get-CimInstance Win32_OperatingSystem | ForEach-Object { $_.Caption+' '+$_.Version }); $o+=(Get-CimInstance Win32_Processor | ForEach-Object { $_.Name }); $e=@(Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000,1001,1002,1005,1026; StartTime=(Get-Date).AddDays(-14)} -ErrorAction SilentlyContinue | Where-Object { $_.Message -match 'CleanMic' } | Select-Object -First 6); foreach ($x in $e) { $o+=('--- '+$x.TimeCreated.ToString()+' '+$x.ProviderName); $o+=$x.Message }; if ($e.Count -eq 0) { $o+='Windows has no crash record for Clean Mic.' }; foreach ($f in 'activity.previous.log','activity.log','error.log') { $p=Join-Path $env:DATA $f; if (Test-Path $p) { $o+=('=== '+$f); $o+=Get-Content $p } }; $o -replace [regex]::Escape($env:USERNAME),'USER'" >> "%REPORT%" 2>&1

:close
tasklist /fi "imagename eq CleanMic.exe" 2>nul | find /i "CleanMic.exe" >nul
if errorlevel 1 goto copy
echo.
echo Clean Mic is open. Close it, then press a key here.
pause >nul
goto close

:copy
echo Updating...
del /q "%APP%\site\shiboken6\msvcp140*.dll" "%APP%\site\shiboken6\vcruntime140*.dll" 2>nul
xcopy "files" "%APP%" /e /y /q >nul
if errorlevel 1 goto failed
echo.
echo Clean Mic is updated. Your learned voice is kept.
echo A report was saved and will open now. Please copy its text into the chat.
start "" "%APP%\CleanMic.exe"
start "" notepad "%REPORT%"
exit /b 0

:extract
echo Right-click the ZIP you downloaded, choose "Extract All", then run this from the extracted folder.
pause
exit /b 1

:notinstalled
echo Clean Mic isn't installed on this computer. Run its installer first.
pause
exit /b 1

:failed
echo The update couldn't be copied. Restart Windows and run this again.
pause
exit /b 1
