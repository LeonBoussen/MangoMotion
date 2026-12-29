@echo off
setlocal
rem Opens a visible editor (offscreen editors do not tick animation) and checks the live UDP to Live Link path with synthetic data
set VM_BODY=%~1
set VM_FACE=%~2
for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
set "FWD=%ROOT:\=/%"
set "UE="
for /f "usebackq delims=" %%E in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\tools\find_unreal.ps1"`) do set "UE=%%E"
if not defined UE echo Unreal Engine 5.8 was not found.& exit /b 1
if exist "%ROOT%\toolchain\AutoSDK" set "UE_SDKS_ROOT=%ROOT%\toolchain\AutoSDK"
set "UE-LocalDataCachePath=%ROOT%\_ddc"
"%UE%\Engine\Binaries\Win64\UnrealEditor.exe" "%ROOT%\MocapStudio\MocapStudio.uproject" -ExecCmds="py %FWD%/tools/dev/ue_live_test.py" -unattended -nosplash -nosound -NoMetaHumanAccountPortalLoginFallback -log=live.log
