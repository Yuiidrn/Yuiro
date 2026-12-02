# 一键启动 Yuiro 后端（引擎）+ 前端（Electron 壳层）
#
# 用法（仓库根目录）：
#   .\scripts\dev_start.ps1                 # 引擎后台 + 壳层后台，脚本立即返回
#   .\scripts\dev_start.ps1 -Foreground     # 壳层前台（看 HMR 日志）
#   .\scripts\dev_start.ps1 -NoShell        # 只起引擎
#   .\scripts\dev_start.ps1 -NoEngine       # 只起壳层
#   .\scripts\dev_start.ps1 -NoTTS          # 不同步起本地 TTS
#   .\scripts\dev_start.ps1 -Reload         # 引擎热重载（BGE-M3 子进程可能冲突）
#   .\scripts\dev_start.ps1 -NoLogWindow    # 不额外弹窗跟踪引擎日志
#
# 默认会另开一个 PowerShell 窗口 `Get-Content engine_start.out.log -Wait`，
# 方便一边看桌宠一边看后端日志（关掉该窗口不影响引擎运行）。
#
# 关闭：.\scripts\dev_stop.ps1
#
# 两个设计约定：
#   1) 顺序固定为「先引擎、等健康检查通过、再壳层」——壳层启动时立刻连 8200，
#      引擎没起来会一直重连，表现为白屏 / 控制台重连报错。
#   2) 已经在跑且健康的部分直接复用，不杀掉重来（首次加载 BGE-M3 要 20-40 秒，
#      每次重启都等一遍没有意义）。需要干净重启时先 dev_stop。

param(
    [switch]$Foreground,
    [switch]$NoShell,
    [switch]$NoEngine,
    [switch]$NoTTS,
    [switch]$Reload,
    [switch]$NoLogWindow
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$runDir = Join-Path $root ".env-local\run"
$port = if ($env:YUIRO_PORT) { [int]$env:YUIRO_PORT } else { 8200 }
$engineOut = Join-Path $root ".env-local\engine_start.out.log"
$engineErr = Join-Path $root ".env-local\engine_start.err.log"
$shellOut = Join-Path $root ".env-local\shell_dev.out.log"
$shellErr = Join-Path $root ".env-local\shell_dev.err.log"

New-Item -ItemType Directory -Force -Path $runDir | Out-Null

function Test-EngineHealth {
    param([int]$Port)
    try {
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/health" `
            -UseBasicParsing -TimeoutSec 2
        return ($resp.StatusCode -eq 200)
    }
    catch {
        return $false
    }
}

function Wait-EngineReady {
    param([int]$Port, [int]$TimeoutSec = 90)
    $start = Get-Date
    Write-Host "==> 等待引擎健康检查（首次启动要加载 BGE-M3，通常 20-40 秒）"
    $deadline = $start.AddSeconds($TimeoutSec)
    $lastTick = 0
    while ((Get-Date) -lt $deadline) {
        if (Test-EngineHealth -Port $Port) {
            $cost = [int]((Get-Date) - $start).TotalSeconds
            Write-Host "    引擎已响应（耗时 ${cost}s）" -ForegroundColor Green
            return $true
        }
        $elapsed = [int]((Get-Date) - $start).TotalSeconds
        if ($elapsed -ge $lastTick + 5) {
            Write-Host "    已等待 ${elapsed}s ..."
            $lastTick = $elapsed
        }
        Start-Sleep -Seconds 1
    }
    return $false
}

function Stop-Tree([int]$ProcessId) {
    & taskkill.exe /PID $ProcessId /T /F 2>$null | Out-Null
}

function Open-EngineLogWindow {
    param([string]$LogPath)
    # 用 -EncodedCommand 传脚本：避免路径/中文/引号在多层参数里被转义吃掉。
    # 窗口里有 -NoExit，用户看到日志后窗口不会自己消失；关窗不影响引擎。
    $inner = @"
`$Host.UI.RawUI.WindowTitle = 'Yuiro Engine Log'
Write-Host '=== Yuiro 引擎日志（实时） ===' -ForegroundColor Cyan
Write-Host '关闭本窗口不影响引擎运行；要停服务请用 .\scripts\dev_stop.ps1' -ForegroundColor DarkGray
Write-Host ''
while (-not (Test-Path -LiteralPath '$LogPath')) { Start-Sleep -Milliseconds 500 }
Get-Content -LiteralPath '$LogPath' -Tail 40 -Wait
"@
    $encoded = [Convert]::ToBase64String([System.Text.Encoding]::Unicode.GetBytes($inner))
    try {
        Start-Process -FilePath "powershell.exe" `
            -ArgumentList "-NoExit", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", $encoded | Out-Null
        Write-Host "==> 已另开窗口跟踪引擎日志（$LogPath）" -ForegroundColor DarkGray
    }
    catch {
        Write-Host "另开日志窗口失败：$($_.Exception.Message)" -ForegroundColor Yellow
        Write-Host "可手动执行: Get-Content '$LogPath' -Tail 40 -Wait" -ForegroundColor Yellow
    }
}

# ---- 现状探测 ---------------------------------------------------------------
$engineAlive = Test-EngineHealth -Port $port

$shellPidFile = Join-Path $runDir "shell.pid"
$shellPid = $null
if (Test-Path $shellPidFile) {
    $candidate = Get-Content $shellPidFile | Select-Object -First 1
    if ($candidate -and (Get-Process -Id $candidate -ErrorAction SilentlyContinue)) {
        $shellPid = [int]$candidate
    }
    else {
        Remove-Item $shellPidFile -Force -ErrorAction SilentlyContinue
    }
}

$needEngine = (-not $NoEngine) -and (-not $engineAlive)
$needShell = (-not $NoShell) -and ($null -eq $shellPid)

# ---- 后端 -------------------------------------------------------------------
if ($NoEngine) {
    Write-Host "==> 跳过引擎（-NoEngine）"
}
elseif (-not $needEngine) {
    Write-Host "==> 引擎已在运行并健康（端口 $port），直接复用" -ForegroundColor Green
    if (-not $NoLogWindow) { Open-EngineLogWindow -LogPath $engineOut }
}
else {
    Write-Host "==> 启动引擎（端口 $port）"
    $engineParams = @{}
    if ($NoTTS) { $engineParams["NoTTS"] = $true }
    if ($Reload) { $engineParams["Reload"] = $true }
    & (Join-Path $root "scripts\engine\engine_start.ps1") @engineParams

    # 尽早开窗：模型加载（BGE-M3）阶段的日志也能看到
    if (-not $NoLogWindow) { Open-EngineLogWindow -LogPath $engineOut }

    if (-not (Wait-EngineReady -Port $port)) {
        Write-Host "引擎 90 秒内未就绪，日志尾部：" -ForegroundColor Red
        if (Test-Path $engineErr) { Get-Content $engineErr -Tail 20 }
        if (Test-Path $engineOut) { Get-Content $engineOut -Tail 20 }
        exit 1
    }
    Write-Host "==> 引擎就绪: http://127.0.0.1:$port/health" -ForegroundColor Green
}

# ---- 前端 -------------------------------------------------------------------
if ($NoShell) {
    Write-Host "==> 跳过壳层（-NoShell）"
}
elseif (-not $needShell -and -not $Foreground) {
    Write-Host "==> 壳层已在运行（PID $shellPid），直接复用" -ForegroundColor Green
}
else {
    $shellDir = Join-Path $root "shell"
    if (-not (Test-Path (Join-Path $shellDir "node_modules"))) {
        Write-Host "未找到 shell\node_modules，请先执行: cd shell; pnpm install" -ForegroundColor Red
        exit 1
    }

    if ($Foreground) {
        # 前台只能有一个实例：先把后台那份停掉
        if ($shellPid) {
            Write-Host "==> 停止已有壳层（PID $shellPid）"
            Stop-Tree $shellPid
            Remove-Item $shellPidFile -Force -ErrorAction SilentlyContinue
        }
        Write-Host "==> 壳层前台运行（Ctrl+C 后请执行 .\scripts\dev_stop.ps1 关闭引擎）"
        Push-Location $shellDir
        try {
            & pnpm dev
        }
        finally {
            Pop-Location
        }
    }
    else {
        Write-Host "==> 启动壳层（后台）"
        # pnpm 是 .cmd，经 cmd /c 启动最稳；-PassThru 拿到的是这条 cmd 的 PID，
        # 关闭时用 taskkill /T 连带 node / electron 一起结束。
        $proc = Start-Process -FilePath "cmd.exe" `
            -ArgumentList "/c", "pnpm", "dev" `
            -WorkingDirectory $shellDir `
            -RedirectStandardOutput $shellOut -RedirectStandardError $shellErr `
            -WindowStyle Hidden -PassThru
        $proc.Id | Set-Content -Path $shellPidFile -Encoding ascii
        Start-Sleep -Seconds 3
        if ($proc.HasExited) {
            Write-Host "壳层启动失败，日志尾部：" -ForegroundColor Red
            if (Test-Path $shellErr) { Get-Content $shellErr -Tail 20 }
            if (Test-Path $shellOut) { Get-Content $shellOut -Tail 20 }
            exit 1
        }
        Write-Host "==> 壳层已启动（PID $($proc.Id)）" -ForegroundColor Green
    }
}

Write-Host ""
Write-Host "==> 当前状态"
if (-not $NoEngine) {
    Write-Host "    引擎: http://127.0.0.1:$port  （日志: Get-Content $engineOut -Tail 30 -Wait）"
}
if (-not $NoShell -and -not $Foreground) {
    Write-Host "    壳层: Get-Content $shellErr -Tail 30 -Wait"
}
Write-Host "    关闭: .\scripts\dev_stop.ps1"
