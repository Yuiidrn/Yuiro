# 关闭本启动器登记的壳层、引擎和本地 TTS。
param([switch]$Quiet)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'dev_process.ps1')
foreach ($name in @('shell','engine','cosyvoice','gptsovits')) {
    Stop-YuiroProcess $name
}
if (-not $Quiet) { Write-Host '已关闭本项目登记的进程。' }
