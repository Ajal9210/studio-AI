@echo off
setlocal
echo ============================================
echo   Studio AI 1.0 - Windows .exe Builder
echo   Karimov Production
echo ============================================
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_release.ps1" -Version 1.0.0 -Channel stable
if errorlevel 1 (
    echo.
    echo Xatolik yuz berdi. Yuqoridagi xabarni tekshiring.
    pause
    exit /b 1
)
echo.
pause
