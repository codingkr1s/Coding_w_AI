# Starts Wingman on Windows (PowerShell). Same options as start.sh:
#   .\start.ps1            build the UI once and serve everything on http://localhost:8000
#   .\start.ps1 -Port 8010        use another port when 8000 is taken
#   .\start.ps1 -Dev       hot reload: API on :8000, UI on http://localhost:5173
#   .\start.ps1 -Mock      agents answer with canned demo data (no API key needed; clearly labelled mock)
#   .\start.ps1 -AllowUnsandboxed   run generated tests directly on this machine when Docker is unavailable
param([switch]$Dev, [switch]$Mock, [switch]$AllowUnsandboxed, [int]$Port = 8000)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if ($Mock) { $env:WINGMAN_LLM = "mock" }
if ($AllowUnsandboxed) { $env:WINGMAN_ALLOW_UNSANDBOXED = "1"; Write-Warning "Generated tests will run UNSANDBOXED on this machine." }

$dockerOk = $false
if (Get-Command docker -ErrorAction SilentlyContinue) { docker info *> $null; $dockerOk = ($LASTEXITCODE -eq 0) }
if ($dockerOk) {
  docker compose -f infra/docker-compose.yml up -d | Out-Null
  Write-Host "PlantUML server on http://localhost:18080"
  docker image inspect wingman-sandbox:1 *> $null
  if ($LASTEXITCODE -ne 0) { Write-Host "Building the test sandbox image (first run only)..."; docker build -t wingman-sandbox:1 infra/sandbox }
} else {
  Write-Warning "Docker is not running: diagrams fall back to the public plantuml.com server and tests cannot run in the sandbox."
}

$py = Join-Path $PSScriptRoot "backend\.venv\Scripts\python.exe"   # absolute: the dev server starts from another folder
if (-not (Test-Path $py)) {
  Write-Host "Creating the Python environment (first run only)..."
  python -m venv backend\.venv
  & $py -m pip install -q --upgrade pip
  & $py -m pip install -q -e "./backend[dev]"
}
if (-not (Test-Path "frontend\node_modules")) { Push-Location frontend; npm install --no-audit --no-fund; Pop-Location }
if ($env:WINGMAN_LLM -eq "mock") { Write-Host "Mock mode: no LLM calls are made" }

if ($Dev) {
  $api = Start-Process -PassThru -NoNewWindow -WorkingDirectory backend $py -ArgumentList "-m", "uvicorn", "wingman.main:app", "--reload", "--port", "$Port"
  try { Write-Host "Wingman (dev) on http://localhost:5173"; Push-Location frontend; npm run dev } finally { Pop-Location; Stop-Process -Id $api.Id -ErrorAction SilentlyContinue }
} else {
  Push-Location frontend; npm run build | Out-Null; Pop-Location
  Write-Host "Wingman on http://localhost:$Port"
  Set-Location backend
  & $py -m uvicorn wingman.main:app --port $Port
}
