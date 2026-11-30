@echo off
REM Start the WebSocket server with the GPU environment (AI inference enabled).
REM The stock run.bat uses the system interpreter, which has no torch.
setlocal
chcp 65001 >nul
cd /d "%~dp0\.."

REM ---- interpreter -------------------------------------------------------
if "%CAMERA_PYTHON%"=="" set "CAMERA_PYTHON=D:\AI_Projects\cam-ai-gpu\python.exe"
if not exist "%CAMERA_PYTHON%" (
  echo [ERROR] Python not found: %CAMERA_PYTHON%
  echo         Set CAMERA_PYTHON to a interpreter that has torch + websockets.
  pause
  exit /b 1
)

REM ---- AI module location ------------------------------------------------
if "%CAMERA_AI_HOME%"=="" set "CAMERA_AI_HOME=D:\camera\AestheticCamera_AI_Module_v1.0"
if not exist "%CAMERA_AI_HOME%\ai_pipeline\__init__.py" (
  echo [ERROR] AI module not found under: %CAMERA_AI_HOME%
  echo         Set CAMERA_AI_HOME to the folder that contains ai_pipeline.
  pause
  exit /b 1
)

REM ---- keep caches off the system drive ----------------------------------
set "PIP_CACHE_DIR=D:\camera\.cache\pip"
set "HF_HOME=D:\camera\.cache\huggingface"
set "MODELSCOPE_CACHE=D:\camera\.cache\modelscope"
set "PYTHONIOENCODING=utf-8"

REM ---- dependencies ------------------------------------------------------
"%CAMERA_PYTHON%" -c "import websockets" >nul 2>nul
if errorlevel 1 (
  echo [INFO] Installing server requirements ...
  "%CAMERA_PYTHON%" -m pip install -r server\requirements.txt
  if errorlevel 1 (
    echo [ERROR] pip install failed.
    pause
    exit /b 1
  )
)

echo [INFO] interpreter : %CAMERA_PYTHON%
echo [INFO] AI module   : %CAMERA_AI_HOME%
echo [INFO] warming up the model, the port opens after about 30 seconds ...
echo.

"%CAMERA_PYTHON%" -m server.main
set "EXITCODE=%errorlevel%"
echo.
echo [INFO] server exited with code %EXITCODE%
pause
exit /b %EXITCODE%
