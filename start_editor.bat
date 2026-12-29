@echo off
rem Opens the VidMocap project in Unreal Engine 5.8, wherever this folder and Unreal are.
setlocal
set "ROOT=%~dp0"
set "PROJECT=%ROOT%MocapStudio\MocapStudio.uproject"
set "UE="
for /f "usebackq delims=" %%E in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%tools\find_unreal.ps1"`) do set "UE=%%E"
if not defined UE (
  echo Unreal Engine 5.8 was not found.
  echo Install version 5.8 with the Epic Games Launcher ^(Unreal Engine ^> Library^), then try again.
  echo If it is in an unusual folder, set the environment variable VIDMOCAP_UE to that folder.
  goto :fail
)
if not exist "%PROJECT%" (
  echo The project file is missing: "%PROJECT%"
  echo Download the whole folder, not only this file.
  goto :fail
)
if not exist "%ROOT%MocapStudio\Plugins\VidMocap\Binaries\Win64\UnrealEditor-VidMocap.dll" (
  echo The compiled plugin is missing. Run: setup.bat build
  goto :fail
)
if not exist "%ROOT%tracker\.venv\Scripts\python.exe" echo Note: run setup.bat before you track a video, the tracker is not installed yet.
if exist "%ROOT%toolchain\AutoSDK" set "UE_SDKS_ROOT=%ROOT%toolchain\AutoSDK"
if not exist "%ROOT%MocapStudio\Content" mkdir "%ROOT%MocapStudio\Content"
set "UE-LocalDataCachePath=%ROOT%_ddc"
if defined VIDMOCAP_DRY_RUN (
  echo "%UE%\Engine\Binaries\Win64\UnrealEditor.exe" "%PROJECT%" %*
  exit /b 0
)
start "" "%UE%\Engine\Binaries\Win64\UnrealEditor.exe" "%PROJECT%" %*
exit /b 0
:fail
if not defined VIDMOCAP_NO_PAUSE pause
exit /b 1
