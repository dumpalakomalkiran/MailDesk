@echo off
where ollama >nul 2>nul || (
  winget install --id Ollama.Ollama --exact
  if errorlevel 1 (echo Install Ollama for Windows from https://ollama.com/download/windows then run this file again. & pause & exit /b 1)
)
set "MODELCLI=ollama"
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "MODELCLI=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
"%MODELCLI%" pull qwen2.5:3b
pause
