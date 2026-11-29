
$ErrorActionPreference = 'Stop'

Set-Location -LiteralPath $PSScriptRoot

$root = $PSScriptRoot

$python = Join-Path $root 'venv\Scripts\python.exe'


# ---------- Console Helpers ----------

function Info([string]$message) {
    Write-Host "[NAO] $message" -ForegroundColor Cyan
}

function Success([string]$message) {
    Write-Host "[OK] $message" -ForegroundColor Green
}

function Warning([string]$message) {
    Write-Host "[WARNING] $message" -ForegroundColor Yellow
}


# ---------- Service Definitions ----------

$services = @(
    @{
        Name = 'Discovery Server'
        Pattern = 'discovery_server.py'
        Port = 5008
        Protocol = 'UDP'
    },
    @{
        Name = 'Scenario Display'
        Pattern = 'scenario_display.py'
        Port = 5007
        Protocol = 'TCP'
    },
    @{
        Name = 'Interaction Server'
        Pattern = 'interaction_server_integrated.py'
        Port = 5005
        Protocol = 'TCP'
    },
    @{
        Name = 'FastAPI'
        Pattern = 'backend.app:app'
        Port = 8000
        Protocol = 'TCP'
    }
)


# ---------- Process Identification ----------

function Get-ProjectProcesses(
    [string]$pattern
) {

    $processes = @(
        Get-CimInstance Win32_Process
    )

    $matched = @(
        $processes | Where-Object {

            $_.CommandLine -and
            $_.ExecutablePath -eq $python -and
            $_.CommandLine.Contains($pattern)
        }
    )

    $knownIds = @{}

    foreach ($process in $matched) {

        $knownIds[
            [int]$process.ProcessId
        ] = $true
    }

    # Include child processes belonging
    # to the identified project processes.

    do {

        $changed = $false

        foreach ($process in $processes) {

            $processId = [int]$process.ProcessId

            $parentId = [int]$process.ParentProcessId

            if (
                $knownIds.ContainsKey($parentId) -and
                -not $knownIds.ContainsKey($processId)
            ) {

                $knownIds[$processId] = $true

                $changed = $true
            }
        }

    } while ($changed)

    return @(
        $processes | Where-Object {

            $knownIds.ContainsKey(
                [int]$_.ProcessId
            )
        }
    )
}


# ---------- Port Verification ----------

function Get-PortListeners(
    [int]$port,
    [string]$protocol
) {

    if ($protocol -eq 'TCP') {

        return Get-NetTCPConnection `
            -LocalPort $port `
            -State Listen `
            -ErrorAction SilentlyContinue

    } else {

        return Get-NetUDPEndpoint `
            -LocalPort $port `
            -ErrorAction SilentlyContinue
    }
}


function Wait-PortRelease(
    [int]$port,
    [string]$protocol,
    [int]$seconds = 10
) {

    $timer = [Diagnostics.Stopwatch]::StartNew()

    while ($timer.Elapsed.TotalSeconds -lt $seconds) {

        $listeners = @(
            Get-PortListeners $port $protocol
        )

        if ($listeners.Count -eq 0) {
            return $true
        }

        Start-Sleep -Milliseconds 500
    }

    return $false
}


# ---------- Session Safety Check ----------

function Get-ActiveSessions {

    $sessionPath = Join-Path `
        $root `
        'data\sessions.json'

    if (-not (Test-Path -LiteralPath $sessionPath)) {
        return
    }

    $data = Get-Content `
        -LiteralPath $sessionPath `
        -Raw | ConvertFrom-Json

    return @(
        $data.PSObject.Properties |
        Where-Object {

            $_.Value.status -eq 'active'
        } |
        ForEach-Object {

            $_.Value
        }
    )
}


# ---------- Main Shutdown ----------

try {

    Info 'Checking project services...'

    $runningServices = @()

    foreach ($service in $services) {

        $processes = @(
            Get-ProjectProcesses $service.Pattern
        )

        if ($processes.Count -gt 0) {

            $runningServices += $service
        }
    }

    if ($runningServices.Count -gt 0) {

        Write-Host ""

        Warning 'Make sure the NAO behavior has finished.'

        Warning 'Do not stop services during recording or analysis.'

        try {

            $activeSessions = @(
                Get-ActiveSessions
            )

            if ($activeSessions.Count -gt 0) {

                Warning (
                    "Stored active sessions: " +
                    $activeSessions.Count
                )

                Warning (
                    'These may include previous interrupted sessions.'
                )
            }

        } catch {

            Warning 'Could not verify saved session status.'
        }

        $answer = Read-Host `
            'Stop project services now? (Y/N)'

        if ($answer -notmatch '^(y|yes)$') {

            Info 'Shutdown cancelled.'

            exit 0
        }
    }


    # Stop services in reverse dependency order.

    foreach ($service in $services) {

        $processes = @(
            Get-ProjectProcesses $service.Pattern
        )

        if ($processes.Count -eq 0) {

            Info "$($service.Name) is not detected."

            continue
        }

        Info "Stopping $($service.Name)..."

        $matchedIds = @(
            $processes |
            ForEach-Object {

                [int]$_.ProcessId
            }
        )

        $rootProcesses = @(
            $processes |
            Where-Object {

                [int]$_.ParentProcessId -notin $matchedIds
            }
        )

        foreach ($process in $rootProcesses) {

            $processId = [int]$process.ProcessId

            $current = Get-CimInstance `
                Win32_Process `
                -Filter "ProcessId = $processId" `
                -ErrorAction SilentlyContinue

            if (
                $current -and
                $current.CreationDate -eq $process.CreationDate -and
                $current.CommandLine -eq $process.CommandLine
            ) {

                & taskkill.exe `
                    /PID $processId `
                    /T `
                    /F | Out-Host
            }
        }

        if (
            Wait-PortRelease `
                $service.Port `
                $service.Protocol `
                10
        ) {

            Success "$($service.Name) port released."

        } else {

            Warning (
                "Port $($service.Port) is still occupied."
            )
        }
    }


    # ---------- Final Verification ----------

    $allStopped = $true

    Write-Host ""
    Info 'Verifying shutdown...'

    foreach ($service in $services) {

        $listeners = @(
            Get-PortListeners `
                $service.Port `
                $service.Protocol
        )

        $remainingProcesses = @(
            Get-ProjectProcesses $service.Pattern
        )

        if (
            $listeners.Count -eq 0 -and
            $remainingProcesses.Count -eq 0
        ) {

            Success (
                "$($service.Name): stopped"
            )

        } else {

            $allStopped = $false

            Warning (
                "$($service.Name): requires inspection"
            )

            foreach ($listener in $listeners) {

                Write-Host (
                    "Port: $($service.Port) " +
                    "PID: $($listener.OwningProcess)"
                )
            }
        }
    }


    Write-Host ""

    if (-not $allStopped) {

        Warning 'Some services or ports remain active.'

        Warning 'Unverified processes were not terminated.'

        exit 1
    }

    Write-Host `
        '=====================================' `
        -ForegroundColor Green

    Write-Host `
        ' motionMate services stopped' `
        -ForegroundColor Green

    Write-Host `
        '=====================================' `
        -ForegroundColor Green

    Write-Host 'Saved session data was not deleted.'

    Write-Host 'Ollama was left running.'

    exit 0

} catch {

    Write-Host `
        "[ERROR] $($_.Exception.Message)" `
        -ForegroundColor Red

    exit 1
}
