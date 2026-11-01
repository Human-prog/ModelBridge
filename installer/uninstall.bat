@echo off
REM ModelBridge Uninstall — removes .venv + shortcuts, preserves profiles/config
set INSTALL_DIR=%~dp0..
echo Removing portable install at %INSTALL_DIR%...
if exist "%INSTALL_DIR%.venv" rmdir /s /q "%INSTALL_DIR%.venv"
del "%USERPROFILE%\Desktop\ModelBridge.lnk" 2>nul
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\ModelBridge\ModelBridge.lnk" 2>nul
rmdir "%APPDATA%\Microsoft\Windows\Start Menu\Programs\ModelBridge" 2>nul
echo Uninstalled. Profiles/config at /opt/modelbridge-data or %INSTALL_DIR%\config preserved.
