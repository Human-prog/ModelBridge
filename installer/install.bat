@echo off
::==============================================================
:: ModelBridge Installer
:: Installs ModelBridge as a desktop application accessible
:: from Windows Start Menu search
::==============================================================

@setlocal enableextensions

color 0A

echo.
echo ============================================================
echo   ModelBridge Installer v0.6.0
echo   Local-First Model Connection ^& Routing System
echo ============================================================
echo.

:: Repository root (this script lives in <root>\installer).
for %%I in ("%~dp0..") do set "MB_HOME=%%~fI"

if not exist "%MB_HOME%\pyproject.toml" (
    echo ERROR: pyproject.toml not found in "%MB_HOME%"
    echo Run this installer from a full clone of the repository.
    pause
    exit /b 1
)

:: Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH
    echo Please install Python 3.11+ from https://python.org
    pause
    exit /b 1
)

echo [1/4] Checking virtual environment...
if not exist "%MB_HOME%\.venv\Scripts\python.exe" (
    echo Creating virtual environment...
    python -m venv "%MB_HOME%\.venv"
    if errorlevel 1 (
        echo ERROR: Failed to create virtual environment
        pause
        exit /b 1
    )
)

echo [2/4] Installing ModelBridge...
"%MB_HOME%\.venv\Scripts\python.exe" -m pip install --upgrade pip >nul
"%MB_HOME%\.venv\Scripts\python.exe" -m pip install -e "%MB_HOME%"
if errorlevel 1 (
    echo ERROR: Installation failed. Run this command to see the details:
    echo   "%MB_HOME%\.venv\Scripts\python.exe" -m pip install -e "%MB_HOME%"
    pause
    exit /b 1
)

echo [3/4] Creating Desktop and Start Menu shortcuts...
call "%MB_HOME%\installer\create_shortcuts.bat"
if errorlevel 1 (
    echo ERROR: Shortcut creation failed.
    pause
    exit /b 1
)

echo [4/4] Creating uninstaller...
> "%MB_HOME%\uninstall.bat" echo @echo off
>> "%MB_HOME%\uninstall.bat" echo echo Removing ModelBridge shortcuts and virtual environment...
>> "%MB_HOME%\uninstall.bat" echo powershell -NoProfile -ExecutionPolicy Bypass -File "%%~dp0installer\create_shortcuts.ps1" -Root "%%~dp0." -Remove
>> "%MB_HOME%\uninstall.bat" echo if exist "%%~dp0.venv" rd /s /q "%%~dp0.venv"
>> "%MB_HOME%\uninstall.bat" echo echo Shortcuts and the virtual environment were removed.
>> "%MB_HOME%\uninstall.bat" echo echo User profiles and configuration were kept.
>> "%MB_HOME%\uninstall.bat" echo pause

echo.
echo ============================================================
echo   ModelBridge has been installed successfully!
echo ============================================================
echo.
echo Launch it from:
echo   - Windows Search: type "ModelBridge"
echo   - Desktop: ModelBridge
echo   - Start Menu: ModelBridge ^> ModelBridge
echo   - Command line: modelbridge.bat --help
echo.
echo With no arguments the launcher starts the API on port 8765 and the
echo dashboard on port 8766, then waits until you press Ctrl+C.
echo.
echo Example commands:
echo   modelbridge.bat status
echo   modelbridge.bat providers list
echo   modelbridge.bat models refresh
echo   modelbridge.bat serve --help
echo.
echo Press any key to exit...
pause >nul
