@echo off
setlocal
cd /d "%~dp0"
echo.
echo  === Sentient setup. Run this one time. ===
echo.

where node >nul 2>nul
if errorlevel 1 (
  echo  Node.js was not found. Install the LTS version from https://nodejs.org
  echo  Then close VS Code, open it again, and run setup.bat again.
  goto :fail
)

set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo  Python 3.11 or newer was not found. Install it from https://www.python.org/downloads/
  echo  Tick "Add python.exe to PATH" in the installer.
  echo  Then close VS Code, open it again, and run setup.bat again.
  goto :fail
)

echo  [1/4] Making the Python environment...
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
if errorlevel 1 goto :fail

echo  [2/4] Installing the Python packages...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r backend\requirements.txt
if errorlevel 1 goto :fail

if not exist ".env" copy ".env.example" ".env" >nul

echo  [3/4] Installing the website packages...
cd frontend
call npm ci
if errorlevel 1 goto :fail

echo  [4/4] Building the website...
call npm run build
if errorlevel 1 goto :fail
cd ..

echo.
echo  Setup is finished. Now run:  .\start.bat
echo.
exit /b 0

:fail
echo.
echo  Setup stopped. Read the message above this line.
echo.
exit /b 1
