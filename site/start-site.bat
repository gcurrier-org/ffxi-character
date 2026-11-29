@echo off
rem SPDX-License-Identifier: GPL-3.0-only
rem SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
rem FFXI Character Info - starts the local server. The server opens the browser once the port answers.
rem Local only: 127.0.0.1, port from server\config.json (default 8765). Never on the network.
rem Prefers ffxi-character-info.exe. If there is no exe, uses a developer .venv. Otherwise stops with a short message.
setlocal
cd /d "%~dp0"

if exist "ffxi-character-info.exe" (
  "ffxi-character-info.exe" %*
  goto :done
)
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" "server\server.py" %*
  goto :done
)
echo ffxi-character-info.exe was not found in:
echo   %~dp0
echo Download the release zip and extract it into this folder.
pause
exit /b 1

:done
if errorlevel 1 pause
endlocal
