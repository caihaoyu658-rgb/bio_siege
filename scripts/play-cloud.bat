@echo off
chcp 65001 >nul
python "%~dp0play_cloud.py" %*
if errorlevel 1 pause
