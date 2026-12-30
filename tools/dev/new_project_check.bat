@echo off
setlocal
rem Does the packaged plugin work in a new, empty Blueprint-only project? Prints PASS or FAIL. Takes some minutes.
rem   tools\dev\new_project_check.bat [dist\MangoMotion-0.1-UE5.8.zip]     without a name: the newest one in dist
set "PY="
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\..\Plugins\MangoMotion\Content\Python\Tracker\find_home.ps1"`) do set "PY=%%P"
if not defined PY echo Run setup.bat first.& exit /b 1
"%PY%" -B "%~dp0new_project_check.py" %*
