@echo off
:: ModelBridge launcher
:: With no arguments it starts the local API and dashboard; any arguments are
:: forwarded to the CLI (for example: modelbridge.bat status).

@setlocal

set "MB_HOME=%~dp0"
if "%MB_HOME:~-1%"=="\" set "MB_HOME=%MB_HOME:~0,-1%"

if not exist "%MB_HOME%\.venv\Scripts\python.exe" (
    echo ERROR: ModelBridge virtual environment not found at "%MB_HOME%\.venv"
    echo Run installer\install.bat first, or create it with:
    echo   python -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -e .
    pause
    exit /b 1
)

if "%~1"=="" (
    "%MB_HOME%\.venv\Scripts\python.exe" -m modelbridge serve
) else (
    "%MB_HOME%\.venv\Scripts\python.exe" -m modelbridge %*
)

@endlocal
