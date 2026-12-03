@echo off
rem NOTE: keep this file ASCII-only (see dev_start.bat for why).
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo   Yuiro - stop shell + engine
echo ============================================================
echo.

where powershell >nul 2>nul
if errorlevel 1 (
    echo [ERROR] PowerShell not found.
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\dev_stop.ps1" %*
set "RC=%ERRORLEVEL%"

echo.
if not "%RC%"=="0" (
    echo [WARN] exit code %RC%
    pause
    exit /b %RC%
)

echo [OK] Stopped. This window closes in 3 seconds.
ping -n 4 127.0.0.1 >nul
exit /b 0
