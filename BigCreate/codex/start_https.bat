@echo off
REM HTTPS demo mode: AI backend (ws 8000 + wss 8444) + static server (https 8443).
REM Use this when a phone needs to open the camera.
setlocal
chcp 65001 >nul
if "%CAMERA_PYTHON%"=="" set "CAMERA_PYTHON=D:\AI_Projects\cam-ai-gpu\python.exe"
if not exist "%CAMERA_PYTHON%" set "CAMERA_PYTHON=python"
cd /d "%~dp0"

REM 每次启动都重签：make_cert 是幂等的（CA 复用，只重签 server 证书），耗时约 1 秒。
REM 之前的写法是「文件不存在才生成」，一旦 server.crt 被误删或上次签发失败，
REM 就会留下「没有服务器证书的 HTTPS 端口」，手机端表现为一直转圈、不报错。
echo [INFO] 检查 / 重建证书 ...
"%CAMERA_PYTHON%" tools\make_cert.py
if errorlevel 1 (
  echo.
  echo [ERROR] 证书签发失败，HTTPS 将无法使用。
  echo         常见原因：certs 目录被占用，或 ca.key 损坏。
  pause
  exit /b 1
)
REM 双保险：签发后若仍缺 server.crt，说明上面那步没真正生效
if not exist "certs\server.crt" (
  echo.
  echo [ERROR] 证书签发后仍找不到 certs\server.crt，已停止启动。
  pause
  exit /b 1
)

set "CAMERA_WSS=1"
set "CAMERA_STATIC_ROOT=D:\camera\smart camera"
set "CAMERA_STATIC_HTTPS=1"
set "CAMERA_STATIC_PORT=8443"

echo [INFO] static server -^> https://0.0.0.0:8443
start "camera-static-8443 [地址看这个窗口]" "%CAMERA_PYTHON%" tools\serve_static.py
timeout /t 2 >nul
start "" "https://localhost:8443/index.html"

echo [INFO] AI backend starting, port opens after about 30 seconds ...
echo.
"%CAMERA_PYTHON%" -m server.main
set "EXITCODE=%errorlevel%"
echo.
echo [INFO] backend exited with code %EXITCODE%
pause
exit /b %EXITCODE%
