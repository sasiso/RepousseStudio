@echo off
cd /d "%~dp0"
if not exist .venv call setup.bat
set QT_QPA_PLATFORM=offscreen
.venv\Scripts\python -m pytest -v
pause
