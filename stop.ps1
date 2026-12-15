$ErrorActionPreference = "SilentlyContinue"

$StateDir = Join-Path $env:TEMP "siteproof-run"
$PidFile = Join-Path $StateDir "pids.json"
$Stopped = @()

if (Test-Path $PidFile) {
    $data = Get-Content $PidFile -Raw | ConvertFrom-Json
    foreach ($procId in @($data.api_pid, $data.ui_pid)) {
        if ($procId -and (Get-Process -Id ([int]$procId) -ErrorAction SilentlyContinue)) {
            Stop-Process -Id ([int]$procId) -Force -ErrorAction SilentlyContinue
            $Stopped += [int]$procId
        }
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

# Fallback: stop any remaining local listeners on ports 8000 and 8501.
foreach ($port in @(8000, 8501)) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($conn in $conns) {
        if ($conn.OwningProcess -and ($Stopped -notcontains $conn.OwningProcess)) {
            Stop-Process -Id $conn.OwningProcess -Force -ErrorAction SilentlyContinue
            $Stopped += $conn.OwningProcess
        }
    }
}

if ($Stopped.Count -gt 0) {
    Write-Host "Stopped SiteProof AI processes: $($Stopped -join ', ')"
} else {
    Write-Host "No running SiteProof AI processes found."
}
