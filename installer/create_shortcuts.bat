@echo off
:: Create (or remove) the Desktop and Start Menu shortcuts for ModelBridge.
:: Usage: create_shortcuts.bat [--remove]

@setlocal

if /I "%~1"=="--remove" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0create_shortcuts.ps1" -Root "%~dp0.." -Remove
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0create_shortcuts.ps1" -Root "%~dp0.."
)
if errorlevel 1 (
    echo ERROR: Could not update the ModelBridge shortcuts.
    pause
    exit /b 1
)

@endlocal
