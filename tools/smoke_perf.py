"""本地 Chrome 性能回归。先打包 client，运行 python tools/smoke_perf.py [--4k]。"""
from __future__ import annotations

import asyncio
import json
import random
import sys
from pathlib import Path

from aiohttp import web
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from main import Config, GameServer, build_app  # noqa: E402


async def check(game: GameServer, url: str) -> None:
    errors = []
    uhd = "--4k" in sys.argv
    greenhouse = "--greenhouse" in sys.argv
    map_id = "greenhouse" if greenhouse else "dock"
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome")
        page = await browser.new_page(
            viewport={"width": 2560, "height": 1440} if uhd else {"width": 1280, "height": 800},
            device_scale_factor=1.5 if uhd else 1)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(20000)
        await page.goto(url)
        await page.wait_for_selector("#btn-play:enabled")
        if "--smooth" in sys.argv:
            await page.click('[data-open="settings"]')
            await page.click('#settings [data-render="smooth"]')
            await page.click('#settings [data-close]')
        await page.click("#map-cover")
        await page.click(f'#map-options [data-map="{map_id}"]')
        if greenhouse:
            await page.click('[data-page="armory"]')
            await page.click('[data-gun="yanlong"]')
            await page.click('[data-page="home"]')
        await page.click("#btn-play")
        await page.wait_for_selector("#hud")
        if await page.is_visible("#pause"):
            await page.click("#btn-resume")
        await page.wait_for_function("document.pointerLockElement?.id === 'view'")
        room = game.rooms[map_id]
        assert len(room.players) == 16
        me = next(p for p in room.players.values() if not p.is_bot)
        for p in room.players.values():
            p.brain = None
        if greenhouse:
            for idx, actor in enumerate(room.players.values()):
                if actor.is_bot:
                    actor.loadout[0] = actor.weapon = "yanlong" if idx % 2 else "tianlong"
                    actor.human_id = ["scout", "swat", "research", "rescue"][idx % 4]
                    actor.styles[actor.human_id] = "cute" if idx % 3 else "fine"
            room.broadcast_info(list(room.players.values()))
        room._last_mothers = {me.id}
        room._start_playing()
        other = next(p for p in room.players.values() if p.is_bot and p.mother)
        await page.keyboard.press("F3")
        await page.wait_for_selector("#perf")
        await asyncio.sleep(2.5)
        # 固定镜头转速和事件顺序。保留真实的网络传输、变异、伤害反馈和渲染流程。
        initial_yaw = me.yaw
        await page.evaluate("""() => {
          function turn() {
            window.dispatchEvent(new PointerEvent('pointermove', {pointerType:'mouse', button:-1, movementX:32}))
            window.turn = requestAnimationFrame(turn)
          }
          turn()
        }""")
        await asyncio.sleep(0.7)
        room.infect(me, other)
        await asyncio.sleep(1.15)
        room.send(me, {"t":"hurt", "by":other.id, "dmg":75, "kb":[0,0], "slow":0.03})
        await asyncio.sleep(1.65)
        assert abs(me.yaw - initial_yaw) > 0.1
        await page.evaluate("cancelAnimationFrame(window.turn); document.exitPointerLock()")
        await page.wait_for_selector("#pause")

        async def export(button):
            async with page.expect_download() as pending:
                await page.click(button)
            path = await (await pending.value).path()
            return json.loads(path.read_text(encoding="utf-8"))

        report = await export("#perf-save")
        assert any(e["type"] == "pointer-unlock" for e in report["inputEvents"])
        rows = report["samples"]
        assert any(row["server"] and row["server"]["hz"] > 0 for row in rows)
        assert {"infected", "hurt"} <= {e["type"] for row in rows for e in row["events"]}
        turns = [row["turnPeakMs"] for row in rows if row["turnFrames"]]
        print(rows[-1]["width"], "×", rows[-1]["height"], "转头帧间隔峰值", max(turns), "ms")
        print("含刚进场的采样", report["summary"])
        print("转向采样", [(r["p95Ms"],r["maxDrawCalls"],r["maxTriangles"],r["gpuPeakMs"], r["hint"])
                            for r in rows if r["turnFrames"]])
        if "--report" in sys.argv:
            dest = ROOT / "tools" / "preview" / ("perf-" + map_id + ("-4k" if uhd else "") + ("-smooth" if "--smooth" in sys.argv else "") + ".json")
            dest.parent.mkdir(exist_ok=True)
            dest.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        await page.click("#btn-leave")
        await page.wait_for_selector("#lobby")
        await page.reload()
        await page.click('[data-open="settings"]')
        assert await export("#perf-last") == report
        assert not errors, errors
        print("F3、事件标记、服务器统计、暂停导出与刷新后导出均通过")
        await browser.close()


async def main() -> None:
    random.seed(245)
    cfg = Config()
    cfg.rules.update(prepTime=120, botFill=16)
    game = GameServer(cfg)
    runner = web.AppRunner(build_app(game))
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        await asyncio.wait_for(check(game, f"http://127.0.0.1:{runner.addresses[0][1]}/"), 60)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
