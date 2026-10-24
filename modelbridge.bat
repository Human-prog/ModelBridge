@echo off
:: ModelBridge Launcher
:: Launch ModelBridge from anywhere on Windows
:: Place this file in your PATH or create a shortcut to it

@setlocal enableextensions enabledelayedexpansion

:: Find the ModelBridge installation directory
set "MB_HOME=%~dp0.."
if not exist "%MB_HOME%\.venv\Scripts\python.exe" (
    echo ERROR: ModelBridge virtual environment not found at %MB_HOME%\.venv
    echo Please run install.bat first
    pause
    exit /b 1
)

:: Activate virtual environment and run ModelBridge
call "%MB_HOME%\.venv\Scripts\activate.bat"
python -m modelbridge %*

:endlocal