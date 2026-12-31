@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist ".git" (
    echo Updating from GitHub...
    git pull
)
where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "%~dp0start.pyw"
) else (
    start "" python "%~dp0main.py"
)
exit /b 0
