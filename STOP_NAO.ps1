$ErrorActionPreference = 'Stop'

Set-Location -LiteralPath $PSScriptRoot

$root = $PSScriptRoot
$python = Join-Path $root 'venv\Scripts\python.exe'

$services = @(
    'discovery_server.py',
    'scenario_display.py',
    'interaction_server_integrated.py',
    'backend.app:app'
)

$processes = Get-CimInstance Win32_Process |
    Where-Object {
        $_.ExecutablePath -eq $python
    }

foreach ($service in $services) {
    $matched = $processes | Where-Object {
        $_.CommandLine -and
        $_.CommandLine.Contains($service)
    }

    foreach ($process in $matched) {
        Write-Host "Stopping $service..." -ForegroundColor Cyan

        Stop-Process -Id $process.ProcessId `
            -ErrorAction SilentlyContinue
    }
}

Write-Host ""
Write-Host "Project services stopped." -ForegroundColor Green
Write-Host "Saved session data was not deleted."