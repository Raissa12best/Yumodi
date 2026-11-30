@echo off
title Yumodi demo
cd /d "%~dp0api"
if not exist "..\ai\.venv\Scripts\python.exe" (
  echo Python environment not found. See README.md, "Set up on another computer".
  pause
  exit /b 1
)
echo Starting Yumodi. Your browser will open in a few seconds.
echo Keep this window open during the demo. Close it to stop.
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 60;$i++){try{Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health -TimeoutSec 2 | Out-Null; Start-Process http://127.0.0.1:8000; break}catch{Start-Sleep 1}}"
"..\ai\.venv\Scripts\python.exe" -m uvicorn yumodi.main:app --host 127.0.0.1 --port 8000
pause
