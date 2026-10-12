[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$terminalRoot=Join-Path $env:APPDATA 'MetaQuotes\Terminal'
$installPath='C:\Program Files (x86)\Swissquote Bank MT4 Client Terminal'
$matches=Get-ChildItem -LiteralPath $terminalRoot -Directory | Where-Object {
  $origin=Join-Path $_.FullName 'origin.txt'
  (Test-Path -LiteralPath $origin) -and ((Get-Content -LiteralPath $origin -Raw).Trim() -eq $installPath)
}
if(@($matches).Count -ne 1){throw "Expected one Swissquote data directory; found $(@($matches).Count)."}
$source=Join-Path $PSScriptRoot 'ProjectAI_ClosedBars.mq4'
$destination=Join-Path $matches[0].FullName 'MQL4\Experts\ProjectAI_ClosedBars.mq4'
$compiler=Join-Path $installPath 'metaeditor.exe'; $log=Join-Path $PSScriptRoot 'compile.log'
Copy-Item -LiteralPath $source -Destination $destination -Force
$args="/compile:`"$destination`" /log:`"$log`""
$null=Start-Process -FilePath $compiler -ArgumentList $args -Wait -PassThru -WindowStyle Hidden
if(-not (Test-Path -LiteralPath $log)){throw 'MetaEditor did not create a compile log.'}
if((Get-Content -LiteralPath $log -Raw) -notmatch '0 error'){throw "Compilation failed; review $log"}
Write-Host "Installed and compiled: $destination"
Write-Host 'MT4 was not restarted. Refresh Navigator and attach ProjectAI_ClosedBars to one chart.'
