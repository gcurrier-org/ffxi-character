# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
# Verify files against a sha256sum-style list ("<hex>  <relative/path>"). No Python needed.
#   powershell -ExecutionPolicy Bypass -File verify-sha256.ps1 -Folder <folder> [-Sums <SHA256SUMS.txt>]
# Exit 0 = all match. Extra files in the folder (your data, logs, .venv) are ignored.
param([Parameter(Mandatory=$true)][string]$Folder, [string]$Sums = "")
if (-not $Sums) { $Sums = Join-Path $Folder 'SHA256SUMS.txt' }
$bad = 0; $n = 0
foreach ($line in Get-Content -LiteralPath $Sums) {
  if (-not $line) { continue }
  $want, $rel = $line -split '  ', 2
  $p = Join-Path $Folder ($rel -replace '/', '\')
  $n++
  if (-not (Test-Path -LiteralPath $p -PathType Leaf)) { Write-Output "MISSING  $rel"; $bad++; continue }
  $got = (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLower()
  if ($got -ne $want.ToLower()) { Write-Output "CHANGED  $rel"; $bad++ }
}
if ($bad) { Write-Output "$bad problem(s) in $n files"; exit 1 } else { Write-Output "OK ($n files)"; exit 0 }
