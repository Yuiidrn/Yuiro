# 启动器记录 PID 与创建时间，防止过期记录命中其他进程。
$yuiroRoot = Split-Path -Parent $PSScriptRoot
$yuiroRun = Join-Path $yuiroRoot '.env-local\run'

function Save-YuiroProcess($Name, $Process, [hashtable]$Options = @{}) {
    New-Item -ItemType Directory -Force -Path $yuiroRun | Out-Null
    @{
        pid = $Process.Id
        started = $Process.StartTime.ToUniversalTime().Ticks.ToString()
        options = $Options
    } | ConvertTo-Json -Compress | Set-Content (Join-Path $yuiroRun "$Name.json") -Encoding UTF8
}

function Get-YuiroProcess($Name) {
    $file = Join-Path $yuiroRun "$Name.json"
    if (-not (Test-Path -LiteralPath $file)) { return }
    try {
        $entry = Get-Content -LiteralPath $file -Raw | ConvertFrom-Json
        $process = Get-Process -Id $entry.pid -ErrorAction Stop
        if ($process.StartTime.ToUniversalTime().Ticks.ToString() -eq $entry.started) {
            return $entry
        }
    } catch {
        # 进程已退出或记录不完整，交给启动器重新检查端口。
    }
}

function Get-YuiroListeners([int]$Port) {
    Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
}

function Test-YuiroDescendant([int]$ProcessId, [int]$RootId) {
    while ($ProcessId -gt 0) {
        if ($ProcessId -eq $RootId) { return $true }
        $process = Get-CimInstance Win32_Process -Filter "ProcessId=$ProcessId"
        if (-not $process -or $process.ParentProcessId -eq $ProcessId) { return $false }
        $ProcessId = $process.ParentProcessId
    }
    return $false
}

function Stop-YuiroProcess($Name) {
    $entry = Get-YuiroProcess $Name
    if ($entry) {
        Write-Host "停止 $Name (PID $($entry.pid))"
        & taskkill.exe /PID $entry.pid /T /F | Out-Null
        if (Get-YuiroProcess $Name) { throw "无法停止 $Name (PID $($entry.pid))" }
    }
    $file = Join-Path $yuiroRun "$Name.json"
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
}
