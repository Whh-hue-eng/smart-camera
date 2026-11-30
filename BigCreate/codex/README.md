# Camera Web Project

## Files

- `index.html`: 本地网页入口。
- `start_server.py`: 使用 Python 启动本地服务器。
- `start_server.bat`: Windows 双击启动脚本。
- `requirements.txt`: 本项目不需要第三方 Python 依赖。

## Local use

双击 `start_server.bat`，然后打开 `http://localhost:8000/index.html`。
浏览器首次访问时允许摄像头权限。

## Notes

摄像头调用由浏览器的 `navigator.mediaDevices.getUserMedia` 完成，不需要 Python 包。手机浏览器通常要求页面运行在 HTTPS 或 localhost 环境。
