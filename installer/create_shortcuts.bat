@echo off
::==============================================================
:: Create Desktop & Start Menu Shortcuts for ModelBridge
::==============================================================

@setlocal enableextensions enabledelayedexpansion

set "MB_HOME=%~dp0.."
set "MB_HOME=%MB_HOME:~0,-1%"

echo Creating ModelBridge shortcuts...

:: Desktop shortcut
set "DESKTOP=%USERPROFILE%\Desktop"
if exist "%DESKTOP%" (
    echo Creating desktop shortcut...
    echo ^[InternetShortcut^] > "%DESKTOP%\ModelBridge.url"
    echo URL=file:///%MB_HOME%\modelbridge.bat >> "%DESKTOP%\ModelBridge.url"
    echo IconIndex=0 >> "%DESKTOP%\ModelBridge.url"
    echo WorkingDirectory=%MB_HOME% >> "%DESKTOP%\ModelBridge.url"
    echo IconFile=%MB_HOME%\installer\modelbridge.ico >> "%DESKTOP%\ModelBridge.url"
)

:: Start Menu shortcut
set "STARTMENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs"
if exist "%STARTMENU%" (
    echo Creating Start Menu shortcut...
    mkdir "%STARTMENU%\ModelBridge" 2>nul
    echo ^[InternetShortcut^] > "%STARTMENU%\ModelBridge\ModelBridge.url"
    echo URL=file:///%MB_HOME%\modelbridge.bat >> "%STARTMENU%\ModelBridge\ModelBridge.url"
    echo IconIndex=0 >> "%STARTMENU%\ModelBridge\ModelBridge.url"
    echo WorkingDirectory=%MB_HOME% >> "%STARTMENU%\ModelBridge\ModelBridge.url"
    echo IconFile=%MB_HOME%\installer\modelbridge.ico >> "%STARTMENU%\ModelBridge\ModelBridge.url"
)

echo.
echo Shortcuts created successfully!
echo.
echo You can now find ModelBridge in:
echo   - Desktop: ModelBridge.url
echo   - Start Menu: All Programs > ModelBridge > ModelBridge.url
echo.
echo To pin to taskbar: Right-click the desktop shortcut > "Pin to taskbar"
echo.
pause