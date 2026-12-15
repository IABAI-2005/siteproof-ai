$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = "C:\Python315\python.exe"
$StateDir = Join-Path $env:TEMP "siteproof-run"
$PidFile = Join-Path $StateDir "pids.json"

if (-not (Test-Path $Python)) {
    throw "Python interpreter not found at $Python"
}

New-Item -ItemType Directory -Path $StateDir -Force | Out-Null

# Stop any previously tracked instances so re-running run.ps1 is idempotent.
if (Test-Path $PidFile) {
    try {
        $prev = Get-Content $PidFile -Raw | ConvertFrom-Json
        foreach ($procId in @($prev.api_pid, $prev.ui_pid)) {
            if ($procId) {
                Stop-Process -Id ([int]$procId) -Force -ErrorAction SilentlyContinue
            }
        }
    } catch {
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

# Seed the project database (and refresh placeholder seed data if an older DB exists).
$SeedCode = @'
from app.api.main import ensure_seed_project
from app.config import Settings
from app.db.database import connect
from app.db.repository import Repository
from app.domain.models import BOQItem, ContractClause, Project
from app.ingestion.indexer import index_project
from data.seed_project.seed import build_seed_payload

settings = Settings()
repo = Repository(connect(settings.database_path))
try:
    project_data, clause_rows, boq_rows = build_seed_payload()
    existing = repo.get_project(project_data['project_id'])
    if existing is None:
        ensure_seed_project(repo, chroma_path=settings.chroma_path)
    elif existing.name != project_data['name']:
        index_project(
            Project(**project_data),
            [ContractClause(**row) for row in clause_rows],
            [BOQItem(**row) for row in boq_rows],
            repo,
            chroma_path=settings.chroma_path,
        )
finally:
    repo.connection.close()
'@

Push-Location $Root
try {
    & $Python -c $SeedCode
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to initialize seed project database."
    }
} finally {
    Pop-Location
}

$ApiOut = Join-Path $StateDir "api.out.log"
$ApiErr = Join-Path $StateDir "api.err.log"
$UiOut = Join-Path $StateDir "ui.out.log"
$UiErr = Join-Path $StateDir "ui.err.log"

$ApiProc = Start-Process -FilePath $Python `
    -ArgumentList @("-m", "uvicorn", "app.api.main:app", "--host", "127.0.0.1", "--port", "8000") `
    -WorkingDirectory $Root `
    -WindowStyle Hidden `
    -RedirectStandardOutput $ApiOut `
    -RedirectStandardError $ApiErr `
    -PassThru

$UiProc = Start-Process -FilePath $Python `
    -ArgumentList @("-m", "streamlit", "run", "ui/streamlit_app.py", "--server.port", "8501", "--server.headless", "true") `
    -WorkingDirectory $Root `
    -WindowStyle Hidden `
    -RedirectStandardOutput $UiOut `
    -RedirectStandardError $UiErr `
    -PassThru

@{
    api_pid = $ApiProc.Id
    ui_pid  = $UiProc.Id
} | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8

function Wait-Http200 {
    param([string]$Url, [int]$TimeoutSeconds = 25)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($resp.StatusCode -eq 200) {
                return $true
            }
        } catch {
        }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

$ApiUrl = "http://127.0.0.1:8000/docs"
$UiUrl = "http://localhost:8501"

if (-not (Wait-Http200 -Url $ApiUrl)) {
    throw "FastAPI did not respond with HTTP 200 at $ApiUrl. Check $ApiErr"
}
if (-not (Wait-Http200 -Url $UiUrl)) {
    throw "Streamlit did not respond with HTTP 200 at $UiUrl. Check $UiErr"
}

Write-Host "SiteProof AI is running:"
Write-Host "  FastAPI docs : $ApiUrl"
Write-Host "  Streamlit UI : $UiUrl"
