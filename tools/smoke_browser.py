"""在两个隔离的 Chrome 会话中检查打包后的大厅、私房、装备和合作模式。

先打包 client，再运行 python tools/smoke_browser.py。需要本机有 Chrome 和 Python Playwright。
测试只在回环地址临时开服，不使用常规游戏端口，也不连接正在玩的房间。
"""
from __future__ import annotations

import json
from pathlib import Path
import socket
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent


def check(url: str) -> None:
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="chrome",
            args=["--enable-unsafe-swiftshader", "--disable-background-timer-throttling",
                  "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding"],
        )

        def participant(name):
            page = browser.new_page(viewport={"width": 1100, "height": 700})
            page.set_default_timeout(20000)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
            page.goto(url)
            page.wait_for_selector("#btn-play:enabled")
            page.click("#nickname")
            page.fill("#name", name)
            page.click("#name-form button")
            return page

        host = participant("Alpha")
        host.click('[data-page="armory"]')
        host.click('[data-gun="pulse"]')
        host.click('[data-slot="1"]')
        host.click('[data-gun="heavy"]')
        host.click('[data-page="home"]')
        host.click("#create")
        host.click('[data-mode="coop"]')
        host.click('[data-level="easy"]')
        host.click("#deploy")
        host.wait_for_selector("#waiting")
        code = host.inner_text("#room-code")
        assert len(code) == 6

        friend = participant("Bravo")
        marks = []

        def record_mark(raw):
            data = json.loads(raw)
            if data.get("t") == "mark":
                marks.append(data)

        friend.on("websocket", lambda ws: ws.on("framereceived", record_mark))
        for key in ["OOOOOO", code.lower()]:
            friend.click("#join")
            friend.fill("#code", key)
            friend.click("#join-form button")
            if key == "OOOOOO":
                friend.wait_for_selector("#toast")
                assert "无效" in friend.inner_text("#toast")
        friend.wait_for_selector("#waiting")
        assert not friend.is_enabled("#start")
        host.wait_for_selector("#members li strong:has-text('Bravo')")
        assert "Bravo" in host.inner_text("#members")
        print("已验证房间码、房主权限、队员列表", flush=True)

        host.bring_to_front()
        host.click("#start")
        friend.wait_for_selector("#waiting", state="hidden")
        host.wait_for_selector("#waiting", state="hidden")
        if host.is_visible("#pause"):
            host.click("#btn-resume")
        host.wait_for_function("document.pointerLockElement?.id === 'view'")
        host.wait_for_selector("#slots .on")
        assert host.locator("#slots span").count() == 3
        for key, item in [("2", "重锤手炮"), ("3", "弧光短刀"), ("1", "雷鸣脉冲枪")]:
            host.keyboard.press(key)
            host.wait_for_function("item => document.querySelector('#w-name').textContent === item", arg=item)
            assert host.inner_text("#slots .on").startswith(key)
        host.keyboard.press("g")
        # 玩家即使提前团灭也应该正常结算。不假定每次都能进入第三波。
        host.wait_for_function("document.querySelector('#phase').textContent.includes('/ 3')")
        assert marks and len(marks[0]["p"]) == 3
        print("已验证开局、集合标记与三槽切换", flush=True)
        host.wait_for_selector("#scoreboard", timeout=25000)
        assert host.inner_text("#phase") == "本局结束"
        print("合作模式结算", host.inner_text("#banner"), flush=True)
        host.wait_for_selector("#round-receipt")
        assert "整场结束" in host.inner_text("#round-receipt")
        host.wait_for_selector("#waiting")
        friend.wait_for_selector("#waiting")
        assert host.inner_text("#room-code") == code
        assert host.is_enabled("#start") and not friend.is_enabled("#start")
        host.locator("#waiting").get_by_text("查看战报与奖励").click()
        host.wait_for_selector("#match-report[open]")
        assert "个人排名" in host.inner_text("#match-report")
        host.click("#match-report header button")
        host.click("#start")
        host.wait_for_selector("#waiting", state="hidden")
        host.wait_for_function("document.querySelector('#phase').textContent === '准备阶段'")
        host.evaluate("document.exitPointerLock()")
        host.click("#btn-leave")
        host.wait_for_selector("#lobby")
        friend.bring_to_front()
        friend.click("#btn-leave")
        friend.wait_for_selector("#lobby")
        browser.close()
        if errors:
            raise AssertionError(errors)
        print("已验证战报、私房保留、房主再开及离场，无浏览器脚本错误")


def main() -> None:
    if not (ROOT / "client/dist/index.html").is_file():
        raise SystemExit("请先运行 scripts/build.bat")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    process = subprocess.Popen(
        [sys.executable, "server/main.py", "--demo", "--host", "127.0.0.1", "--port", str(port),
         "--prep-time", "6", "--round-time", "12"], cwd=ROOT)
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and process.poll() is None:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            raise SystemExit("本地测试服务器未就绪")
        check(f"http://127.0.0.1:{port}/")
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)


if __name__ == "__main__":
    main()
