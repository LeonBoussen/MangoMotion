@echo off
rem Opens the camera studio in the browser: record with phones and USB cameras, no Unreal needed.
rem   start_studio.bat            recordings go to MocapStudio\Takes
rem   start_studio.bat D:\takes   recordings go to that folder
setlocal
set "ROOT=%~dp0"
set "TAKES=%~1"
if not defined TAKES set "TAKES=%ROOT%MocapStudio\Takes"
set "TRACKER=%ROOT%Plugins\MangoMotion\Content\Python\Tracker"
set "PY="
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%TRACKER%\find_home.ps1"`) do set "PY=%%P"
if not defined PY (
  echo The tracker is not installed yet. Double-click setup.bat first.
  goto :fail
)
if not exist "%TAKES%" mkdir "%TAKES%"
echo Camera studio. Recordings go to "%TAKES%"
echo Phones on the same network can join after you ran tools\allow_phones.bat once.
echo If Windows Firewall asks a question about Python: do not press Cancel, that blocks phones for good.
echo Close this window, or press Ctrl+C, to stop. Wait until all uploads are done.
echo.
cd /d "%TRACKER%"
"%PY%" -B -m mangomotion studio --takes-dir "%TAKES%" --open %2 %3 %4 %5 %6 %7 %8 %9 >nul
if not errorlevel 1 exit /b 0
echo.
echo The studio stopped with an error, see above. For a check of this PC run:
echo   cd /d "%TRACKER%"
echo   "%PY%" -B -m mangomotion doctor
:fail
if not defined MANGOMOTION_NO_PAUSE pause
exit /b 1
