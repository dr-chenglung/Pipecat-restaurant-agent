# ============================================================
#  悅來餐廳 語音訂位客服 - 服務啟動／停止 (由 start.bat / stop.bat 呼叫)
#
#  start：為 bot / admin / client 各開一個 cmd 視窗，
#         並把每個視窗的 PID 與啟動時間記到 .run\pids.txt
#  stop ：只結束 pids.txt 記錄的那幾個視窗（連同其子行程），
#         不會動到其他不是由 start 開的視窗或行程
# ============================================================
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('start', 'stop')]
    [string]$Action
)

$ErrorActionPreference = 'Stop'
$Root    = Split-Path -Parent $PSScriptRoot
$RunDir  = Join-Path $Root '.run'
$PidFile = Join-Path $RunDir 'pids.txt'

# 讀取 pids.txt，只回傳「PID 仍存在、且啟動時間相同」的紀錄（避免 PID 被系統重複使用而誤殺）
function Get-LiveServices {
    if (-not (Test-Path $PidFile)) { return @() }
    $live = @()
    foreach ($line in Get-Content $PidFile -Encoding UTF8) {
        if ($line -notmatch '^(\d+)\t(\d+)\t(.+)$') { continue }
        $id = [int]$Matches[1]; $ticks = [long]$Matches[2]; $name = $Matches[3]
        $p = Get-Process -Id $id -ErrorAction SilentlyContinue
        if ($p -and $p.StartTime.Ticks -eq $ticks) {
            $live += [pscustomobject]@{ Id = $id; Name = $name }
        }
    }
    return $live
}

if ($Action -eq 'start') {
    $running = Get-LiveServices
    if ($running.Count -gt 0) {
        Write-Host '服務已經在執行中，請先執行 stop.bat 再重新啟動：'
        $running | ForEach-Object { Write-Host "  - $($_.Name) (PID $($_.Id))" }
        exit 1
    }

    $server = Join-Path $Root 'server'
    $client = Join-Path $Root 'client'
    $services = @(
        @{ Name = 'Restaurant Bot Server';   Dir = $server; Cmd = 'set "PYTHONUTF8=1" && uv run bot-concierge.py'; Url = 'http://localhost:7860' }
        @{ Name = 'Restaurant Admin Server'; Dir = $server; Cmd = 'set "PYTHONUTF8=1" && uv run admin_server.py';  Url = 'http://localhost:7861/admin' }
        @{ Name = 'Restaurant Client';       Dir = $client; Cmd = 'npm run dev';                                   Url = 'http://localhost:5173' }
    )

    New-Item -ItemType Directory -Force $RunDir | Out-Null
    $lines = @()
    $i = 0
    foreach ($s in $services) {
        $i++
        Write-Host "[$i/3] 啟動 $($s.Name)  -> $($s.Url)"
        $arg = "/k title $($s.Name) && cd /d `"$($s.Dir)`" && $($s.Cmd)"
        $p = Start-Process -FilePath 'cmd.exe' -ArgumentList $arg -PassThru
        $lines += "$($p.Id)`t$($p.StartTime.Ticks)`t$($s.Name)"
    }
    Set-Content -Path $PidFile -Value $lines -Encoding UTF8
    exit 0
}

# ---- stop ----
$running = Get-LiveServices
if ($running.Count -eq 0) {
    Write-Host '找不到由 start.bat 啟動、仍在執行的服務視窗。'
} else {
    foreach ($s in $running) {
        Write-Host "  - 關閉 $($s.Name) (PID $($s.Id))"
        # /T：連同視窗裡跑的 uv / python / node 等子行程一起結束
        & taskkill.exe /F /T /PID $s.Id *> $null
    }
    Write-Host '已停止 start.bat 啟動的服務。'
}
if (Test-Path $PidFile) { Remove-Item $PidFile -Force }
exit 0
