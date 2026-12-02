# 一键关闭 Yuiro 前端（壳层）+ 后端（引擎）
#
# 用法：.\scripts\dev_stop.ps1 [-Quiet]
#
# 关闭顺序：先壳层、后引擎。壳层要先停 —— 否则引擎断开期间前端会刷一堆
# 重连错误，看着像"关不干净"。

param(
    [switch]$Quiet
)

$ErrorActionPreference = "SilentlyContinue"

$root = Split-Path -Parent $PSScriptRoot
$runDir = Join-Path $root ".env-local\run"

function Write-Status([string]$Message) {
    if (-not $Quiet) { Write-Host $Message }
}

function Stop-Tree([int]$ProcessId) {
    # /T 连带子进程（cmd -> node -> electron），/F 强杀；窗口会一起关闭
    & taskkill.exe /PID $ProcessId /T /F 2>$null | Out-Null
}

foreach ($name in @("shell", "engine")) {
    $file = Join-Path $runDir "$name.pid"
    if (-not (Test-Path $file)) { continue }

    $procId = Get-Content $file | Select-Object -First 1
    if ($procId -and (Get-Process -Id $procId -ErrorAction SilentlyContinue)) {
        Write-Status "==> 停止 $name（PID $procId）"
        Stop-Tree ([int]$procId)
    }
    else {
        Write-Status "==> $name 未在运行（pid 文件已过期）"
    }
    Remove-Item $file -Force -ErrorAction SilentlyContinue
}

# 端口兜底：引擎 / 本地 TTS 可能由其它方式启动，按监听端口再清一遍
$engineStop = Join-Path $root "scripts\engine\engine_stop.ps1"
if (Test-Path $engineStop) {
    if ($Quiet) {
        & $engineStop 2>$null | Out-Null
    }
    else {
        & $engineStop
    }
}

Remove-Item $runDir -Force -ErrorAction SilentlyContinue
if (-not $Quiet) {
    Write-Host ""
    Write-Host "==> 已关闭（引擎 8200 / TTS 5005,5000 已释放）"
}
