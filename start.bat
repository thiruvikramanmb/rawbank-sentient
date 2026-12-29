@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo  Run setup.bat first.
  exit /b 1
)
if not exist "frontend\.next\BUILD_ID" (
  echo  Run setup.bat first. The website is not built yet.
  exit /b 1
)
echo  Starting Sentient. Two new windows will open. Keep them open.
start "Sentient backend" /d "%~dp0backend" cmd /k "..\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000"
start "Sentient website" /d "%~dp0frontend" cmd /k "npm run start"

set /a tries=0
:wait
set /a tries+=1
curl -s -f -o nul http://127.0.0.1:3000/api/health
if not errorlevel 1 goto :ready
if %tries% geq 60 (
  echo  It is slow to start. Look for an error in the two Sentient windows.
  exit /b 1
)
ping -n 2 127.0.0.1 >nul
goto :wait

:ready
start "" http://localhost:3000
echo  Ready: http://localhost:3000
echo  To stop: close the two Sentient windows.
