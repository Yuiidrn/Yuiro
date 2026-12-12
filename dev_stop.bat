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
    if not defined YUIRO_NONINTERACTIVE pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\dev_stop.ps1" %*
set "RC=%ERRORLEVEL%"

echo.
if not "%RC%"=="0" (
    echo [WARN] exit code %RC%
    if not defined YUIRO_NONINTERACTIVE pause
    exit /b %RC%
)

echo [OK] Stopped.
echo.
if defined YUIRO_NONINTERACTIVE exit /b 0
set /a N=3
:countdown
if %N% leq 0 goto :close
echo      Closing this window in %N%s ...
ping -n 2 127.0.0.1 >nul
set /a N-=1
goto countdown

:close
exit /b 0
