@echo off
REM ModelBridge Portable Installer — robust version with prerequisite checks
setlocal

set INSTALL_DIR=%~dp0..

if not exist "%INSTALL_DIR%.venv\Scripts\activate.bat" (
    echo ERROR: Python venv not found at %INSTALL_DIR%.venv. Install Python 3.11+ first.
    exit /b 1
)

call "%INSTALL_DIR%.venv\Scripts\activate.bat"
pip install -e "%INSTALL_DIR%" || (
    echo ERROR: Failed to install ModelBridge package
    exit /b 1
)

call "%INSTALL_DIR%\installer\create_shortcuts.bat" 2>nul || (
    echo Creating shortcuts manually...
    copy "%INSTALL_DIR%\modelbridge.bat" "%USERPROFILE%\Desktop\ModelBridge.lnk" /Y >nul 2>&1 || echo Shortcut creation requires manual setup
    mkdir "%APPDATA%\Microsoft\Windows\Start Menu\Programs\ModelBridge" 2>nul
)

echo Installed to %INSTALL_DIR% (loopback-only 127.0.0.1:8765 / 8766)
echo Run: .venv\Scripts\python -m modelbridge.cli serve
pause
