@echo off
rem For developers: writes tracker\requirements*.lock (exact versions and SHA-256 of every package) after requirements*.txt changed.
setlocal
cd /d "%~dp0..\tracker" || exit /b 1
set "UV=%~dp0..\.tools\uv\uv.exe"
if not exist "%UV%" set "UV=uv"
for %%N in (requirements requirements-gpu) do (
  "%UV%" pip compile %%N.txt -o %%N.lock --generate-hashes --python-version 3.12 --python-platform windows --only-binary :all: --custom-compile-command "tools\update_locks.bat" -q || exit /b 1
)
echo Lock files written.
