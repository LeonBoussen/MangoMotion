@echo off
setlocal
rem Mango Motion for developers, and for people without Unreal. No admin rights needed. Safe to run again.
rem Installs the tracker in .runtime in this folder, or repairs the one that this PC already has.
rem   setup.bat          the tracker
rem   setup.bat gpu      also the optional NVIDIA extras (about 3 GB)
rem   setup.bat build    also the C++ compiler (about 2 GB) and the compiled Unreal plugin; needed after a git clone
set "TRACKER=%~dp0Plugins\MangoMotion\Content\Python\Tracker"
set "GPU="
set "BUILD="
set "RESULT=1"
:next
if "%~1"=="" goto :go
if /i "%~1"=="gpu" set "GPU=-Gpu"& shift & goto :next
if /i "%~1"=="build" set "BUILD=1"& shift & goto :next
echo Unknown option: %1. Use setup.bat, setup.bat gpu or setup.bat build.
goto :end
:go
if not exist "%TRACKER%\setup.ps1" echo This folder is incomplete. Unpack the whole zip first, then run setup.bat from the unpacked folder.& goto :end
set HOMEDIR=-Dir "%~dp0.runtime"
if defined MANGOMOTION_HOME set "HOMEDIR="
if exist "%LOCALAPPDATA%\MangoMotion\install.json" set "HOMEDIR="
powershell -NoProfile -ExecutionPolicy Bypass -File "%TRACKER%\setup.ps1" %HOMEDIR% %GPU%
set "RESULT=%ERRORLEVEL%"
if not defined BUILD goto :end
if not "%RESULT%"=="0" if not "%RESULT%"=="2" goto :end
set "PY="
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%TRACKER%\find_home.ps1"`) do set "PY=%%P"
if not defined PY echo The tracker's Python was not found.& set "RESULT=1"& goto :end
echo.
echo C++ compiler for the Unreal plugin (about 2 GB, can take 15 minutes)
"%PY%" -B "%~dp0tools\fetch_toolchain.py"
if errorlevel 1 echo The compiler could not be installed. Look at the lines above and run setup.bat build again.& set "RESULT=1"& goto :end
echo.
echo Compiling the Unreal plugin (a few minutes)
call "%~dp0tools\build.bat"
if errorlevel 1 echo The plugin could not be compiled. Is Unreal Engine 5.8 installed, and is the Unreal editor closed? Then run setup.bat build again.& set "RESULT=1"& goto :end
echo.
echo Ready. start_editor.bat opens the test project.
:end
if not defined MANGOMOTION_NO_PAUSE pause
exit /b %RESULT%
