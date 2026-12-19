@echo off
cd /d "%~dp0"
if not exist .venv call setup.bat
start "" .venv\Scripts\pythonw -m repousse_studio
