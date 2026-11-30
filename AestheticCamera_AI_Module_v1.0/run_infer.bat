@echo off
chcp 65001 >nul
set PYTHONUTF8=1
setlocal
if "%~1"=="" (
  echo Drag a JPG/JPEG file onto this BAT, or enter a path below.
  set /p IMAGE=Image path: 
) else (
  set "IMAGE=%~1"
)
if not exist "%IMAGE%" (
  echo File not found: %IMAGE%
  pause
  exit /b 1
)
if exist "%~dp0.venv-ai\Scripts\python.exe" (
  set "PYTHON=%~dp0.venv-ai\Scripts\python.exe"
) else (
  set "PYTHON=python"
)
"%PYTHON%" "%~dp0run_infer.py" "%IMAGE%"
pause
