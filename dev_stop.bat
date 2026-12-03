@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo   Yuiro 一键关闭：前端壳层 + 后端引擎
echo ============================================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\dev_stop.ps1" %*
set "RC=%ERRORLEVEL%"

echo.
if not "%RC%"=="0" (
    echo [提示] 关闭过程有异常，退出码 %RC%
    pause
    exit /b %RC%
)

echo [完成] 已关闭。本窗口 3 秒后自动关闭。
ping -n 4 127.0.0.1 >nul
exit /b 0
