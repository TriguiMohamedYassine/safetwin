@echo off
title SafeTwin backend
cd /d "%~dp0backend"
if not exist .venv\Scripts\python.exe (
  py -3.12 -m venv .venv || py -3.11 -m venv .venv || py -3 -m venv .venv
)
if not exist .venv\Scripts\python.exe (
  echo Python 3.11+ was not found. Install it from python.org, then run this again.
  pause
  exit /b 1
)
.venv\Scripts\python.exe -c "import fastapi, onnxruntime, ortools, langgraph" 2>nul || .venv\Scripts\python.exe -m pip install -e ".[test]" onnxruntime
.venv\Scripts\python.exe "%~dp0run_backend_local.py"
pause
