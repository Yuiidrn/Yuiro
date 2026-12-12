# 输出引擎健康、启动器 PID、渲染状态和日志路径。无需打开 DevTools。
param(
    [ValidateRange(0, 90)][int]$WaitSeconds = 0,
    [switch]$ReloadPage,
    [switch]$Screenshot,
    [switch]$SkipEngine
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'dev_process.ps1')
$engine = Get-YuiroProcess 'engine'
$shell = Get-YuiroProcess 'shell'
$probeArgs = @('--wait', $WaitSeconds)
if ($engine) {
    $listeners = @(Get-YuiroListeners 8200)
    foreach ($listener in $listeners) {
        if (-not (Test-YuiroDescendant $listener.OwningProcess $engine.pid)) {
            throw '8200 端口的监听进程不属于已登记的 Yuiro 引擎。'
        }
    }
    $probeArgs += @('--engine-pid', $engine.pid)
}
if ($shell) { $probeArgs += @('--shell-pid', $shell.pid) }
if ($SkipEngine) { $probeArgs += '--skip-engine' }
if ($shell -and $shell.options.inspect) {
    $deadline = (Get-Date).AddSeconds($WaitSeconds)
    do {
        $listeners = @(Get-YuiroListeners $shell.options.port)
        if ($listeners -or -not (Get-YuiroProcess 'shell') -or (Get-Date) -ge $deadline) { break }
        Start-Sleep -Milliseconds 400
    } while ($true)
    foreach ($listener in $listeners) {
        if ($listener.LocalAddress -notin @('127.0.0.1', '::1') -or
            -not (Test-YuiroDescendant $listener.OwningProcess $shell.pid)) {
            throw '调试端口不属于本项目的本机 Electron。'
        }
    }
    $probeArgs += @('--port', $shell.options.port)
    $remaining = [Math]::Max(0, [int]($deadline - (Get-Date)).TotalSeconds)
    $probeArgs[1] = $remaining
} elseif ($ReloadPage -or $Screenshot) {
    throw '请先用 dev_start.ps1 -Inspect 启动可检测的壳层。'
}
if ($ReloadPage) { $probeArgs += '--reload-page' }
if ($Screenshot) { $probeArgs += '--screenshot' }
$python = Join-Path $yuiroRoot '.env-local\engine-venv2\Scripts\python.exe'
& $python (Join-Path $PSScriptRoot 'dev_probe.py') @probeArgs
exit $LASTEXITCODE
