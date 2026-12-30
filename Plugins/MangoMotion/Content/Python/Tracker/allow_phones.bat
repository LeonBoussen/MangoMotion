@echo off
rem Lets phones on your own network connect to the tracker. Explains itself, then Windows asks for permission.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0phone_access.ps1" -Action Add
if not defined MANGOMOTION_NO_PAUSE pause
