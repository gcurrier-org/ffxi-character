# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
# FFXI Character Info - starts the local server. The server opens the browser once the port answers.
# Local only: 127.0.0.1, port from server\config.json (default 8765). Never on the network.
# This is the release launcher: it only runs ffxi-character-info.exe.
# Compatible with Windows PowerShell 5.1 and PowerShell 7.

Set-Location -LiteralPath $PSScriptRoot
$exe = Join-Path $PSScriptRoot 'ffxi-character-info.exe'

if (-not (Test-Path -LiteralPath $exe)) {
    Write-Host 'ffxi-character-info.exe was not found in:'
    Write-Host ("  " + $PSScriptRoot)
    Write-Host 'Download the release zip and extract it into this folder.'
    exit 1
}

& $exe @args
if ($null -ne $LASTEXITCODE) {
    exit $LASTEXITCODE
}
