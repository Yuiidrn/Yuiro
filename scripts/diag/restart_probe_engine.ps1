param([ValidatePattern('^[a-z0-9-]+$')][string]$Label = 'voice-probe')
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
. (Join-Path $repoRoot 'config\env.ps1')
$listener = Get-NetTCPConnection -LocalPort 8200 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($listener) {
    $engine = Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)"
    if (-not ($engine.CommandLine.Contains($repoRoot) -and $engine.CommandLine.Contains('uvicorn yuiro.main:app'))) {
        throw '8200 不属于当前仓库，拒绝停止其他服务'
    }
    $all = @(Get-CimInstance Win32_Process)
    $owned = @([int]$engine.ProcessId)
    for ($depth=0; $depth -lt 6; $depth++) {
        $owned += @($all | Where-Object { $_.ParentProcessId -in $owned -and $_.ProcessId -notin $owned } | Select-Object -ExpandProperty ProcessId)
    }
    $owned | Sort-Object -Unique -Descending | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
    $launcher = $all | Where-Object { $_.ProcessId -eq $engine.ParentProcessId }
    if ($launcher -and $launcher.CommandLine.Contains($repoRoot) -and $launcher.CommandLine.Contains('uvicorn yuiro.main:app')) {
        Stop-Process -Id $launcher.ProcessId -Force -ErrorAction SilentlyContinue
    }
}
Start-Process -FilePath "$repoRoot\.env-local\engine-venv2\Scripts\python.exe" `
    -ArgumentList @('-m','uvicorn','yuiro.main:app','--host','127.0.0.1','--port','8200') `
    -WorkingDirectory "$repoRoot\engine" -WindowStyle Hidden `
    -RedirectStandardOutput "$repoRoot\.env-local\$Label.out.log" `
    -RedirectStandardError "$repoRoot\.env-local\$Label.err.log"
Write-Output "当前仓库引擎已重启，日志标签：$Label"
