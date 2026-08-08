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

# Personal profile scaffold
$name = Read-Host "Your first name (used to name your profile file)"
if ([string]::IsNullOrWhiteSpace($name)) { $name = "me" }
$slug = ($name.ToLower() -replace '[^a-z0-9]', '')
$dest = "profiles\$slug.yaml"
if (-not (Test-Path $dest)) {
  Copy-Item "profiles\example.yaml" $dest
  Write-Host "  created $dest" -ForegroundColor Green
}

if (-not $env:ANTHROPIC_API_KEY) {
  $key = Read-Host "Anthropic API key (from console.anthropic.com, blank to skip)"
  if ($key) {
    [Environment]::SetEnvironmentVariable("ANTHROPIC_API_KEY", $key, "User")
    $env:ANTHROPIC_API_KEY = $key
  }
}
[Environment]::SetEnvironmentVariable("JOBFLEET_PROFILE", $slug, "User")
$env:JOBFLEET_PROFILE = $slug

Write-Host ""
Write-Host "Done. Next:" -ForegroundColor Green
Write-Host "  1. Edit $dest  (resume path, what you want, your canned answers)"
Write-Host "  2. .\.venv\Scripts\jobfleet.exe doctor"
Write-Host "  3. .\.venv\Scripts\jobfleet.exe login     (sign in once, sessions persist)"
Write-Host "  4. .\.venv\Scripts\jobfleet.exe dash      (control panel + stop button)"
Write-Host "  5. .\.venv\Scripts\jobfleet.exe run"
Write-Host ""
Write-Host "Stop everything at any time:  .\.venv\Scripts\jobfleet.exe stop" -ForegroundColor Yellow
