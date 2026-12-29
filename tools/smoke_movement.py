"""Edge 中在真实客户端检查跳跃与重力，固定注入 0/80/150 ms 往返延迟。仅使用测试进程的临时服务器。"""
import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from main import Config, GameServer, build_app  # noqa: E402
from game.server import Connection  # noqa: E402


async def simulate(browser, ms):
    cfg = Config()
    cfg.rules["prepTime"] = 180
    game = GameServer(cfg, bot_fill=6)
    runner = web.AppRunner(build_app(game))
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    loop = asyncio.get_running_loop()
    corrections, errors, samples = [], [], []
    delay = ms / 2000
    dispatch = game.on_message

    def receive(conn, raw):
        if not conn.dead:
            dispatch(conn, raw)

    game.on_message = lambda c, msg: loop.call_later(delay, receive, c, msg)

    class LagConnection(Connection):
        def send(self, raw):
            if '"tp"' in raw:
                corrections.append(raw)
            loop.call_later(delay, super().send, raw)

    try:
        with patch("game.server.Connection", LagConnection):
            page = await browser.new_page(viewport={"width": 1280, "height": 800})
            page.set_default_timeout(12000)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            await page.goto(f"http://127.0.0.1:{runner.addresses[0][1]}")
            await page.wait_for_selector("#btn-play:enabled")
            await page.click("#map-cover")
            await page.click('#map-options [data-map="greenhouse"]')
            await page.click("#btn-play")
            await page.wait_for_selector("#hud")
            if await page.is_visible("#pause"):
                await page.click("#btn-resume")
            await page.wait_for_function("document.pointerLockElement?.id === 'view'")
            room = game.rooms["greenhouse"]
            me = next(p for p in room.players.values() if not p.is_bot)
            for bot in room.players.values():
                bot.brain = None
            room._place(me, [14, 0, 10.5, 0])
            room._broadcast_spawns([me])
            await asyncio.sleep(.6)
            corrections.clear()

            async def sample(seconds, phase):
                until = loop.time() + seconds
                while loop.time() < until:
                    samples.append((phase, me.y, me.ground))
                    await asyncio.sleep(.018)

            await page.keyboard.down("w")
            await sample(2.05, "climb")
            await page.keyboard.up("w")
            await asyncio.sleep(.36)
            await sample(1.8, "rest")
            await page.keyboard.press("Space")
            await sample(1.5, "jump")
            await sample(1.2, "rest")
            await page.evaluate("document.exitPointerLock()")
            async with page.expect_download() as pending:
                await page.click("#perf-save")
            report = json.loads((await (await pending.value).path()).read_text(encoding="utf-8"))
            at_rest = [y for mark, y, _ in samples if mark == "rest"]
            jump = [y for mark, y, _ in samples if mark == "jump"]
            rise = max(jump)-2.7
            shake = max(at_rest)-min(at_rest)
            print(f"目标 RTT {ms} ms，测量 {report['samples'][-1]['rttMs']} ms，"
                  f"站立波动 {shake*1000:.3f} mm，跳高 {rise:.3f} m，纠偏 {len(corrections)} 次", flush=True)
            assert not errors, errors
            assert all(abs(y-2.7)<.001 for y in at_rest), (min(at_rest), max(at_rest), me.x, me.z)
            assert all(ground for phase, _, ground in samples if phase in ("rest", "climb"))
            assert rise > .6 and shake < .001 and not corrections and not any(row["corrections"] for row in report["samples"])
            await page.close()
            return rise
    finally:
        await runner.cleanup()


async def main():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="msedge")
        heights = [await simulate(browser, ms) for ms in (0, 80, 150)]
        # 服务端仅收到有限采样率的上报，可能没有刚好采到最高点。
        assert max(heights)-min(heights) < .04, heights
        await browser.close()


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), 110))
