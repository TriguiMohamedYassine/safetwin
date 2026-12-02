@echo off
cd /d "%~dp0"
start "SafeTwin backend" cmd /k "%~dp0run-backend.bat"
start "SafeTwin frontend" cmd /k "%~dp0run-frontend.bat"
echo Waiting for servers to start (first run installs packages and can take several minutes)...
:wait
timeout /t 5 /nobreak >nul
powershell -NoProfile -Command "try { (Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health/live -TimeoutSec 2).StatusCode } catch { exit 1 }" >nul 2>&1 || goto wait
powershell -NoProfile -Command "try { (Invoke-WebRequest -UseBasicParsing http://localhost:8443 -TimeoutSec 2).StatusCode } catch { exit 1 }" >nul 2>&1 || goto wait
start http://localhost:8443
