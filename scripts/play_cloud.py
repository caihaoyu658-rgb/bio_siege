"""通过当前电脑上的 SSH 身份连接云服，不向公网开放新端口。"""
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser


def main():
    key = Path.home() / ".ssh" / "wilderness_49_234_53_210_ed25519"
    hosts = Path(__file__).resolve().parents[1] / "deploy" / "tencent_known_hosts"
    if not key.is_file() or not hosts.is_file():
        sys.exit("缺少本机 SSH 密钥或服务器指纹。请在已授权的开服电脑上使用。")
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", 17680))
        except OSError:
            sys.exit("本机 17680 端口已占用，请检查是否已经打开了云服窗口。")
    url = "http://127.0.0.1:17680/bio-siege/"
    cmd = ["ssh.exe", "-F", "none", "-N", "-T", "-o", "BatchMode=yes",
           "-o", "ExitOnForwardFailure=yes", "-o", "StrictHostKeyChecking=yes",
           "-o", f'UserKnownHostsFile="{hosts.as_posix()}"', "-o", "IdentitiesOnly=yes",
           "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=15",
           "-o", "ServerAliveCountMax=3", "-i", str(key),
           "-L", "127.0.0.1:17680:127.0.0.1:80", "ubuntu@49.234.53.210"]
    local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    print("正在连接腾讯云《生化围城》…", flush=True)
    with subprocess.Popen(cmd) as tunnel:
        try:
            deadline = time.monotonic() + 18
            failures = 0
            while tunnel.poll() is None and time.monotonic() < deadline:
                try:
                    with local.open(url + "api/info", timeout=3) as r:
                        info = json.load(r)
                    if info.get("accountRequired") and info.get("maps"):
                        break
                except urllib.error.URLError as exc:
                    if not isinstance(exc.reason, ConnectionRefusedError):
                        failures += 1
                except (OSError, ValueError):
                    failures += 1
                if failures >= 3:
                    sys.exit("云服未响应，请检查服务器状态和部署密钥的转发权限。")
                time.sleep(0.5)
            else:
                sys.exit("连接失败。请检查 SSH 连接，以及本机 17680 端口是否已占用。")
            if tunnel.poll() is not None:
                sys.exit("SSH 已退出，请检查本机端口。")
            print(f"云服连接正常，共 {len(info['maps'])} 张地图。", flush=True)
            if "--check" in sys.argv:
                return
            print(f"游戏地址 {url}\n游戏期间请保持本窗口开启。按 Ctrl+C 断开。", flush=True)
            webbrowser.open(url)
            if tunnel.wait():
                sys.exit("SSH 连接中断，请重新启动。")
        except KeyboardInterrupt:
            pass
        finally:
            if tunnel.poll() is None:
                tunnel.terminate()


if __name__ == "__main__":
    main()
