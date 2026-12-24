@echo off
:: ModelBridge One-Click Setup
:: Runs all setup steps in one command

setlocal enabledelayedexpansion

:: Change to ModelBridge root directory
cd "%~dp0.."

echo.
echo ==========================================
echo  ModelBridge One-Click Setup
echo ==========================================
echo.

:: Check Python
echo Checking Python version...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Python not found. Install Python 3.11+ first.
    pause
    exit /b 1
)
echo Python found.
python --version

:: Check/create venv
if not exist .venv (
    echo Creating virtual environment...
    python -m venv .venv
)
echo.

:: Activate venv and install
call .venv\Scripts\activate.bat
echo Installing ModelBridge (editable)...
pip install -e . >nul 2>&1
if %errorlevel% neq 0 (
    echo WARNING: pip install failed, trying with --break-system-packages...
    pip install -e . --break-system-packages >nul 2>&1
)
echo.

:: Run test suite
echo Running test suite (this may take a few minutes)...
python -m pytest tests/ -q
echo Test suite complete.
echo.

:: Create shortcuts
echo Creating shortcuts...
if exist installer\create_shortcuts.bat (
    call installer\create_shortcuts.bat
) else (
    echo Manual shortcut creation needed.
)
echo.

:: OpenCode data directory
echo Setting up OpenCode conversation data directory...
mkdir "%APPDATA%\Microsoft\Windows\Start Menu\Programs\ModelBridge" 2>nul
mkdir "%USERPROFILE%\.opencode" 2>nul
echo OpenCode data directory ready.
echo.

:: Smoke test
echo Running quick smoke test...
python -c "from modelbridge.context import ContextPackage; print('ModelBridge import OK')"
echo.

echo ==========================================
echo  Setup Complete!
echo ==========================================
echo.
echo ModelBridge installed and ready.
echo Run: .venv\Scripts\python -m modelbridge.cli serve
echo.
pause