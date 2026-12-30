@echo off
setlocal
rem Multi-camera subsystem against the fake server, offscreen. Read the STUDIO lines in MocapStudio\Saved\Logs\studio.log
set "PY="
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\..\Plugins\MangoMotion\Content\Python\Tracker\find_home.ps1"`) do set "PY=%%P"
if not defined PY echo Run setup.bat first.& exit /b 1
"%PY%" -B "%~dp0fake_studio.py" --install "%~dp0..\..\_scratch\unreal\faketracker"
rem Never the real webcams: video files stand in for them
for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
set "FWD=%ROOT:\=/%"
set "UE="
for /f "usebackq delims=" %%E in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\tools\find_unreal.ps1"`) do set "UE=%%E"
if not defined UE echo Unreal Engine 5.8 was not found.& exit /b 1
if exist "%ROOT%\toolchain\AutoSDK" set "UE_SDKS_ROOT=%ROOT%\toolchain\AutoSDK"
set MANGOMOTION_FAKE_USB=Left cam=%FWD%/media/groundtruth/walk/cam1.mp4;Right cam=%FWD%/media/groundtruth/walk/cam2.mp4;Back cam=%FWD%/media/groundtruth/walk/cam3.mp4;Side cam=%FWD%/media/groundtruth/walk/cam4.mp4
set "UE-LocalDataCachePath=%ROOT%\_ddc"
"%UE%\Engine\Binaries\Win64\UnrealEditor.exe" "%ROOT%\MocapStudio\MocapStudio.uproject" -ExecCmds="py %FWD%/tools/dev/ue_studio_check.py" -ModelContextProtocolPort=8766 -RenderOffscreen -unattended -nosplash -nosound -NoMetaHumanAccountPortalLoginFallback -log=studio.log
