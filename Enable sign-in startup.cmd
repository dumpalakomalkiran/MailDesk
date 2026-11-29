@echo off
cd /d "%~dp0"
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Startup')) 'MailDesk.lnk')); $s.TargetPath=(Get-Command pythonw.exe).Source; $s.WorkingDirectory=(Get-Location).Path; $s.Arguments=[char]34 + (Join-Path (Get-Location).Path 'app.py') + [char]34 + ' --background'; $s.Save()"
pause

