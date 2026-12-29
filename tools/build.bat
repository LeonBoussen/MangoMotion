@echo off
rem Compiles the plugin with the private compiler in toolchain\ (setup.bat build). Close Unreal first.
setlocal
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
set "UE="
for /f "usebackq delims=" %%E in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0find_unreal.ps1"`) do set "UE=%%E"
if not defined UE echo Unreal Engine 5.8 was not found.& exit /b 1
if exist "%ROOT%\toolchain\AutoSDK" set "UE_SDKS_ROOT=%ROOT%\toolchain\AutoSDK"
set "UE-LocalDataCachePath=%ROOT%\_ddc"
call "%UE%\Engine\Build\BatchFiles\Build.bat" MocapStudioEditor Win64 Development -Project="%ROOT%\MocapStudio\MocapStudio.uproject" -WaitMutex -NoHotReloadFromIDE %*
