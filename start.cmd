@echo off
rem Starts the app even when Windows blocks PowerShell scripts. Changes no settings.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
pause
