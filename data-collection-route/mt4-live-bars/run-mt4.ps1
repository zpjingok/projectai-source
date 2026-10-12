param([switch]$Watch, [string[]]$ExtraArgs)
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$python = Join-Path $projectRoot 'runtime\venvs\collectors\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw "Collector runtime is missing: $python" }
$argsToPass = @()
if ($Watch) { $argsToPass += '--watch' }
if ($ExtraArgs) { $argsToPass += $ExtraArgs }
if ($argsToPass.Count -eq 0) { $argsToPass = @('--help') }
$status = 0
Push-Location $PSScriptRoot
try { & $python .\collector.py @argsToPass; $status = $LASTEXITCODE } finally { Pop-Location }
exit $status
