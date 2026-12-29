@echo off
setlocal
chcp 65001 >nul
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; Get-CimInstance Win32_Process -Filter \"Name='ssh.exe'\" | Where-Object { $_.CommandLine -like '* -F bio-siege-editor.ssh -N -T bio-siege-editor' } | ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction Stop }"
if errorlevel 1 pause
