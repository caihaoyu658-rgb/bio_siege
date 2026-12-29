"""打开腾讯云服的本机管理入口，不接管已运行的本地游戏。"""
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser

EDITOR = "http://127.0.0.1:7601/"
GAME = "http://127.0.0.1:7600/"
DEPLOY = Path(__file__).resolve().parents[1] / "deploy"
local = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def read(url):
    with local.open(url, timeout=3) as response:
        return response.read()


def ready():
    try:
        if b'data-cloud="tencent"' not in read(EDITOR):
            return False
        config = json.loads(read(EDITOR + "api/config"))
        game = json.loads(read(GAME + "api/info"))
        return (config["memory"] is False and config["gamePort"] == 7600
                and game["accountRequired"] and game["version"] == config["version"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def connect():
    if ready():
        return
    for port in (7601, 7600):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                sys.exit(f"本机 {port} 端口被占用。请检查本地游戏或已有的编辑器连接。")
    # 独立命令行标识供 close-cloud-editor.bat 精确匹配。
    tunnel = subprocess.Popen(
        ["ssh.exe", "-F", "bio-siege-editor.ssh", "-N", "-T", "bio-siege-editor"],
        cwd=DEPLOY, creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 20
    while tunnel.poll() is None and time.monotonic() < deadline:
        if ready() and tunnel.poll() is None:
            return
        time.sleep(0.5)
    if tunnel.poll() is None:
        tunnel.terminate()
        tunnel.wait(timeout=5)
    sys.exit("无法确认腾讯云编辑器或预览服务。请检查网络、SSH 密钥和云服状态。")


if __name__ == "__main__":
    connect()
    print("已连接腾讯云正式存档。编辑结束后请运行 close-cloud-editor.bat 断开。")
    print(EDITOR)
    if "--connect-only" not in sys.argv:
        webbrowser.open(EDITOR)
