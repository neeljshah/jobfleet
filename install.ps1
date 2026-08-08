# jobfleet installer (Windows). Run from the repo root:
#   powershell -ExecutionPolicy Bypass -File install.ps1
#
# Installs into a local venv. Touches nothing outside this folder and
# ~/.jobfleet. Nothing runs on its own after this -- you start it by hand.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "jobfleet installer" -ForegroundColor Cyan

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { throw "Python 3.10+ not found. Install it from python.org, then re-run." }
$ver = (python -c "import sys;print('%d.%d'%sys.version_info[:2])")
Write-Host "  python $ver"

if (-not (Test-Path .venv)) { python -m venv .venv }
$pip = ".\.venv\Scripts\pip.exe"
$exe = ".\.venv\Scripts\python.exe"

Write-Host "  installing dependencies..."
& $pip install --quiet --upgrade pip
& $pip install --quiet -e ".[all]"

Write-Host "  installing Chrome driver..."
& $exe -m playwright install chrome

$home_dir = Join-Path $env:USERPROFILE ".jobfleet"
New-Item -ItemType Directory -Force -Path $home_dir | Out-Null

if (-not $env:ANTHROPIC_API_KEY) {
  Write-Host ""
  Write-Host "  You need an Anthropic API key: https://console.anthropic.com"
  $key = Read-Host "  Paste it here (or press Enter to set it later)"
  if ($key) {
    [Environment]::SetEnvironmentVariable("ANTHROPIC_API_KEY", $key, "User")
    $env:ANTHROPIC_API_KEY = $key
  }
}

# Build the profile from their resume rather than making them edit YAML.
Write-Host ""
& ".\.venv\Scripts\jobfleet.exe" setup

Write-Host ""
Write-Host "Installed. From here:" -ForegroundColor Green
Write-Host "  .\.venv\Scripts\jobfleet.exe doctor       what is wired up, and what is missing"
Write-Host "  .\.venv\Scripts\jobfleet.exe login        sign in once; sessions persist"
Write-Host "  .\.venv\Scripts\jobfleet.exe run --dry    a full cycle that submits nothing"
Write-Host "  .\.venv\Scripts\jobfleet.exe dash         watch it, and stop it"
Write-Host ""
Write-Host "Stop everything at any time:  .\.venv\Scripts\jobfleet.exe stop" -ForegroundColor Yellow
