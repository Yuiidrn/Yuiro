@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo   Yuiro 一键启动：后端引擎 + 前端壳层 + 日志窗口
echo ============================================================
echo.

where powershell >nul 2>nul
if errorlevel 1 (
    echo [错误] 找不到 PowerShell，无法启动。
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\dev_start.ps1" %*
set "RC=%ERRORLEVEL%"

echo.
if not "%RC%"=="0" (
    echo [失败] 启动过程出错，退出码 %RC%
    echo 请查看上面的输出，或日志：.env-local\engine_start.err.log
    echo.
    pause
    exit /b %RC%
)

echo [完成] 已启动。本窗口 5 秒后自动关闭，桌宠窗口与日志窗口会保留。
echo        停止服务请双击 dev_stop.bat
ping -n 6 127.0.0.1 >nul
exit /b 0
