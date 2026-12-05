@echo off
rem SPDX-License-Identifier: GPL-3.0-only
rem SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
rem FFXI Character Info - starts the local server. The server opens the browser once the port answers.
rem Local only: 127.0.0.1, port from server\config.json (default 8765). Never on the network.
rem This is the release launcher: it only runs ffxi-character-info.exe.
setlocal
cd /d "%~dp0"

rem Keep the Windower copy of CharacterInfo in step with addon\characterinfo from this release. It never blocks the start:
rem every problem is one printed line. The Windower folder comes from FFXI_CHARACTERINFO_DIR or characterinfo-path.txt next to this file.
rem -ConfigDir ends in a dot on purpose: a path that ends in a backslash would swallow the closing quote.
if not exist "%~dp0sync-characterinfo.ps1" goto :nosync
where powershell >nul 2>&1
if errorlevel 1 goto :nosync
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sync-characterinfo.ps1" -ConfigDir "%~dp0."
:nosync

if exist "ffxi-character-info.exe" (
  "ffxi-character-info.exe" %*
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
