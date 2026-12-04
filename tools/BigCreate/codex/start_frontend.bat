@echo off
REM Start the smart-camera frontend, already wired to the AI backend.
REM Port 8081 so it can run alongside verify_live.bat (8080).
setlocal
chcp 65001 >nul
if "%CAMERA_PYTHON%"=="" set "CAMERA_PYTHON=D:/AI_Projects/cam-ai-gpu/python.exe"
if not exist "%CAMERA_PYTHON%" set "CAMERA_PYTHON=python"

set "CAMERA_STATIC_ROOT=D:/camera/smart camera"
set "CAMERA_STATIC_PORT=8081"

cd /d "%~dp0"
"%CAMERA_PYTHON%" tools\serve_static.py
pause
