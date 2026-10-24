@echo off
::==============================================================
:: ModelBridge Installer
:: Installs ModelBridge as a desktop application accessible
:: from Windows Start Menu search
::==============================================================

@setlocal enableextensions enabledelayedexpansion

:: Set colors
color 0A

echo.
echo ============================================================
echo   ModelBridge Installer v0.6.0
echo   Local-First Model Connection & Routing System
echo ============================================================
echo.

:: Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH
    echo Please install Python 3.11+ from https://python.org
    pause
    exit /b 1
)

echo [1/5] Checking virtual environment...
if not exist ".venv\Scripts\activate.bat" (
    echo Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo ERROR: Failed to create virtual environment
        pause
        exit /b 1
    )
)

echo [2/5] Installing dependencies...
call ".venv\Scripts\activate.bat"
pip install -e ".[dev]" >nul 2>&1
if errorlevel 1 (
    echo WARNING: Some dependencies may have failed to install
    echo You can run 'pip install -e ".[dev]"' manually
)

echo [3/5] Creating shortcuts...

:: Get the current directory
set "MB_HOME=%~dp0"
set "MB_HOME=%MB_HOME:~0,-1%"

:: Create desktop shortcut
set "DESKTOP=%USERPROFILE%\Desktop"
if exist "%DESKTOP%" (
    echo Creating desktop shortcut...
    echo ^[InternetShortcut^] > "%DESKTOP%\ModelBridge.url"
    echo URL=file:///%MB_HOME%\modelbridge.bat >> "%DESKTOP%\ModelBridge.url"
    echo IconIndex=0 >> "%DESKTOP%\ModelBridge.url"
    echo IconFile=%MB_HOME%\modelbridge.ico >> "%DESKTOP%\ModelBridge.url"
)

:: Create Start Menu shortcut
set "STARTMENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs"
if exist "%STARTMENU%" (
    mkdir "%STARTMENU%\ModelBridge" 2>nul
    echo Creating Start Menu shortcut...
    echo ^[InternetShortcut^] > "%STARTMENU%\ModelBridge\ModelBridge.url"
    echo URL=file:///%MB_HOME%\modelbridge.bat >> "%STARTMENU%\ModelBridge\ModelBridge.url"
    echo IconIndex=0 >> "%STARTMENU%\ModelBridge\ModelBridge.url"
    echo IconFile=%MB_HOME%\modelbridge.ico >> "%STARTMENU%\ModelBridge\ModelBridge.url"
)

echo [4/5] Creating uninstaller...
echo @echo off > "%MB_HOME%\uninstall.bat"
echo echo Uninstalling ModelBridge... >> "%MB_HOME%\uninstall.bat"
echo rd /s /q "%MB_HOME%\.venv" >> "%MB_HOME%\uninstall.bat"
echo del "%DESKTOP%\ModelBridge.url" 2^>nul >> "%MB_HOME%\uninstall.bat"
echo rd /s /q "%STARTMENU%\ModelBridge" 2^>nul >> "%MB_HOME%\uninstall.bat"
echo echo ModelBridge uninstalled. >> "%MB_HOME%\uninstall.bat"
echo pause >> "%MB_HOME%\uninstall.bat"

echo [5/5] Complete!
echo.
echo ============================================================
echo   ModelBridge has been installed successfully!
echo ============================================================
echo.
echo You can now launch ModelBridge from:
echo   - Desktop: ModelBridge.url
echo   - Start Menu: ModelBridge > ModelBridge.url
echo   - Command line: modelbridge --help
echo   - Run: modelbridge.bat
echo.
echo Example commands:
echo   modelbridge status
echo   modelbridge providers list
echo   modelbridge platforms list
echo   modelbridge route explain "code generation"
echo.
echo Press any key to exit...
pause >nul