@echo off
setlocal
cd /d "%~dp0\.."

where py >nul 2>nul
py -c "import sys" >nul 2>nul
if %errorlevel%==0 (
  py -m pip install -r server\requirements.txt
  py -m server.main
  exit /b %errorlevel%
)

where python >nul 2>nul
python -c "import sys" >nul 2>nul
if %errorlevel%==0 (
  python -m pip install -r server\requirements.txt
  python -m server.main
  exit /b %errorlevel%
)

echo Python was not found. Install Python 3 and try again.
pause
exit /b 1
