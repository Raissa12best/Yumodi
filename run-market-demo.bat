@echo off
title Yumodi marketplace demo
cd /d "%~dp0api"
if not exist "..\ai\.venv\Scripts\python.exe" (
  echo Python environment not found. See README.md, "Set up on another computer".
  pause
  exit /b 1
)
rem The marketplace demo uses its OWN database, full of data marked Demo. The normal demo (api\yumodi.db) is not touched.
set DATABASE_URL=sqlite:///%~dp0api\demo-market.db
set YUMODI_ENV=dev
"..\ai\.venv\Scripts\python.exe" -m yumodi.demo
if errorlevel 1 (
  pause
  exit /b 1
)
set PORT=8000
for /f %%p in ('powershell -NoProfile -Command "$p=8000; while (Get-NetTCPConnection -State Listen -LocalPort $p -ErrorAction SilentlyContinue) { $p++ }; $p"') do set PORT=%%p
echo Starting the Yumodi marketplace demo. Your browser will open http://127.0.0.1:%PORT%/app in a few seconds.
echo Keep this window open during the demo. Close it to stop.
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 60;$i++){try{Invoke-WebRequest -UseBasicParsing http://127.0.0.1:%PORT%/health -TimeoutSec 2 | Out-Null; Start-Process http://127.0.0.1:%PORT%/app; break}catch{Start-Sleep 1}}"
"..\ai\.venv\Scripts\python.exe" -m uvicorn yumodi.main:app --host 127.0.0.1 --port %PORT%
pause
