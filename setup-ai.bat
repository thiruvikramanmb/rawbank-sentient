@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo  Run setup.bat first.
  exit /b 1
)
echo  Installing search by meaning. This is a big download and can take several minutes.
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r backend\requirements-ai.txt
if errorlevel 1 (
  echo  It did not work. The app still runs with keyword search.
  echo  If your Python is 3.15: install Python 3.13, delete the .venv folder,
  echo  run  py -3.13 -m venv .venv  and then setup.bat and setup-ai.bat again.
  exit /b 1
)
echo  Finished. Close the two Sentient windows and run .\start.bat again.
echo  The first start also downloads the model, about 500 MB. The app works while it loads.
