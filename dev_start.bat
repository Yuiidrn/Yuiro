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
    if not defined YUIRO_NONINTERACTIVE pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\dev_start.ps1" %*
set "RC=%ERRORLEVEL%"

echo.
if not "%RC%"=="0" (
    echo [FAILED] exit code %RC%
    echo See output above, or .env-local\engine_start.err.log
    echo.
    if not defined YUIRO_NONINTERACTIVE pause
    exit /b %RC%
)

echo [OK] Started.
echo      Codex inspection: dev_start.bat -Inspect -NoLogWindow
echo      To stop: double-click dev_stop.bat
echo.
if defined YUIRO_NONINTERACTIVE exit /b 0
set /a N=5
:countdown
if %N% leq 0 goto :close
echo      Closing this window in %N%s ...
ping -n 2 127.0.0.1 >nul
set /a N-=1
goto countdown

:close
exit /b 0
