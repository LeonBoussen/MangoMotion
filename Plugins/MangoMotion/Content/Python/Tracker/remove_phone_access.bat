@echo off
rem Removes the firewall rule that allow_phones.bat made.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0phone_access.ps1" -Action Remove
if not defined MANGOMOTION_NO_PAUSE pause
