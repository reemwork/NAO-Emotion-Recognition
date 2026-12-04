# Responsible: Reem
# This file starts all the services needed for our nao project.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = ".\venv\Scripts\python.exe"

# enter nao ip
$env:NAO_IP = Read-Host "Enter NAO IP"

if (-not $env:NAO_IP) {
    throw "NAO IP is required."
}

# check ssh connection
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=5 "nao@$env:NAO_IP" hostname

if ($LASTEXITCODE -ne 0) {
    throw "Could not connect to NAO using SSH."
}

# check if the ports are already used
foreach ($port in @(8000, 5005, 5007)) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $port is already in use."
    }
}

if (Get-NetUDPEndpoint -LocalPort 5008 -ErrorAction SilentlyContinue) {
    throw "Port 5008 is already in use."
}

# start ollama
try {
    Invoke-RestMethod "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 | Out-Null
} catch {
    Start-Process ollama -ArgumentList "serve"
    Start-Sleep -Seconds 5
}

# start the backend
Start-Process $python -ArgumentList "-u -m uvicorn backend.app:app --port 8000"

# wait for the backend
$ready = $false

for ($i = 0; $i -lt 90; $i++) {
    try {
        $result = Invoke-RestMethod "http://127.0.0.1:8000/" -TimeoutSec 2
        if ($result.status -eq "online") {
            $ready = $true
            break
        }
    } catch {}

    Start-Sleep -Seconds 2
}

if (-not $ready) {
    throw "Backend failed to start."
}

# start the other services
Start-Process $python -ArgumentList "-u interaction_server_integrated.py"
Start-Process $python -ArgumentList "-u scenario_display.py"
Start-Process $python -ArgumentList "-u discovery_server.py"

Write-Host "Services launched. Check their windows before starting NAO." -ForegroundColor Green