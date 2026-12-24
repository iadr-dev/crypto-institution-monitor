<#
.SYNOPSIS
  Start the whale monitor: one process serves the API, Telegram bot, web dashboard (/) and mobile app (/m/).
.EXAMPLE
  .\scripts\start.ps1              # live data
  .\scripts\start.ps1 -Demo        # simulated data, no Hyperliquid API calls
  .\scripts\start.ps1 -Dev -Port 8080
#>
param(
    [switch]$Demo,   # simulated data (overrides DEMO_MODE in .env)
    [switch]$Dev,    # auto-reload when backend code changes
    [int]$Port = $(if ($env:PORT) { [int]$env:PORT } else { 8000 })
)
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Error "uv is not installed. See https://docs.astral.sh/uv/getting-started/installation/"
}
if (-not (Test-Path (Join-Path $Root ".env"))) {
    Write-Host "Note: no .env found. Copy .env.example to .env to configure Telegram. Starting with defaults."
}
if ($Demo) { $env:DEMO_MODE = "true" }

$UvicornArgs = @("app.main:app", "--host", "0.0.0.0", "--port", $Port, "--workers", "1")
if ($Dev) { $UvicornArgs += @("--reload", "--reload-dir", (Join-Path $Root "backend\app")) }

Push-Location (Join-Path $Root "backend")
try {
    uv sync --locked --no-build --quiet
    if ($LASTEXITCODE -ne 0) { throw "uv sync failed" }

    Write-Host "Dashboard:  http://localhost:$Port/"
    Write-Host "Mobile app: http://localhost:$Port/m/"
    Write-Host "Health:     http://localhost:$Port/api/health"
    Write-Host "Press Ctrl+C to stop."
    uv run --no-sync uvicorn @UvicornArgs
}
finally {
    Pop-Location
}
