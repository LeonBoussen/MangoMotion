@echo off
rem Installs everything the VidMocap tracker needs, inside this folder. No admin rights needed. Safe to run again.
rem   setup.bat          normal install
rem   setup.bat gpu      also the optional NVIDIA extras (about 3 GB)
rem   setup.bat build    also downloads the C++ compiler (about 2 GB) and compiles the Unreal plugin; needed after a git clone
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\setup.ps1" %*
set "RESULT=%ERRORLEVEL%"
if not defined VIDMOCAP_NO_PAUSE pause
exit /b %RESULT%
