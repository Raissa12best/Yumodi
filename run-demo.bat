@echo off
title Yumodi demo
cd /d "%~dp0api"
if not exist "..\ai\.venv\Scripts\python.exe" (
  echo Python environment not found. See README.md, "Set up on another computer".
  pause
  exit /b 1
)
rem Port 8000, or the next free one when another program (for example Docker) already uses it.
set PORT=8000
for /f %%p in ('powershell -NoProfile -Command "$p=8000; while (Get-NetTCPConnection -State Listen -LocalPort $p -ErrorAction SilentlyContinue) { $p++ }; $p"') do set PORT=%%p
echo Starting Yumodi. Your browser will open http://127.0.0.1:%PORT% in a few seconds.
echo Keep this window open during the demo. Close it to stop.
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 60;$i++){try{Invoke-WebRequest -UseBasicParsing http://127.0.0.1:%PORT%/health -TimeoutSec 2 | Out-Null; Start-Process http://127.0.0.1:%PORT%; break}catch{Start-Sleep 1}}"
"..\ai\.venv\Scripts\python.exe" -m uvicorn yumodi.main:app --host 127.0.0.1 --port %PORT%
pause
