@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul || (echo Install Python 3.11 or newer and enable Add python.exe to PATH. & pause & exit /b 1)
start "" pythonw "%~dp0app.py" --demo
