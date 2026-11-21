param(
  [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path,
  [string]$ReleaseRoot = (Join-Path (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path 'releases\strategy-research-workbench'),
  [string[]]$SelectPaths
)
$ErrorActionPreference = 'Stop'
$projectInputFull = [IO.Path]::GetFullPath($ProjectRoot)
$projectResolved = (Resolve-Path -LiteralPath $ProjectRoot).Path
$projectBoundary = [IO.Path]::GetPathRoot($projectInputFull).TrimEnd('\')
$projectCursor = $projectBoundary
foreach ($part in ($projectInputFull.Substring($projectBoundary.Length).TrimStart('\') -split '[\\/]')) {
  if (-not $part) { continue }
  $projectCursor = Join-Path $projectCursor $part
  if (Test-Path -LiteralPath $projectCursor) {
    $item = Get-Item -LiteralPath $projectCursor -Force
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw "Reparse point in ProjectRoot path: $projectCursor" }
  }
}
$allowedReleaseRoots = @(
  [IO.Path]::GetFullPath((Join-Path $projectResolved 'releases\strategy-research-workbench')),
  [IO.Path]::GetFullPath((Join-Path $projectResolved 'rt'))
)
$releaseInputFull = [IO.Path]::GetFullPath($ReleaseRoot)
$releaseCursor = [IO.Path]::GetPathRoot($releaseInputFull).TrimEnd('\')
foreach ($part in ($releaseInputFull.Substring($releaseCursor.Length).TrimStart('\') -split '[\\/]')) {
  if (-not $part) { continue }
  $releaseCursor = Join-Path $releaseCursor $part
  if (Test-Path -LiteralPath $releaseCursor) {
    $item = Get-Item -LiteralPath $releaseCursor -Force
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw "Reparse point in ReleaseRoot path: $releaseCursor" }
  }
}
$releaseResolved = [IO.Path]::GetFullPath((Resolve-Path -LiteralPath $ReleaseRoot).Path)
if (-not ($allowedReleaseRoots | Where-Object { [string]::Equals($_, $releaseResolved, [StringComparison]::OrdinalIgnoreCase) })) {
  throw "ReleaseRoot must resolve to releases/strategy-research-workbench or rt under ProjectRoot: $releaseResolved"
}
$relativeFiles = @(
  'research-ui/post_entry_evolution.py',
  'research-ui/__init__.py','research-ui/data_adapter.py','research-ui/evolution.py','research-ui/frozen_datasets.py','research-ui/snapshot_resolver.py','research-ui/ma_annotations.py','research-ui/exit_measurements.py','research-ui/exit_review.py','research-ui/saved_annotation_geometry.py',
  'research-ui/aesthetic/__init__.py','research-ui/aesthetic/api.py','research-ui/aesthetic/candidates.py','research-ui/aesthetic/candidate_cache.py','research-ui/aesthetic/source_cache.py','research-ui/aesthetic/training_cache.py','research-ui/aesthetic/candle_templates.py','research-ui/aesthetic/captures.py','research-ui/aesthetic/combinations.py','research-ui/aesthetic/drawings.py','research-ui/aesthetic/dynamic_roles.py','research-ui/aesthetic/evaluation.py','research-ui/aesthetic/features.py','research-ui/aesthetic/k_evidence.py','research-ui/aesthetic/k_workers.py','research-ui/aesthetic/lab.py','research-ui/aesthetic/labels.py','research-ui/aesthetic/recognition.py','research-ui/aesthetic/report.py','research-ui/aesthetic/scorer.py','research-ui/aesthetic/seeds.py','research-ui/aesthetic/workspace.py',
  'research-ui/continuous_migration.py','research-ui/scripts/migrate_continuous.py','research-ui/scripts/verify_continuous_migration.py',
  'research-ui/evolution_rule_engine.py','research-ui/matching_store.py','research-ui/process_rule_engine.py',
  'research-ui/quality.py','research-ui/research_metadata.py','research-ui/rule_engine.py',
  'research-ui/schema.py','research-ui/server.py','research-ui/store.py','research-ui/favorites.py',
  'research-ui/DYNAMIC_MA_FORMAT.md','research-ui/EVOLUTION_RULE_FORMAT.md',
  'research-ui/PROCESS_RULE_FORMAT.md','research-ui/RULE_FORMAT.md',
  'research-ui/static/favorites.js','research-ui/static/index.html','research-ui/static/app.js','research-ui/static/styles.css','research-ui/static/dynamic-ma.js','research-ui/static/bars-dataset-cache.js','research-ui/static/ma-underlay.js',
  'research-ui/static/aesthetic.html','research-ui/static/aesthetic.js','research-ui/static/lab.html',
  'research-ui/static/vendor/LICENSE.txt','research-ui/static/vendor/NOTICE.txt','research-ui/static/vendor/provenance.json',
  'research-ui/static/vendor/lightweight-charts.js','research-ui/static/vendor/typings.d.ts',
  'research-ui/tests/test_bars_etag_http.py','research-ui/tests/test_bars_dataset_cache.cjs',
  'research-ui/prompts/research_review.md','research-ui/prompts/evolution_research_review.md',
  'research-ui/README.md','research-ui/规则匹配使用说明.md',
  'research-ui/examples/example-completed-bar-ma.json','research-ui/examples/evolution-rule-neutral-example.json',
  'research-ui/scripts/sync_release.ps1',
  'data-collection/inventory.py'
)
$entries = [System.Collections.Generic.List[object]]::new()
foreach ($relative in $relativeFiles) { $entries.Add([pscustomobject]@{ Source=$relative; Destination=$relative }) }
$entries.Add([pscustomobject]@{ Source='research-ui/AGENTS.md'; Destination='AGENTS.md' })
$testsPath = Join-Path $ProjectRoot 'research-ui\tests'
Get-ChildItem -LiteralPath $testsPath -File | Where-Object { $_.Extension -in '.py','.cjs' -and $_.Name -notlike 'benchmark_*' } | Sort-Object Name | ForEach-Object {
  $relative = 'research-ui/tests/' + $_.Name
  $entries.Add([pscustomobject]@{ Source=$relative; Destination=$relative })
}
$allEntries = @($entries)
$allowedDestinations = @($allEntries | ForEach-Object { $_.Destination })
if ($PSBoundParameters.ContainsKey('SelectPaths')) {
  $unknown = @($SelectPaths | Where-Object { $_ -cnotin $allowedDestinations })
  if ($unknown.Count) { throw "SelectPaths contains destinations outside the allowlist: $($unknown -join ', ')" }
  $selected = @($SelectPaths | Select-Object -Unique)
  $promptPath = 'research-ui/prompts/research_review.md'
  $storePath = 'research-ui/store.py'
  if (($selected -contains $promptPath) -xor ($selected -contains $storePath)) {
    throw "A scoped prompt release must select both $promptPath and $storePath."
  }
  $entries = [System.Collections.Generic.List[object]]::new(@($allEntries | Where-Object { $_.Destination -cin $selected }))
}
$mainPromptDestination = 'research-ui/prompts/research_review.md'
$storeDestination = 'research-ui/store.py'
$includesPromptPair = ($entries.Destination -contains $mainPromptDestination) -and ($entries.Destination -contains $storeDestination)
$fullSync = -not $PSBoundParameters.ContainsKey('SelectPaths')
$obsoletePrompt = Join-Path $releaseResolved 'research-ui\prompts\continuous_research.md'
$obsoleteRegistryTool = Join-Path $releaseResolved 'research-ui\register_dataset.py'
$legacyVendorRoot = Join-Path $releaseResolved 'quote-monitor\ui\vendor'
$legacyVendorFiles = @('LICENSE.txt','NOTICE.txt','provenance.json','lightweight-charts.js','typings.d.ts') | ForEach-Object {
  Join-Path $legacyVendorRoot $_
}

function Assert-NoReparseAncestors([string]$Path, [string]$Root) {
  $fullPath = [IO.Path]::GetFullPath($Path)
  $fullRoot = [IO.Path]::GetFullPath($Root).TrimEnd('\')
  if (-not ($fullPath.StartsWith($fullRoot + '\', [StringComparison]::OrdinalIgnoreCase) -or
      [string]::Equals($fullPath, $fullRoot, [StringComparison]::OrdinalIgnoreCase))) {
    throw "Path is outside its validated root: $fullPath"
  }
  if (Test-Path -LiteralPath $fullRoot) {
    $rootItem = Get-Item -LiteralPath $fullRoot -Force
    if (($rootItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw "Reparse point at protected root: $fullRoot" }
  }
  $relative = $fullPath.Substring($fullRoot.Length).TrimStart('\')
  $cursor = $fullRoot
  foreach ($part in ($relative -split '[\\/]')) {
    if (-not $part) { continue }
    $cursor = Join-Path $cursor $part
    if (Test-Path -LiteralPath $cursor) {
      $item = Get-Item -LiteralPath $cursor -Force
      if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw "Reparse point in protected path: $cursor"
      }
    }
  }
}

function Assert-FilePath([string]$Path, [string]$Root) {
  Assert-NoReparseAncestors -Path $Path -Root $Root
  $fullPath = [IO.Path]::GetFullPath($Path)
  $fullRoot = [IO.Path]::GetFullPath($Root).TrimEnd('\')
  $relative = $fullPath.Substring($fullRoot.Length).TrimStart('\')
  $parts = @($relative -split '[\\/]')
  $cursor = $fullRoot
  for ($i = 0; $i -lt $parts.Count; $i++) {
    if (-not $parts[$i]) { continue }
    $cursor = Join-Path $cursor $parts[$i]
    if (Test-Path -LiteralPath $cursor) {
      $item = Get-Item -LiteralPath $cursor -Force
      if ($i -lt $parts.Count - 1 -and -not $item.PSIsContainer) { throw "File blocks a required parent directory: $cursor" }
      if ($i -eq $parts.Count - 1 -and $item.PSIsContainer) { throw "Expected a file but found a directory: $cursor" }
    }
  }
}

function Assert-DirectoryPath([string]$Path, [string]$Root) {
  Assert-NoReparseAncestors -Path $Path -Root $Root
  $fullPath = [IO.Path]::GetFullPath($Path)
  $fullRoot = [IO.Path]::GetFullPath($Root).TrimEnd('\')
  $relative = $fullPath.Substring($fullRoot.Length).TrimStart('\')
  $cursor = $fullRoot
  foreach ($part in ($relative -split '[\\/]')) {
    if (-not $part) { continue }
    $cursor = Join-Path $cursor $part
    if (Test-Path -LiteralPath $cursor) {
      $item = Get-Item -LiteralPath $cursor -Force
      if (-not $item.PSIsContainer) { throw "File blocks a required directory: $cursor" }
    }
  }
}

# Preflight every selected source and destination before creating folders or copying files.
$sourceAgents = Join-Path $ProjectRoot 'research-ui\AGENTS.md'
if (-not (Test-Path -LiteralPath $sourceAgents -PathType Leaf)) { throw 'Allowlisted source is missing: research-ui/AGENTS.md' }
Assert-FilePath -Path $sourceAgents -Root $ProjectRoot
Assert-DirectoryPath -Path $releaseResolved -Root $projectResolved
foreach ($entry in $entries) {
  $source = Join-Path $ProjectRoot ($entry.Source.Replace('/','\'))
  if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw "Allowlisted source is missing: $($entry.Source)" }
  Assert-FilePath -Path $source -Root $ProjectRoot
  $destination = Join-Path $ReleaseRoot ($entry.Destination.Replace('/','\'))
  Assert-FilePath -Path $destination -Root $releaseResolved
}
if ($includesPromptPair -and (Test-Path -LiteralPath $obsoletePrompt)) {
  Assert-FilePath -Path $obsoletePrompt -Root $releaseResolved
  $resolvedObsoletePrompt = [IO.Path]::GetFullPath((Resolve-Path -LiteralPath $obsoletePrompt).Path)
  if (-not $resolvedObsoletePrompt.StartsWith($releaseResolved.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase) -or
      -not [string]::Equals($resolvedObsoletePrompt, [IO.Path]::GetFullPath($obsoletePrompt), [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to remove a legacy prompt path outside the exact validated release destination: $obsoletePrompt"
  }
}
if ($fullSync -and (Test-Path -LiteralPath $obsoleteRegistryTool)) {
  Assert-FilePath -Path $obsoleteRegistryTool -Root $releaseResolved
  $resolvedObsolete = [IO.Path]::GetFullPath((Resolve-Path -LiteralPath $obsoleteRegistryTool).Path)
  if (-not [string]::Equals($resolvedObsolete, [IO.Path]::GetFullPath($obsoleteRegistryTool), [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to remove a registration-tool path that does not resolve to the exact allowlisted destination: $obsoleteRegistryTool"
  }
}
if ($fullSync) {
  foreach ($legacyFile in $legacyVendorFiles) {
    if (Test-Path -LiteralPath $legacyFile) { Assert-FilePath -Path $legacyFile -Root $releaseResolved }
  }
}
$manifestPath = Join-Path $releaseResolved 'allowlist-manifest.csv'
Assert-FilePath -Path $manifestPath -Root $releaseResolved
foreach ($entry in $entries) {
  $source = Join-Path $ProjectRoot ($entry.Source.Replace('/','\'))
  $destination = Join-Path $ReleaseRoot ($entry.Destination.Replace('/','\'))
  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destination) | Out-Null
  Copy-Item -LiteralPath $source -Destination $destination -Force
}
# The Wind-only registration command is retired. Remove only its exact old
# destination under one of the two validated release roots; reject reparse
# points or paths that resolve outside the expected research-ui directory.
$obsoleteRegistryTool = Join-Path $releaseResolved 'research-ui\register_dataset.py'
if ($fullSync -and (Test-Path -LiteralPath $obsoleteRegistryTool -PathType Leaf)) {
  Remove-Item -LiteralPath $obsoleteRegistryTool -Force
}
# Remove only the exact five vendor files that this allowlist moved away from
# the historical quote-monitor path; leave any unrelated files untouched.
if ($fullSync) {
  foreach ($legacyFile in $legacyVendorFiles) {
    if (Test-Path -LiteralPath $legacyFile -PathType Leaf) { Remove-Item -LiteralPath $legacyFile -Force }
  }
}
# Retire the obsolete prompt only with the main prompt and its consuming store.
if ($includesPromptPair -and (Test-Path -LiteralPath $obsoletePrompt)) {
  Remove-Item -LiteralPath $obsoletePrompt -Force
}
$rows = $allEntries | ForEach-Object { [pscustomobject]@{ source=$_.Source; destination=$_.Destination } }
$csv = @('"source","destination"') + ($rows | ForEach-Object { '"' + $_.source + '","' + $_.destination + '"' })
[IO.File]::WriteAllLines($manifestPath, $csv, [Text.UTF8Encoding]::new($false))
Write-Output "Synced $($entries.Count) explicitly allowlisted source files to $ReleaseRoot. Files outside the allowlist are left untouched."
