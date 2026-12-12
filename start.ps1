# Cross-laptop Windows launcher (builds frontend if needed & runs single-server mode on port 8000)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
}

if (-not (Test-Path "frontend\node_modules")) {
    Push-Location frontend
    npm install
    Pop-Location
}

if (-not (Test-Path "frontend\dist\index.html")) {
    Push-Location frontend
    npm run build
    Pop-Location
}

Push-Location backend
alembic upgrade head
Write-Host ""
Write-Host "==============================================================" -ForegroundColor Cyan
Write-Host " AI-Based Smart Privacy Document Protector is starting!" -ForegroundColor Green
Write-Host " Local URL : http://127.0.0.1:8000" -ForegroundColor White
$lanIp = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } | Select-Object -First 1 -ExpandProperty IPAddress)
if ($lanIp) {
    Write-Host " LAN URL   : http://${lanIp}:8000 (open from any laptop on same Wi-Fi)" -ForegroundColor Yellow
}
Write-Host "==============================================================" -ForegroundColor Cyan
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
Pop-Location
