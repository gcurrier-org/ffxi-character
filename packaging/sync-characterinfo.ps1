# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
<#
.SYNOPSIS
  Keeps the Windower copy of the CharacterInfo addon in step with the copy that ships with this site.

.DESCRIPTION
  Run by start-site.bat / start-site.ps1 before the server starts. It never stops the site from starting: every problem
  is printed as one plain line and the script still exits 0.

  What it compares: the shipped addon code files, i.e. the *.lua files and README.md that sit directly in the source
  folder (a release zip has no README.md; the files that are there are the ones compared). Each file is hashed with SHA-256;
  the fingerprint is the SHA-256 of the text made from one line per file, sorted by file name (ordinal), of the form
  "<file name><TAB><file sha256><LF>", UTF-8 without a byte-order mark. The installed copy gets the same list of names;
  a file missing there counts as different.

  If the fingerprints differ, only those shipped files are copied over the installed ones. Nothing else is touched: not
  settings.xml, not the data folder, not anything the addon writes, and no backup is made. If they match, nothing is written.

  Where the installed copy is (first match wins):
    1. -Target
    2. the environment variable FFXI_CHARACTERINFO_DIR
    3. the first line that is not empty and does not start with # in characterinfo-path.txt, next to start-site.bat
    4. <site folder>\..\..\Windower4\addons\characterinfo (Windower4 next to the FFXI-Character folder)
  If that folder does not exist, the script says so and skips the sync.

.PARAMETER Source      Folder with the shipped addon files. Default: addon\characterinfo next to this script, else ..\characterinfo.
.PARAMETER Target      Installed addon folder (see above).
.PARAMETER ConfigDir   Folder with characterinfo-path.txt and the base for the default target. Default: the folder of this script.
.PARAMETER PrintFingerprint  Print the fingerprint of -Source and exit (used by the tests).

Compatible with Windows PowerShell 5.1 and PowerShell 7.
#>
param(
    [string]$Source,
    [string]$Target,
    [string]$ConfigDir,
    [switch]$PrintFingerprint
)

$ErrorActionPreference = 'Stop'

function Get-CodeNames([string]$dir) {
    $names = @(Get-ChildItem -LiteralPath $dir -File | Where-Object { $_.Name -like '*.lua' -or $_.Name -ieq 'README.md' } | ForEach-Object { $_.Name })
    [System.Array]::Sort($names, [System.StringComparer]::Ordinal)
    return $names
}

function Get-FileSha([string]$path) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return 'missing' }
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $stream = [System.IO.File]::OpenRead($path)
    try { return -join ($sha.ComputeHash($stream) | ForEach-Object { $_.ToString('x2') }) } finally { $stream.Dispose(); $sha.Dispose() }
}

function Get-Fingerprint([string]$dir, [string[]]$names) {
    $sb = New-Object System.Text.StringBuilder
    foreach ($n in $names) { [void]$sb.Append($n).Append("`t").Append((Get-FileSha (Join-Path $dir $n))).Append("`n") }
    $bytes = (New-Object System.Text.UTF8Encoding($false)).GetBytes($sb.ToString())
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try { return -join ($sha.ComputeHash($bytes) | ForEach-Object { $_.ToString('x2') }) } finally { $sha.Dispose() }
}

function Get-AddonVersion([string]$dir) {
    $file = Join-Path $dir 'characterinfo.lua'
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { return 'unknown version' }
    $m = [regex]::Match([System.IO.File]::ReadAllText($file), "_addon\.version\s*=\s*'([^']+)'")
    if ($m.Success) { return $m.Groups[1].Value }
    return 'unknown version'
}

function Resolve-Target([string]$explicit, [string]$configDir) {
    if ($explicit) { return $explicit }
    if ($env:FFXI_CHARACTERINFO_DIR) { return $env:FFXI_CHARACTERINFO_DIR }
    $cfg = Join-Path $configDir 'characterinfo-path.txt'
    if (Test-Path -LiteralPath $cfg -PathType Leaf) {
        foreach ($line in [System.IO.File]::ReadAllLines($cfg)) {
            $t = $line.Trim()
            if ($t -and -not $t.StartsWith('#')) { return $t }
        }
    }
    $up = Join-Path (Join-Path $configDir '..') '..'
    return [System.IO.Path]::GetFullPath((Join-Path (Join-Path (Join-Path $up 'Windower4') 'addons') 'characterinfo'))
}

try {
    if ($ConfigDir) { $ConfigDir = $ConfigDir.Trim().TrimEnd('"') }  # a launcher path ending in a backslash can leave a stray quote
    if (-not $ConfigDir) { $ConfigDir = $PSScriptRoot }
    if (-not $Source) {
        $Source = Join-Path (Join-Path $PSScriptRoot 'addon') 'characterinfo'
        if (-not (Test-Path -LiteralPath $Source -PathType Container)) { $Source = Join-Path (Join-Path $PSScriptRoot '..') 'characterinfo' }
    }
    if (-not (Test-Path -LiteralPath $Source -PathType Container)) {
        Write-Host "CharacterInfo sync skipped: the addon files that ship with this site were not found ($Source)."
        exit 0
    }
    $names = Get-CodeNames $Source
    if (-not $names -or $names.Count -eq 0) {
        Write-Host "CharacterInfo sync skipped: no addon files found in $Source."
        exit 0
    }
    $srcFp = Get-Fingerprint $Source $names
    if ($PrintFingerprint) { Write-Output $srcFp; exit 0 }

    $dest = Resolve-Target $Target $ConfigDir
    if (-not (Test-Path -LiteralPath $dest -PathType Container)) {
        $addons = Split-Path -Parent $dest
        if ($addons -and -not (Test-Path -LiteralPath $addons -PathType Container)) {
            Write-Host "Windower addons folder not found: $addons. CharacterInfo sync skipped. To point at it, set FFXI_CHARACTERINFO_DIR or put the addon folder's path in characterinfo-path.txt next to start-site.bat."
        } else {
            Write-Host "CharacterInfo is not installed in $addons (there is no characterinfo folder). Sync skipped. Copy addon\characterinfo there once to start using it."
        }
        exit 0
    }

    $version = Get-AddonVersion $Source
    if ((Get-Fingerprint $dest $names) -eq $srcFp) {
        Write-Host "CharacterInfo up to date ($version)"
        exit 0
    }
    foreach ($n in $names) { Copy-Item -LiteralPath (Join-Path $Source $n) -Destination (Join-Path $dest $n) -Force }
    Write-Host "CharacterInfo updated to $version. If you're in game, run //lua reload characterinfo."
} catch {
    Write-Host ("CharacterInfo sync skipped: " + $_.Exception.Message)
}
exit 0
