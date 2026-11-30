"""静态文件服务，给验证页和智能相机前端共用。

两种用法，靠环境变量切换：

1. 不给环境变量：以 `codex/` 为根目录，服务验证页（verify_live.html / verify_net.html），默认 8080。
2. 设置 `CAMERA_STATIC_ROOT`：以该目录为根，服务智能相机前端，默认 8081。

为什么不用 `python -m http.server`：
- 必须绑 0.0.0.0，否则手机连不上（默认只监听 127.0.0.1）
- 需要打印局域网地址，手机要手输
- 要能提示 IP 变化（换 Wi-Fi 后旧地址立刻失效）
"""

from __future__ import annotations

import http.server
import os
import socket
import threading
import webbrowser
from pathlib import Path

ROOT_ENV = os.environ.get("CAMERA_STATIC_ROOT", "").strip()
ROOT = Path(ROOT_ENV) if ROOT_ENV else Path(__file__).resolve().parent.parent

# CAMERA_STATIC_HTTPS=1 时启用 TLS，默认端口 8443，证书取 codex/certs/。
# 手机要通过 https 才能调摄像头（非安全上下文浏览器会禁掉 getUserMedia）。
HTTPS_MODE = os.environ.get("CAMERA_STATIC_HTTPS", "") == "1"
DEFAULT_PORT = 8443 if HTTPS_MODE else (8081 if ROOT_ENV else 8080)
PORT = int(os.environ.get("CAMERA_STATIC_PORT") or DEFAULT_PORT)
FRONTEND_MODE = bool(ROOT_ENV)

CERT_DIR = Path(__file__).resolve().parent.parent / "certs"
SERVER_CERT = CERT_DIR / "server.crt"
SERVER_KEY = CERT_DIR / "server.key"
CA_CERT = CERT_DIR / "ca.crt"

SCHEME = "https" if HTTPS_MODE else "http"


def lan_ip() -> str:
    """取本机在局域网里的地址；取不到就退回本机回环。"""

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        sock.close()

    # 169.254.x.x 是没拿到 DHCP 时的自分配地址，手机肯定访问不到
    if ip.startswith("169.254.") or ip.startswith("127."):
        return "127.0.0.1"
    return ip


def target_path() -> str:
    # 验证页已归到 codex/verify/ 下，前端模式仍指向 web 根目录的 index.html
    return "/index.html" if FRONTEND_MODE else "/verify/verify_live.html"


def watch_ip_change(stop: threading.Event) -> None:
    """换 Wi-Fi 后 IP 会变，但窗口里的提示不会自己更新。

    每 5 秒查一次，变了就重新打印地址，免得对着一个已经失效的 IP 排查半天。
    """

    current = lan_ip()
    while not stop.wait(5):
        latest = lan_ip()
        if latest == current:
            continue
        current = latest
        print()
        print("!" * 68)
        if latest == "127.0.0.1":
            print("  网络已断开，手机现在无法访问电脑。")
            print("  重新连上 Wi-Fi 或热点后，这里会自动打印新地址。")
        else:
            print("  网络变了，旧地址立刻失效。请按下面两步来：")
            print(f"      1) 重新签证书：python tools\\make_cert.py {latest}")
            print(f"      2) 手机改访问 {SCHEME}://{latest}:{PORT}{target_path()}")
            print("  手机上的 ca.crt 不用重装。")
        print("!" * 68)
        print(flush=True)


def print_banner(ip: str) -> None:
    line = "=" * 68
    print(line)

    if FRONTEND_MODE:
        print("  智能相机前端（已接入 AI 后端）")
        print(f"  目录：{ROOT}")
        print(f"  协议：{SCHEME.upper()}" + ("  ← 手机可以调摄像头" if HTTPS_MODE else "  ← 手机调不了摄像头，只能电脑用"))
        print()

        if HTTPS_MODE and ip != "127.0.0.1":
            print("  手机第一次用，先装证书（只需一次，换网不用重装）：")
            print(f"      https://{ip}:{PORT}/ca.crt")
            print("      浏览器会警告「不安全」，点「高级 → 继续前往」再下载。")
            print("      安卓：设置 → 安全 → 加密与凭据 → 安装证书 → CA 证书")
            print()

        print("  请先确认另一个窗口里已经出现：WebSocket server on 0.0.0.0:8000")
        print()
        print("  【电脑】浏览器打开")
        print(f"      {SCHEME}://localhost:{PORT}{target_path()}")
        print()
        print("  【手机】浏览器打开（同一 Wi-Fi）")
        if ip == "127.0.0.1":
            print("      [X] 电脑当前没有连上网络，手机访问不了")
            print("          先连 Wi-Fi 或手机热点，再重新双击本脚本")
        else:
            print(f"      {SCHEME}://{ip}:{PORT}{target_path()}")
        print()
        if HTTPS_MODE:
            print("  页面会自动连接 wss://<当前主机>:8444。")
            print("  手机必须用 Chrome 或系统浏览器，微信内置浏览器不认自签证书。")
        else:
            print("  页面会自动连接 ws://<当前主机>:8000。")
            print("  手机无法调摄像头是正常的：http + IP 不是安全上下文，需要改用 HTTPS 模式。")
        print(line, flush=True)
        return

    print("  请先确认另一个窗口里已经出现这一行：")
    print("      WebSocket server on 0.0.0.0:8000")
    print()
    print("  【第 2 步】电脑浏览器打开这个（看画面被实时调整）")
    print(f"      http://localhost:{PORT}/verify/verify_live.html")
    print()
    print("  【第 3 步】手机浏览器打开这个（只测能不能连上，不占摄像头）")
    if ip == "127.0.0.1":
        print("      [X] 电脑当前没有连上网络，手机访问不了")
        print("          先连 Wi-Fi 或手机热点，再重新双击本脚本")
    else:
        print(f"      http://{ip}:{PORT}/verify/verify_net.html")
    print()
    print("  手机和电脑要连同一个 Wi-Fi。Windows 防火墙弹窗要选「允许」。")
    print("  按 Ctrl+C 可以停掉这个静态服务。")
    print(line, flush=True)


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self) -> None:
        # 证书下载入口：手机装 CA 用。
        # http / https 两种模式都提供，因为第一次装证书时手机还没信任 CA，
        # 走 https 会先弹一次安全警告，用户点「继续前往」也能下下来。
        if self.path.split("?")[0].rstrip("/") == "/ca.crt":
            if not CA_CERT.is_file():
                self.send_error(404, "ca.crt not found, run tools/make_cert.py first")
                return
            data = CA_CERT.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/x-x509-ca-cert")
            self.send_header("Content-Disposition", 'attachment; filename="ca.crt"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        super().do_GET()

    def log_message(self, fmt: str, *args) -> None:  # 只打异常状态码，避免刷屏
        if args and str(args[1]) not in ("200", "304"):
            super().log_message(fmt, *args)


def make_server() -> http.server.ThreadingHTTPServer:
    server = http.server.ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    if HTTPS_MODE:
        import ssl

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certfile=str(SERVER_CERT), keyfile=str(SERVER_KEY))
        server.socket = context.wrap_socket(server.socket, server_side=True)
    return server


def main() -> None:
    if HTTPS_MODE and not (SERVER_CERT.is_file() and SERVER_KEY.is_file()):
        print("[X] 找不到证书，先运行：")
        print("    python tools\\make_cert.py")
        return

    print_banner(lan_ip())

    if not os.environ.get("CAMERA_NO_BROWSER"):
        target = f"{SCHEME}://localhost:{PORT}{target_path()}"
        threading.Timer(1.0, lambda: webbrowser.open(target)).start()

    stop = threading.Event()
    threading.Thread(target=watch_ip_change, args=(stop,), daemon=True).start()
    try:
        make_server().serve_forever()
    finally:
        stop.set()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nstopped")
