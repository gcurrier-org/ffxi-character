@echo off
rem FFXI Character site - starts the local server and opens the browser.
rem Local only: the server listens on 127.0.0.1:8765 and never on the network.
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo The site Python environment is missing at:
  echo   %~dp0.venv
  echo Create it with Python 3.14, then install the packages:
  echo   py -3.14 -m venv .venv
  echo   .venv\Scripts\python -m pip install -r server\requirements.txt
  pause
  exit /b 1
)

rem If 8765 is already taken, say so and stop — do not start a second server.
.venv\Scripts\python.exe -c "import socket,sys; s=socket.socket(); s.settimeout(0.3); busy=(s.connect_ex(('127.0.0.1',8765))==0); s.close(); sys.exit(0 if busy else 1)"
if %errorlevel%==0 (
  echo Port 8765 is already in use. Is the site already running?
  echo Open http://127.0.0.1:8765/  or close the other window first.
  pause
  exit /b 1
)

rem Open the browser about two seconds later, once the server is listening.
start "" /min cmd /c "ping -n 3 127.0.0.1 >nul & start http://127.0.0.1:8765/"
echo Starting FFXI Character site ... close this window to stop it.
.venv\Scripts\python.exe "server\server.py"
if errorlevel 1 pause
endlocal
