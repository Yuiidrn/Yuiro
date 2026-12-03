@echo off
rem NOTE: keep this file ASCII-only.
rem cmd.exe mis-parses UTF-8 .bat files (multi-byte chars break line offsets),
rem so any Chinese text here would be executed as a command. All localized
rem output comes from scripts\dev_start.ps1 instead.
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo   Yuiro - start engine + shell + log window
echo ============================================================
echo.

where powershell >nul 2>nul
if errorlevel 1 (
    echo [ERROR] PowerShell not found.
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\dev_start.ps1" %*
set "RC=%ERRORLEVEL%"

echo.
if not "%RC%"=="0" (
    echo [FAILED] exit code %RC%
    echo See output above, or .env-local\engine_start.err.log
    echo.
    pause
    exit /b %RC%
)

echo [OK] Started. This window closes in 5 seconds.
echo      To stop: double-click dev_stop.bat
ping -n 6 127.0.0.1 >nul
exit /b 0
