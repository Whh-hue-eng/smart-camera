@echo off
chcp 65001 >nul
setlocal
title 换网后重建证书

echo ============================================================
echo   换 Wi-Fi 后：重建证书 + 重启服务
echo ============================================================
echo.
echo   换网后电脑 IP 会变，旧证书里记的还是旧 IP，
echo   手机就会报「证书无效」打不开。
echo.
echo   这个脚本会：
echo     1. 读出电脑当前 IP
echo     2. 用新 IP 重签证书
echo     3. 自动启动服务（地址在新窗口里看）
echo.
echo   请先关掉旧的 start_https 窗口，避免端口占用。
echo.
pause

if "%CAMERA_PYTHON%"=="" set "CAMERA_PYTHON=D:/AI_Projects/cam-ai-gpu/python.exe"
if not exist "%CAMERA_PYTHON%" set "CAMERA_PYTHON=python"

cd /d "%~dp0"

echo.
echo [1/2] 正在读取当前 IP 并重建证书 ...
echo.
"%CAMERA_PYTHON%" tools\make_cert.py
if errorlevel 1 (
  echo.
  echo [错误] 证书生成失败，请看上面的报错信息。
  echo        常见原因：电脑当前没有连上 Wi-Fi。
  pause
  exit /b 1
)

echo.
echo [2/2] 证书已更新，正在启动服务 ...
timeout /t 2 >nul
start "" "%~dp0start_https.bat"

echo.
echo ============================================================
echo   已完成。请切到新打开的窗口：
echo     · 「[地址看这个窗口]」→ 手机要访问的地址
echo     · 另一个窗口       → 等它显示 WebSocket server on 0.0.0.0:8000
echo.
echo   手机证书不用重装，直接用新地址打开即可。
echo ============================================================
timeout /t 6 >nul
exit /b 0
