@echo off
cd /d "%~dp0"
start "SalonSphere Backend" powershell -NoProfile -NoExit -ExecutionPolicy Bypass -File ".\start-backend.ps1"
start "SalonSphere Frontend" powershell -NoProfile -NoExit -ExecutionPolicy Bypass -File ".\start-frontend.ps1"
