@echo off
setlocal
chcp 65001 >nul
python -X utf8 "%~dp0cloud_editor.py" %*
if errorlevel 1 (
  if /i not "%~1"=="--connect-only" pause
  exit /b 1
)
