@echo off
REM Start the static server used by the browser verification pages.
REM Port 8080 is used because 8000 is taken by the WebSocket server.
setlocal
chcp 65001 >nul
if "%CAMERA_PYTHON%"=="" set "CAMERA_PYTHON=D:/AI_Projects/cam-ai-gpu/python.exe"
if not exist "%CAMERA_PYTHON%" set "CAMERA_PYTHON=python"
cd /d "%~dp0"
"%CAMERA_PYTHON%" tools\serve_static.py
pause
