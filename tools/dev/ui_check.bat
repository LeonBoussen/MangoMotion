@echo off
setlocal
rem Visible editor with the MangoMotion tab on the fake tracker, to look at the panel
rem Never the real webcams: video files stand in for them
for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
set "FWD=%ROOT:\=/%"
set "UE="
for /f "usebackq delims=" %%E in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\tools\find_unreal.ps1"`) do set "UE=%%E"
if not defined UE echo Unreal Engine 5.8 was not found.& exit /b 1
if exist "%ROOT%\toolchain\AutoSDK" set "UE_SDKS_ROOT=%ROOT%\toolchain\AutoSDK"
set MANGOMOTION_FAKE_USB=Left cam=%FWD%/media/groundtruth/walk/cam1.mp4;Right cam=%FWD%/media/groundtruth/walk/cam2.mp4;Back cam=%FWD%/media/groundtruth/walk/cam3.mp4;Side cam=%FWD%/media/groundtruth/walk/cam4.mp4
set "UE-LocalDataCachePath=%ROOT%\_ddc"
"%UE%\Engine\Binaries\Win64\UnrealEditor.exe" "%ROOT%\MocapStudio\MocapStudio.uproject" -ExecCmds="py %FWD%/tools/dev/ue_ui_check.py" -ModelContextProtocolPort=8766 -unattended -nosplash -nosound -NoMetaHumanAccountPortalLoginFallback -log=ui.log
