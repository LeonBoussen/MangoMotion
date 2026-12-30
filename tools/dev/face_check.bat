@echo off
setlocal
rem Visible editor to add a face with the panel (real tracker and camera server); face_flow.py presses the buttons
rem Never the real webcams: video files stand in for them
for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
set "FWD=%ROOT:\=/%"
set "UE="
for /f "usebackq delims=" %%E in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\tools\find_unreal.ps1"`) do set "UE=%%E"
if not defined UE echo Unreal Engine 5.8 was not found.& exit /b 1
if exist "%ROOT%\toolchain\AutoSDK" set "UE_SDKS_ROOT=%ROOT%\toolchain\AutoSDK"
set MANGOMOTION_FAKE_USB=Face cam=%FWD%/media/clips/asl_face.mp4
set "UE-LocalDataCachePath=%ROOT%\_ddc"
"%UE%\Engine\Binaries\Win64\UnrealEditor.exe" "%ROOT%\MocapStudio\MocapStudio.uproject" -ExecCmds="py %FWD%/tools/dev/ue_face_check.py" -ModelContextProtocolPort=8766 -unattended -nosplash -nosound -NoMetaHumanAccountPortalLoginFallback -log=face.log
