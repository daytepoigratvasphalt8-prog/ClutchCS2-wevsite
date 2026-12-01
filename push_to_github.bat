@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ================================================================
echo   ClutchCS2 Web — Публикация в GitHub
echo   Репозиторий: https://github.com/daytepoigratvasphalt8-prog/ClutchCS2-wevsite
echo ================================================================
echo.

where git >nul 2>nul
if errorlevel 1 (
    echo [ОШИБКА] Git не установлен. Установите Git for Windows: https://git-scm.com/download/win
    pause
    exit /b 1
)

if not exist ".git" (
    git init
    git branch -M main
)

git remote get-url origin >nul 2>nul
if errorlevel 1 (
    git remote add origin https://github.com/daytepoigratvasphalt8-prog/ClutchCS2-wevsite.git
) else (
    git remote set-url origin https://github.com/daytepoigratvasphalt8-prog/ClutchCS2-wevsite.git
)

git add .
git status
echo.
set /p CONFIRM="Выполнить commit и push в main? (y/n): "
if /i not "%CONFIRM%"=="y" exit /b 0

git commit -m "Deploy ClutchCS2 Web (mobile PWA frontend + Python backend + SQLite sync agent)"
git push -u origin main

echo.
echo [ГОТОВО] Код отправлен на GitHub!
echo Далее в репозитории откройте Settings -> Pages -> Source: GitHub Actions.
pause
