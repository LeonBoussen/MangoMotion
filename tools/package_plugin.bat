@echo off
rem Makes the packages of the plugin in dist\: a drop-in zip with compiled code, and a source zip for the Fab store.
rem   tools\package_plugin.bat [-SourceOnly] [-Pdb] [-Strict] [-AllowUntracked] [-OutDir DIR]
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0package_plugin.ps1" %*
