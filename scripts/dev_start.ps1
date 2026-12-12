# 一键启动后端与开发壳层。-Inspect 打开本机界面探测，-Restart 指定冷重启范围。
param(
    [switch]$Foreground,
    [switch]$NoShell,
    [switch]$NoEngine,
    [switch]$NoTTS,
    [switch]$Reload,
    [switch]$NoLogWindow,
    [switch]$Inspect,
    [ValidateSet('None', 'Shell', 'Engine', 'All')][string]$Restart = 'None'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $root 'config\env.ps1')
. (Join-Path $PSScriptRoot 'dev_process.ps1')
$port = 8200
$debugPort = 9222
$engineOut = Join-Path $root '.env-local\engine_start.out.log'
$shellOut = Join-Path $root '.env-local\shell_dev.out.log'
$shellErr = Join-Path $root '.env-local\shell_dev.err.log'

function Open-EngineLogWindow {
    param([string]$LogPath)
    # 用 -EncodedCommand 传脚本：避免路径/中文/引号在多层参数里被转义吃掉。
    # 窗口里有 -NoExit，用户看到日志后窗口不会自己消失；关窗不影响引擎。
    $LogPath = $LogPath.Replace("'", "''")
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

$engine = Get-YuiroProcess 'engine'
$shell = Get-YuiroProcess 'shell'
$inspectShell = if ($PSBoundParameters.ContainsKey('Inspect')) { [bool]$Inspect } else { [bool]$shell.options.inspect }
$restartEngine = -not $NoEngine -and $Restart -in @('Engine', 'All')
$restartShell = -not $NoShell -and ($Restart -in @('Shell', 'All') -or $Foreground)
if (-not $NoEngine -and $Reload -and $engine -and -not $engine.options.reload) {
    $restartEngine = $true
}
if (-not $NoShell -and $shell -and $inspectShell -ne [bool]$shell.options.inspect) {
    $restartShell = $true
}

if (-not $NoEngine) {
    foreach ($listener in @(Get-YuiroListeners $port)) {
        if (-not $engine -or -not (Test-YuiroDescendant $listener.OwningProcess $engine.pid)) {
            throw "引擎端口 $port 由未登记进程 (PID $($listener.OwningProcess)) 占用。请先关闭该实例。"
        }
    }
}
if (-not $NoShell -and $inspectShell) {
    foreach ($listener in @(Get-YuiroListeners $debugPort)) {
        if (-not $shell -or -not (Test-YuiroDescendant $listener.OwningProcess $shell.pid)) {
            throw "界面调试端口 $debugPort 已被其他进程占用。"
        }
    }
}

if ($restartShell) { Stop-YuiroProcess 'shell'; $shell = $null }
if ($restartEngine) { Stop-YuiroProcess 'engine'; $engine = $null }

if (-not $NoEngine) {
    if (-not $engine) {
        & (Join-Path $PSScriptRoot 'engine\engine_start.ps1') -NoTTS:$NoTTS -Reload:$Reload
    }
    if (-not $NoLogWindow) { Open-EngineLogWindow -LogPath $engineOut }
    $deadline = (Get-Date).AddSeconds(90)
    $healthy = $false
    Write-Host '等待引擎 /health ...'
    do {
        if (-not (Get-YuiroProcess 'engine')) { break }
        try {
            $health = Invoke-RestMethod "http://127.0.0.1:$port/health" -TimeoutSec 2
            $healthy = $health.status -eq 'ok'
        } catch { Start-Sleep -Milliseconds 500 }
    } until ($healthy -or (Get-Date) -ge $deadline)
    if (-not $healthy) {
        throw "引擎未就绪。查看 .env-local\engine_start.err.log 和 engine_start.out.log"
    }
    Write-Host "引擎就绪 http://127.0.0.1:$port/health"
}

if (-not $NoShell -and -not $shell) {
    $shellDir = Join-Path $root 'shell'
    if (-not (Test-Path (Join-Path $shellDir 'node_modules'))) { throw '请先在 shell 目录执行 pnpm install' }
    $command = 'pnpm dev --watch'
    if ($inspectShell) { $command += " --remoteDebuggingPort $debugPort" }
    $launch = @{
        FilePath = 'cmd.exe'
        ArgumentList = @('/d', '/c', $command)
        WorkingDirectory = $shellDir
        PassThru = $true
    }
    if ($Foreground) { $launch.NoNewWindow = $true }
    else {
        $launch.WindowStyle = 'Hidden'
        $launch.RedirectStandardOutput = $shellOut
        $launch.RedirectStandardError = $shellErr
    }
    $process = Start-Process @launch
    Save-YuiroProcess 'shell' $process @{ inspect = $inspectShell; port = $debugPort }
    try {
        $deadline = (Get-Date).AddSeconds(45)
        do {
            if ($process.HasExited) { throw "壳层启动失败。查看 $shellErr" }
            $electron = Get-CimInstance Win32_Process -Filter "Name='electron.exe'" |
                Where-Object {
                    $_.CommandLine -notmatch ' --type=' -and (Test-YuiroDescendant $_.ProcessId $process.Id)
                } | Select-Object -First 1
            if (-not $electron) { Start-Sleep -Milliseconds 500 }
        } until ($electron -or (Get-Date) -ge $deadline)
        if (-not $electron) { throw "45 秒内未启动 Electron。查看 $shellOut 和 $shellErr" }
    } catch {
        Stop-YuiroProcess 'shell'
        throw
    }
}

if (-not $NoShell -and (Get-YuiroProcess 'shell').options.inspect) {
    & (Join-Path $PSScriptRoot 'dev_status.ps1') -WaitSeconds 45 -SkipEngine:$NoEngine
    if ($LASTEXITCODE -ne 0) { throw "界面检查未通过。查看 $shellOut 和 $shellErr" }
}
Write-Host '检查运行状态：.\scripts\dev_status.ps1'
Write-Host '关闭：.\scripts\dev_stop.ps1'
if ($Foreground -and -not $NoShell) {
    try { Wait-Process -Id $process.Id }
    finally { Stop-YuiroProcess 'shell' }
}
