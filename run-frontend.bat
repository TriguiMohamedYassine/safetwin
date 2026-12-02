@echo off
title SafeTwin frontend
cd /d "%~dp0frontend"
set COREPACK_ENABLE_DOWNLOAD_PROMPT=0
if not exist node_modules call corepack pnpm@10.34.3 install --frozen-lockfile
call corepack pnpm@10.34.3 run dev
pause
