@echo off
rem Opens the Mango Motion test project in Unreal Engine 5.8, wherever this folder and Unreal are.
setlocal
set "ROOT=%~dp0"
set "PROJECT=%ROOT%MocapStudio\MocapStudio.uproject"
set "UE="
for /f "usebackq delims=" %%E in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%tools\find_unreal.ps1"`) do set "UE=%%E"
if not defined UE (
  echo Unreal Engine 5.8 was not found.
  echo Install version 5.8 with the Epic Games Launcher ^(Unreal Engine ^> Library^), then try again.
  echo If it is in an unusual folder, set the environment variable MANGOMOTION_UE to that folder.
  goto :fail
)
if not exist "%PROJECT%" (
  echo The project file is missing: "%PROJECT%"
  echo Download the whole folder, not only this file.
  goto :fail
)
if not exist "%ROOT%MocapStudio\Binaries\Win64\UnrealEditor-MangoMotion.dll" if not exist "%ROOT%Plugins\MangoMotion\Binaries\Win64\UnrealEditor-MangoMotion.dll" (
  echo The compiled plugin is missing. Run: setup.bat build
  goto :fail
)
set "TRACKER=%ROOT%Plugins\MangoMotion\Content\Python\Tracker"
set "PY="
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%TRACKER%\find_home.ps1"`) do set "PY=%%P"
if not defined PY echo Note: set up the tracker before you track a video, in the Mango Motion panel or with setup.bat.
if exist "%ROOT%toolchain\AutoSDK" set "UE_SDKS_ROOT=%ROOT%toolchain\AutoSDK"
if not exist "%ROOT%MocapStudio\Content" mkdir "%ROOT%MocapStudio\Content"
set "UE-LocalDataCachePath=%ROOT%_ddc"
if defined MANGOMOTION_DRY_RUN (
  echo "%UE%\Engine\Binaries\Win64\UnrealEditor.exe" "%PROJECT%" %*
  exit /b 0
)
start "" "%UE%\Engine\Binaries\Win64\UnrealEditor.exe" "%PROJECT%" %*
exit /b 0
:fail
if not defined MANGOMOTION_NO_PAUSE pause
exit /b 1
