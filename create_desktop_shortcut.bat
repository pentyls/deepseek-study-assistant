@echo off
chcp 65001 >nul
cd /d "%~dp0"
python scripts\create_shortcut.py %*
echo.
pause
