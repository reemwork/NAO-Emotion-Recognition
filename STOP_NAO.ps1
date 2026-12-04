# Responsible: Reem
# This file stops our nao project services.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = (Join-Path $PSScriptRoot "venv\Scripts\python.exe")

# make sure the session is finished
$answer = Read-Host "Did the NAO session finish? (Y/N)"

if ($answer -notmatch "^(y|yes)$") {
    Write-Host "Shutdown cancelled."
    exit
}

# our project services
$services = @(
    "discovery_server.py",
    "scenario_display.py",
    "interaction_server_integrated.py",
    "backend.app:app"
)

# stop only our project processes
foreach ($service in $services) {
    $processes = Get-CimInstance Win32_Process | Where-Object {
        $_.ExecutablePath -eq $python -and
        $_.CommandLine -and
        $_.CommandLine.Contains($service)
    }

    foreach ($process in $processes) {
        taskkill.exe /PID $process.ProcessId /T /F

        if ($LASTEXITCODE -ne 0) {
            Write-Warning "Could not stop $service"
        }
    }
}

Write-Host "Shutdown finished. Check any warnings." -ForegroundColor Green
Write-Host "Session data is saved."
Write-Host "Ollama is still running."