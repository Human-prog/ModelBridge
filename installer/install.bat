@echo off
REM ModelBridge Portable Installer
REM Creates .venv, installs package, creates Desktop + Start Menu shortcuts
setlocal

set INSTALL_DIR=%~dp0..
if not exist "%INSTALL_DIR%.venv" (
    python -m venv "%INSTALL_DIR%.venv"
    call "%INSTALL_DIR%.venv\Scripts\activate.bat"
    pip install -e "%INSTALL_DIR%"
)

call "%INSTALL_DIR%\installer\create_shortcuts.bat" 2>nul || (
    echo Creating shortcuts manually...
    :: Desktop shortcut
    copy "%INSTALL_DIR%\modelbridge.bat" "%USERPROFILE%\Desktop\ModelBridge.lnk" /Y >nul 2>&1 || echo Shortcut creation requires manual setup
    :: Start Menu
    mkdir "%APPDATA%\Microsoft\Windows\Start Menu\Programs\ModelBridge" 2>nul
)
echo Installed to %INSTALL_DIR% (loopback-only 127.0.0.1:8765 / 8766)
echo Run: .venv\Scripts\python -m modelbridge.cli serve
pause
