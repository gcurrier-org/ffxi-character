@echo off
rem SPDX-License-Identifier: GPL-3.0-only
rem SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
rem FFXI Character site - starts the local server. The server opens the browser once the port answers.
rem Local only: 127.0.0.1, port from server\config.json (default 8765). Never on the network.
rem This is the release launcher: it only runs ffxi-character-site.exe.
setlocal
cd /d "%~dp0"

if exist "ffxi-character-site.exe" (
  "ffxi-character-site.exe" %*
  goto :done
)
echo ffxi-character-site.exe was not found in:
echo   %~dp0
echo Download the release zip and extract it into this folder.
pause
exit /b 1

:done
if errorlevel 1 pause
endlocal
