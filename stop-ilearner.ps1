$ErrorActionPreference = "SilentlyContinue"

Write-Host "=== Stopping iLearner local servers (ports 8000 & 3000) ===" -ForegroundColor Cyan
$Connections = Get-NetTCPConnection -LocalPort 8000, 3000 -State Listen
$Pids = $Connections | Select-Object -ExpandProperty OwningProcess -Unique

if (-not $Pids) {
    Write-Host "No iLearner servers currently listening on ports 8000 or 3000." -ForegroundColor Gray
    exit 0
}

foreach ($TargetPid in $Pids) {
    try {
        Stop-Process -Id $TargetPid -Force
        Write-Host "Stopped process PID $TargetPid" -ForegroundColor Green
    } catch {
        Write-Host "Could not stop PID ${TargetPid}: $_" -ForegroundColor Yellow
    }
}
