# 停止本项目登记的引擎与本地 TTS。单独重启引擎时保留 TTS。
param([switch]$KeepTTS)
$ErrorActionPreference = 'Stop'
. (Join-Path (Split-Path -Parent $PSScriptRoot) 'dev_process.ps1')
Stop-YuiroProcess 'engine'
if (-not $KeepTTS) {
    Stop-YuiroProcess 'cosyvoice'
    Stop-YuiroProcess 'gptsovits'
}
