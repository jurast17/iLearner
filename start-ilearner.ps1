$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
$UvicornExe = Join-Path $BackendDir ".venv\Scripts\uvicorn.exe"
$AlembicExe = Join-Path $BackendDir ".venv\Scripts\alembic.exe"
$NodeModules = Join-Path $FrontendDir "node_modules"
$EnvFile = Join-Path $RootDir ".env"

Write-Host "=== iLearner v1.0 Local Launcher ===" -ForegroundColor Cyan

if (-not (Test-Path $VenvPython)) {
    Write-Host "ERROR: Python virtualenv not found at $VenvPython" -ForegroundColor Red
    Write-Host "Run setup first: cd backend; py -m venv .venv; .\.venv\Scripts\pip.exe install -r requirements.txt" -ForegroundColor Yellow
    exit 1
}

if (-not (Test-Path $NodeModules)) {
    Write-Host "ERROR: Frontend node_modules not found at $NodeModules" -ForegroundColor Red
    Write-Host "Run setup first: cd frontend; npm.cmd install" -ForegroundColor Yellow
    exit 1
}

if (-not (Test-Path $EnvFile)) {
    Write-Host "Creating .env with generated Fernet encryption key..." -ForegroundColor Yellow
    $GeneratedKey = & $VenvPython -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    Set-Content -Path $EnvFile -Value "ILEARNER_SECRET_KEY=$GeneratedKey" -Encoding UTF8
}

Write-Host "Checking SQLite migrations..." -ForegroundColor Gray
Push-Location $BackendDir
try {
    & $AlembicExe upgrade head | Out-Null
} finally {
    Pop-Location
}

function Test-HttpOk([string]$Url) {
    try {
        $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
        return ($resp.StatusCode -ge 200 -and $resp.StatusCode -lt 400)
    } catch {
        return $false
    }
}

if (-not (Test-HttpOk "http://127.0.0.1:8000/api/v1/health")) {
    Write-Host "Starting FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Green
    Start-Process -FilePath $UvicornExe -ArgumentList "app.main:app --host 127.0.0.1 --port 8000" -WorkingDirectory $BackendDir
} else {
    Write-Host "Backend already running on http://127.0.0.1:8000" -ForegroundColor Gray
}

if (-not (Test-HttpOk "http://127.0.0.1:3000")) {
    Write-Host "Starting Next.js frontend on http://127.0.0.1:3000 ..." -ForegroundColor Green
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c npm.cmd run dev -- -p 3000 -H 127.0.0.1" -WorkingDirectory $FrontendDir
} else {
    Write-Host "Frontend already running on http://127.0.0.1:3000" -ForegroundColor Gray
}

Write-Host "Waiting for backend and frontend health checks..." -ForegroundColor Cyan
$Deadline = (Get-Date).AddSeconds(45)
$Ready = $false
while ((Get-Date) -lt $Deadline) {
    $ApiOk = Test-HttpOk "http://127.0.0.1:8000/api/v1/health"
    $UiOk = Test-HttpOk "http://127.0.0.1:3000"
    if ($ApiOk -and $UiOk) {
        $Ready = $true
        break
    }
    Start-Sleep -Milliseconds 700
}

if (-not $Ready) {
    Write-Host "WARNING: Services took longer than 45s to respond. Check the opened terminal windows." -ForegroundColor Yellow
    exit 1
}

Write-Host "iLearner v1.0 is ready! Opening http://localhost:3000 ..." -ForegroundColor Green
Start-Process "http://localhost:3000"
