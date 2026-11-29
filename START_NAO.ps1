
param(
    [string]$NaoIP = '',
    [int]$BackendPort = 8000
)

$ErrorActionPreference = 'Stop'

Set-Location -LiteralPath $PSScriptRoot

$root = $PSScriptRoot

$python = Join-Path $root 'venv\Scripts\python.exe'

$logDir = Join-Path $root 'data\startup_logs'

$configPath = Join-Path $root 'nao_connection.json'

$startedProcesses = @()

New-Item `
    -ItemType Directory `
    -Force `
    -Path $logDir | Out-Null


# ---------- Console Helpers ----------

function Info([string]$message) {
    Write-Host "[NAO] $message" -ForegroundColor Cyan
}

function Success([string]$message) {
    Write-Host "[OK] $message" -ForegroundColor Green
}

function Fail([string]$message) {
    throw $message
}


# ---------- Network Checks ----------

function Valid-IPv4([string]$value) {

    $parsed = $null

    return (
        [Net.IPAddress]::TryParse(
            $value,
            [ref]$parsed
        ) -and
        $parsed.AddressFamily -eq
            [Net.Sockets.AddressFamily]::InterNetwork -and
        $value -match '^\d{1,3}(\.\d{1,3}){3}$'
    )
}


function Test-TcpPort(
    [string]$address,
    [int]$port,
    [int]$timeout = 2000
) {

    $client = New-Object Net.Sockets.TcpClient

    try {

        $async = $client.BeginConnect(
            $address,
            $port,
            $null,
            $null
        )

        if (-not $async.AsyncWaitHandle.WaitOne(
            $timeout,
            $false
        )) {
            return $false
        }

        $client.EndConnect($async)

        return $true

    } catch {

        return $false

    } finally {

        $client.Close()
    }
}


function Test-NaoAddress([string]$address) {

    if (-not (Valid-IPv4 $address)) {
        return $false
    }

    if (-not (Test-TcpPort $address 22)) {
        return $false
    }

    if (-not (Test-TcpPort $address 9559)) {
        return $false
    }

    return $true
}


# ---------- Automatic NAO Detection ----------

function Detect-NaoAddress {

    $candidates = New-Object `
        System.Collections.Generic.List[string]

    if ($NaoIP) {
        [void]$candidates.Add($NaoIP.Trim())
    }

    if ($env:NAO_IP) {
        [void]$candidates.Add($env:NAO_IP.Trim())
    }

    if (Test-Path -LiteralPath $configPath) {

        try {

            $saved = Get-Content `
                -LiteralPath $configPath `
                -Raw | ConvertFrom-Json

            if ($saved.nao_ip) {

                [void]$candidates.Add(
                    [string]$saved.nao_ip
                )
            }

        } catch {

            Info 'Saved configuration could not be read.'
        }
    }

    foreach (
        $candidate in (
            $candidates | Select-Object -Unique
        )
    ) {

        Info "Checking NAO at $candidate ..."

        if (Test-NaoAddress $candidate) {
            return $candidate
        }
    }

    # Try the local hostname only when
    # saved addresses are unavailable.

    try {

        foreach (
            $address in
            [Net.Dns]::GetHostAddresses('nao.local')
        ) {

            if (
                $address.AddressFamily -eq
                [Net.Sockets.AddressFamily]::InterNetwork
            ) {

                $candidate = $address.IPAddressToString

                if (Test-NaoAddress $candidate) {
                    return $candidate
                }
            }
        }

    } catch { }

    Write-Host `
        'NAO was not found automatically.' `
        -ForegroundColor Yellow

    for ($attempt = 1; $attempt -le 3; $attempt++) {

        $answer = Read-Host `
            'Enter NAO IPv4 address (blank to cancel)'

        if ([string]::IsNullOrWhiteSpace($answer)) {
            Fail 'Startup cancelled.'
        }

        $answer = $answer.Trim()

        if (Test-NaoAddress $answer) {
            return $answer
        }

        Write-Host `
            'NAO SSH or NAOqi port is unavailable.' `
            -ForegroundColor Yellow
    }

    Fail 'Could not connect to NAO.'
}


# ---------- SSH Authentication ----------

function Confirm-NaoSSH([string]$address) {

    Info 'Checking passwordless SSH authentication...'

    $ssh = Get-Command ssh.exe -ErrorAction SilentlyContinue

    if (-not $ssh) {
        Fail 'OpenSSH client is not installed.'
    }

    & $ssh.Source `
        -o BatchMode=yes `
        -o StrictHostKeyChecking=yes `
        -o ConnectTimeout=5 `
        "nao@$address" `
        "hostname"

    if ($LASTEXITCODE -ne 0) {

        Fail (
            "SSH authentication failed. " +
            "Verify the robot host key manually using: " +
            "ssh nao@$address"
        )
    }

    Success 'Passwordless SSH verified.'
}


# ---------- HTTP Readiness ----------

function Wait-Http(
    [string]$url,
    [int]$seconds
) {

    $timer = [Diagnostics.Stopwatch]::StartNew()

    while ($timer.Elapsed.TotalSeconds -lt $seconds) {

        try {

            $response = Invoke-WebRequest `
                -Uri $url `
                -TimeoutSec 3 `
                -UseBasicParsing

            if (
                $response.StatusCode -ge 200 -and
                $response.StatusCode -lt 300
            ) {
                return $true
            }

        } catch { }

        Start-Sleep -Seconds 1
    }

    return $false
}


# ---------- Process Management ----------

function Show-Logs([string]$name) {

    foreach ($suffix in @('out', 'err')) {

        $path = Join-Path `
            $logDir `
            "$name.$suffix.log"

        if (Test-Path -LiteralPath $path) {

            Write-Host ""
            Write-Host "--- $name.$suffix.log ---"

            Get-Content `
                -LiteralPath $path `
                -Tail 25
        }
    }
}


function Start-ManagedProcess(
    [string]$exe,
    [string[]]$arguments,
    [string]$name
) {

    $process = Start-Process `
        -FilePath $exe `
        -ArgumentList $arguments `
        -WorkingDirectory $root `
        -RedirectStandardOutput (
            Join-Path $logDir "$name.out.log"
        ) `
        -RedirectStandardError (
            Join-Path $logDir "$name.err.log"
        ) `
        -PassThru

    $script:startedProcesses += $process

    return $process
}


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


function Test-ProcessOwnership(
    [int]$ownerId,
    [int]$rootId
) {

    $currentId = $ownerId

    $visited = @{}

    while ($currentId -gt 0) {

        if ($currentId -eq $rootId) {
            return $true
        }

        if ($visited.ContainsKey($currentId)) {
            break
        }

        $visited[$currentId] = $true

        $item = Get-CimInstance `
            Win32_Process `
            -Filter "ProcessId = $currentId" `
            -ErrorAction SilentlyContinue

        if (-not $item) {
            break
        }

        $currentId = [int]$item.ParentProcessId
    }

    return $false
}


function Wait-Service(
    $process,
    [int]$port,
    [string]$protocol,
    [int]$seconds = 30
) {

    $timer = [Diagnostics.Stopwatch]::StartNew()

    while ($timer.Elapsed.TotalSeconds -lt $seconds) {

        $listeners = @(
            Get-PortListeners $port $protocol
        )

        foreach ($listener in $listeners) {

            if (
                Test-ProcessOwnership `
                    $listener.OwningProcess `
                    $process.Id
            ) {
                return $true
            }
        }

        $process.Refresh()

        if ($process.HasExited) {
            return $false
        }

        Start-Sleep -Milliseconds 500
    }

    return $false
}


function Stop-StartedProcesses {

    foreach (
        $process in $script:startedProcesses
    ) {

        try {

            $process.Refresh()

            if (-not $process.HasExited) {

                & taskkill.exe `
                    /PID $process.Id `
                    /T `
                    /F 2>$null | Out-Null
            }

        } catch { }
    }
}


# ---------- Main Startup ----------

try {

    Info "Project: $root"

    if ($BackendPort -ne 8000) {
        Fail 'Backend currently requires port 8000.'
    }

    $requiredFiles = @(
        $python,
        (Join-Path $root 'backend\app.py'),
        (Join-Path $root 'interaction_server_integrated.py'),
        (Join-Path $root 'scenario_display.py'),
        (Join-Path $root 'discovery_server.py')
    )

    foreach ($required in $requiredFiles) {

        if (-not (Test-Path -LiteralPath $required)) {
            Fail "Required file not found: $required"
        }
    }


    # ---------- Physical NAO ----------

    $selectedIP = Detect-NaoAddress

    Success "NAO detected at $selectedIP"

    Success 'SSH port 22 reachable.'

    Success 'NAOqi port 9559 reachable.'

    Confirm-NaoSSH $selectedIP

    $env:NAO_IP = $selectedIP

    $env:PYTHONUNBUFFERED = '1'

    @{
        nao_ip = $selectedIP
    } |
        ConvertTo-Json |
        Set-Content `
            -LiteralPath $configPath `
            -Encoding UTF8


    # ---------- Service Definitions ----------

    $services = @(
        @{
            Name = 'Interaction Server'
            Script = 'interaction_server_integrated.py'
            Port = 5005
            Protocol = 'TCP'
        },
        @{
            Name = 'Scenario Display'
            Script = 'scenario_display.py'
            Port = 5007
            Protocol = 'TCP'
        },
        @{
            Name = 'Discovery Server'
            Script = 'discovery_server.py'
            Port = 5008
            Protocol = 'UDP'
        }
    )

    # Reject occupied project ports before
    # starting additional processes.

    foreach ($service in $services) {

        if (
            Get-PortListeners `
                $service.Port `
                $service.Protocol
        ) {

            Fail (
                "Port $($service.Port) is already in use. " +
                "Stop the previous service first."
            )
        }
    }


    # ---------- Ollama ----------

    $ollamaUrl = 'http://127.0.0.1:11434/api/tags'

    if (-not (Wait-Http $ollamaUrl 2)) {

        $command = Get-Command `
            ollama.exe `
            -ErrorAction SilentlyContinue

        $exe = if ($command) {

            $command.Source

        } else {

            Join-Path `
                $env:LOCALAPPDATA `
                'Programs\Ollama\ollama.exe'
        }

        if (-not (Test-Path -LiteralPath $exe)) {
            Fail 'Ollama executable not found.'
        }

        Info 'Starting Ollama...'

        $ollamaProcess = Start-ManagedProcess `
            -exe $exe `
            -arguments @('serve') `
            -name 'ollama'
    }

    if (-not (Wait-Http $ollamaUrl 60)) {

        Show-Logs 'ollama'

        Fail 'Ollama is unavailable.'
    }

    $tags = Invoke-RestMethod `
        -Uri $ollamaUrl `
        -TimeoutSec 10

    $names = @(
        $tags.models |
            ForEach-Object { $_.name }
    )

    if ('qwen2.5vl:3b' -notin $names) {

        Fail (
            'Required model missing. Run: ' +
            'ollama pull qwen2.5vl:3b'
        )
    }

    Success 'Ollama running; Qwen model available.'


    # ---------- FastAPI ----------

    $backendUrl = 'http://127.0.0.1:8000/'

    if (Get-PortListeners 8000 'TCP') {

        Fail (
            'Port 8000 is already in use. ' +
            'Stop the previous backend before startup.'
        )
    }

    Info 'Starting FastAPI...'

    $backendProcess = Start-ManagedProcess `
        -exe $python `
        -arguments @(
            '-u',
            '-m',
            'uvicorn',
            'backend.app:app',
            '--host',
            '127.0.0.1',
            '--port',
            '8000'
        ) `
        -name 'fastapi'

    if (-not (
        Wait-Service $backendProcess 8000 'TCP' 180
    )) {

        Show-Logs 'fastapi'

        Fail 'FastAPI failed to start or bind its port.'
    }

    if (-not (Wait-Http $backendUrl 20)) {

        Show-Logs 'fastapi'

        Fail 'FastAPI is not responding.'
    }

    $health = Invoke-RestMethod `
        -Uri $backendUrl `
        -TimeoutSec 10

    if ($health.status -ne 'online') {

        Fail 'Unexpected backend health response.'
    }

    $schema = Invoke-RestMethod `
        -Uri 'http://127.0.0.1:8000/openapi.json' `
        -TimeoutSec 10

    $requiredRoutes = @(
        '/api/session/start',
        '/api/session/end',
        '/api/audio/evaluate',
        '/api/camera/session-frame',
        '/api/facial/evaluate'
    )

    $registeredRoutes = @(
        $schema.paths.PSObject.Properties.Name
    )

    foreach ($route in $requiredRoutes) {

        if ($route -notin $registeredRoutes) {
            Fail "Required API route missing: $route"
        }
    }

    Success 'FastAPI ready.'


    # ---------- Project Services ----------

    foreach ($service in $services) {

        Info "Starting $($service.Name)..."

        $process = Start-ManagedProcess `
            -exe $python `
            -arguments @(
                '-u',
                $service.Script
            ) `
            -name $service.Script

        $ready = Wait-Service `
            $process `
            $service.Port `
            $service.Protocol `
            30

        if (-not $ready) {

            Show-Logs $service.Script

            Fail "$($service.Name) failed to start."
        }

        Success "$($service.Name) ready."
    }


    # ---------- Startup Complete ----------

    Write-Host ""

    Write-Host `
        "=====================================" `
        -ForegroundColor Green

    Write-Host `
        " motionMate MVP is ready" `
        -ForegroundColor Green

    Write-Host `
        "=====================================" `
        -ForegroundColor Green

    Write-Host "NAO IP: $selectedIP"

    Write-Host "All services are running."

    Write-Host "Connect to NAO in Choregraphe."

    Write-Host "Start the behavior when ready."

    Write-Host "Logs: $logDir"

    exit 0

} catch {

    Write-Host ""

    Write-Host `
        "[ERROR] $($_.Exception.Message)" `
        -ForegroundColor Red

    Info 'Cleaning up newly started services...'

    Stop-StartedProcesses

    Write-Host `
        "Check startup logs: $logDir" `
        -ForegroundColor Yellow

    exit 1
}
