param([ValidateRange(1, 65535)][int]$Port = 8780)
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$researchRoot = Join-Path $repoRoot 'research-ui'
$pythonExe = Join-Path $repoRoot 'runtime\venvs\research\Scripts\python.exe'
$logRoot = Join-Path $repoRoot 'runtime\logs'
$listenPort = $Port
$serverScript = Join-Path $researchRoot 'server.py'

if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    throw "Research Python environment is missing: $pythonExe. Create runtime/venvs/research before starting the workbench."
}
& $pythonExe -X utf8 -c 'import pandas, pyarrow'
if ($LASTEXITCODE -ne 0) { throw "Research Python environment failed dependency validation: $pythonExe" }

$listeners = @(Get-NetTCPConnection -LocalPort $listenPort -State Listen -ErrorAction SilentlyContinue)
if ($listeners.Count -gt 0) {
    $owners = ($listeners | ForEach-Object OwningProcess | Sort-Object -Unique) -join ', '
    throw "Port $listenPort is already occupied by process id(s) $owners. Inspect the existing listener before starting another server."
}

New-Item -ItemType Directory -Force -Path $logRoot | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$stdoutLog = Join-Path $logRoot "research-ui-$stamp.stdout.log"
$stderrLog = Join-Path $logRoot "research-ui-$stamp.stderr.log"
$pidFile = Join-Path $logRoot 'research-ui.pid'
$launcherPidFile = Join-Path $logRoot 'research-ui.launcher.pid'
$server = Start-Process -FilePath $pythonExe `
    -ArgumentList @('-X', 'utf8', $serverScript, '--port', "$listenPort") `
    -WorkingDirectory $researchRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput $stdoutLog `
    -RedirectStandardError $stderrLog `
    -PassThru

$deadline = (Get-Date).AddSeconds(20)
$listener = $null
do {
    $listeners = @(Get-NetTCPConnection -LocalPort $listenPort -State Listen -ErrorAction SilentlyContinue)
    foreach ($candidate in $listeners) {
        $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $($candidate.OwningProcess)" -ErrorAction SilentlyContinue
        $command = [string]$processInfo.CommandLine
        $ownsServer = $false
        $portMatches = ($command -match "(?i)--port\s+$listenPort(?!\d)") -or
            ($command -match "(?i)--port\s+`"$listenPort`"(?!\d)")
        if ($processInfo -and $command.IndexOf($serverScript, [StringComparison]::OrdinalIgnoreCase) -ge 0 -and $portMatches) {
            $ownsServer = ($candidate.OwningProcess -eq $server.Id) -or ($processInfo.ParentProcessId -eq $server.Id)
        }
        if ($ownsServer) { $listener = $candidate; break }
        throw "Port $listenPort was claimed by unrelated process id $($candidate.OwningProcess); startup stopped without terminating it."
    }
    if ($listener) { break }
    $launcherAlive = Get-Process -Id $server.Id -ErrorAction SilentlyContinue
    if (-not $launcherAlive -and $listeners.Count -eq 0) {
        throw "Research server launcher exited without binding port $listenPort. See $stderrLog"
    }
    Start-Sleep -Milliseconds 250
} while ((Get-Date) -lt $deadline)

if (-not $listener) { throw "Research server did not bind port $listenPort. See $stderrLog" }
$baseUrl = "http://127.0.0.1:$listenPort"
$page = Invoke-WebRequest -Uri "$baseUrl/" -TimeoutSec 10 -UseBasicParsing
if ($page.StatusCode -ne 200) { throw "Research home page returned HTTP $($page.StatusCode). See $stderrLog" }
$catalog = Invoke-RestMethod -Uri "$baseUrl/api/catalog" -TimeoutSec 20
if ($null -eq $catalog.contracts -or $null -eq $catalog.timeframes) { throw "Research catalog response is incomplete. See $stderrLog" }
Set-Content -LiteralPath $pidFile -Value $listener.OwningProcess -Encoding ascii
Set-Content -LiteralPath $launcherPidFile -Value $server.Id -Encoding ascii
Write-Output "Research workbench started at $baseUrl/ (server PID $($listener.OwningProcess), launcher PID $($server.Id))."
Write-Output "HTTP home and catalog checks passed; catalog contains $(@($catalog.contracts).Count) contracts."
Write-Output "Logs: $stdoutLog and $stderrLog"
