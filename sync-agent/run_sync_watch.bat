@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "sync_config.json" (
    echo [!] Сначала скопируйте sync_config.example.json в sync_config.json и укажите api_url и sync_key.
    pause
    exit /b 1
)
python clutch_sync.py --watch
pause
