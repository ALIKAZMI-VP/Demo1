@echo off
cd /d "%~dp0backend"
"..\.venv\Scripts\python.exe" -m app.make_admin
pause
