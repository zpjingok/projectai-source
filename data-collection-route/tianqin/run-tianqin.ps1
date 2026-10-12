param([Alias('ArgsForProbe')][string[]]$ArgsForIndex = @('--help'))
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$python = Join-Path $root 'runtime\venvs\collectors\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw "Collector runtime is missing: $python" }
$status = 0
Push-Location $PSScriptRoot
try { & $python .\index_pipeline.py @ArgsForIndex; $status = $LASTEXITCODE } finally { Pop-Location }
exit $status
