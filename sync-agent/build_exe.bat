@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Сборка автономного ClutchCS2Sync.exe (требуется PyInstaller: pip install pyinstaller)...
pyinstaller --onefile --name ClutchCS2Sync clutch_sync.py
echo Готово: dist\ClutchCS2Sync.exe
pause
