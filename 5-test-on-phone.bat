@echo off
cd /d "%~dp0"
powershell -NoProfile -NoExit -ExecutionPolicy Bypass -File ".\test-on-phone.ps1"
