@echo off
title Restart SafeTwin backend
echo Stopping the backend on port 8000...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }"
timeout /t 2 /nobreak >nul
start "SafeTwin backend" cmd /k "%~dp0run-backend.bat"
