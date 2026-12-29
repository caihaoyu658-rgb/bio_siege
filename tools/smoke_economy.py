"""用临时持久服验证注册、资产、换端、私房、正式预览；不读写玩家的正式数据库。"""
import asyncio
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from aiohttp import web
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from main import Config, GameServer, Store, build_app  # noqa: E402
PREVIEW = ROOT / "tools" / "preview"


async def check(game, url):
    errors = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="msedge" if "--edge" in sys.argv else "chrome",
                                           args=["--enable-unsafe-swiftshader"])

        async def capture(page, name):
            if "--preview" in sys.argv:
                await page.wait_for_timeout(300)
                await page.screenshot(path=str(PREVIEW / (name + ".png")))

        async def new_page():
            page = await browser.new_page(viewport={"width": 1350, "height": 780})
            page.set_default_timeout(10000)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
            await page.goto(url)
            await page.wait_for_selector("#btn-play:enabled")
            return page

        async def signin(page, register=False):
            await page.click("#nickname")
            if register:
                await page.click('[data-auth="register"]')
                await page.fill("#alias", "温室巡逻员")
            await page.fill("#username", "sunray")
            await page.fill("#password", "temporary@9")
            await page.click("#authenticate")
            await page.wait_for_selector("#wallet")
            assert await page.inner_text("#player-name") == "温室巡逻员"

        page = await new_page()
        await signin(page, True)
        pid = game.store.users("sunray")[0]["playerId"]
        initial = game.store.profile(pid)
        assert initial["weapons"] == ["rifle", "pistol", "knife"] and not initial["ownedSkins"]
        game.store.edit_player(pid, {"revision": initial["revision"], "coins": 32000, "points": 2000})
        await page.reload()
        await page.wait_for_selector("#wallet")
        await capture(page, "store-lobby")
        await page.click('[data-page="shop"]')
        await page.click('[data-inspect="smg"]')
        await page.wait_for_selector('#exhibit[data-ready="smg"]')
        await capture(page, "store-offer")
        await page.click("[data-purchase]")
        await page.click("#exchange-pay")
        await page.click("[data-use]")
        await page.wait_for_selector("[data-use]:disabled")
        await page.click('[data-filter="skin"]')
        assert await page.input_value("#skin-source") == "smg"
        assert not await page.locator('[data-inspect="rifle_1"]').count()
        await page.select_option("#shop-order", "low")
        await page.select_option("#shop-owned", "no")
        await page.click('[data-inspect="smg_1"]')
        await page.click("#test-base")
        await page.click("#test-held")
        await page.click("#test-base")
        await page.wait_for_selector('#exhibit[data-ready="smg"]')
        await capture(page, "store-held")
        await page.click("#test-held")
        await page.click("[data-purchase]")
        await page.click("#exchange-pay")
        await page.click("[data-use]")
        await page.wait_for_selector("[data-use]:disabled")
        assert game.store.profile(pid)["skins"]["smg"] == "smg_1"
        await page.click('[data-page="armory"]')
        await page.wait_for_selector('#preview[data-ready="smg"]')
        await capture(page, "store-gear")
        await page.click('[data-page="infected"]')
        await page.click('[data-filter="zombie"]')
        await page.click('[data-inspect="hook"]')
        await page.wait_for_selector('#exhibit[data-ready="hook"]')
        await capture(page, "store-hook")
        await page.click("[data-use]")
        await page.wait_for_selector("[data-use]:disabled")
        await page.click('[data-page="draw"]')
        await page.click('[data-filter="dragon"]')
        await page.click('[data-inspect="yanlong"]')
        await page.wait_for_selector('#exhibit[data-ready="yanlong"]')
        await capture(page, "store-dragon")
        # 确认取消不得扣款，随后每次从剩余物品中无放回抽一件。
        await page.click("[data-purchase]")
        await page.click("#confirm [data-close]")
        pool = game.cfg.economy["pools"]["dragon"]
        points = game.store.profile(pid)["points"]
        for i in range(len(pool["weights"])):
            await page.click("[data-purchase]")
            await page.click("#exchange-pay")
            await page.wait_for_selector("#panel", state="hidden")
            await page.wait_for_selector("#prize[open]")
            assert await page.inner_text("#reward-name")
            if not i:
                await capture(page, "reward")
            await page.click("#prize button")
            assert game.store.profile(pid)["points"] == points - (i+1)*pool["price"]
        assert "已集齐" in await page.inner_text("#featured")
        assert {"yanlong", "tianlong"} <= set(game.store.profile(pid)["weapons"])
        assert not errors, errors
        print("注册、赠送、购买、装备、角色、抽空、资产核算通过", flush=True)
        other = await new_page()
        await signin(other)
        await other.click('[data-page="armory"]')
        await other.wait_for_selector('[data-finish="smg_1"].on')
        await other.click('[data-gun="yanlong"]')
        await other.wait_for_selector('[data-gun="yanlong"].on')
        await other.click('[data-page="home"]')
        await other.click("#create")
        await other.check("#autofill")
        await other.click('[data-fill="6"]')
        await other.click('[data-rounds="3"]')
        await other.click('#setup-maps [data-map="greenhouse"]')
        await other.click("#deploy")
        await other.wait_for_selector("#waiting")
        room = game.rooms[await other.inner_text("#room-code")]
        assert room.rounds == 3 and room.capacity == 6 and room.map.id == "greenhouse"
        human = next(p for p in room.players.values() if not p.is_bot)
        assert human.player_id == str(pid) and human.loadout[0] == "yanlong" and human.zclass == "hook"
        await other.select_option('#waiting .room-kit select[aria-label="主武器"]','tianlong')
        await other.click('#waiting .room-kit button')
        await other.wait_for_selector('#waiting output:has-text("已换装")')
        assert human.weapon=='tianlong'
        await other.click("#start")
        await other.wait_for_selector("#waiting", state="hidden")
        if await other.is_visible("#pause"):
            await other.click("#btn-resume")
        await other.wait_for_selector("#hud")
        await other.wait_for_function("document.pointerLockElement?.id==='view'")
        assert human.weapon=='tianlong'
        await capture(other, "store-playing")
        await other.keyboard.down("Tab")
        await other.wait_for_selector("#scoreboard")
        assert str(pid) in await other.inner_text("#scoreboard")
        assert len(room.players) == 6
        await other.keyboard.up("Tab")
        # 明确确认刷新，断开旧连接后由持久登录恢复。
        prompts = []
        async def allow_reload(dialog):
            prompts.append(dialog.type)
            await dialog.accept()
        other.once("dialog", allow_reload)
        await other.reload()
        assert prompts == ["beforeunload"], prompts
        await other.wait_for_selector("#rejoin:visible")
        await other.click("#rejoin")
        await other.wait_for_selector("#hud")
        await other.wait_for_selector("#waiting", state="hidden")
        assert room.players[human.id] is human
        assert pid not in game.reserved
        if not await other.is_visible("#pause"):
            await other.evaluate("document.exitPointerLock()")
        await other.click('#pause [data-render="smooth"]')
        await other.wait_for_function("document.querySelector('#view').width === 1080")
        await other.click("#btn-resume")
        await other.wait_for_function("document.pointerLockElement?.id==='view'")
        await other.wait_for_timeout(320)
        await other.evaluate("document.exitPointerLock()")
        await other.click('#pause [data-render="full"]')
        await other.wait_for_function("document.querySelector('#view').width === 1350")
        await other.click("#btn-leave")
        await other.wait_for_selector("#lobby")
        print("刷新页面续回原席位通过", flush=True)
        assert not errors, errors
        print("独立浏览器换端登录、持久配装、温室 6 人 3 局、英雄装备、Tab ID 通过", flush=True)
        await other.close()
        if "--all" in sys.argv:
            await page.bring_to_front()
            await page.set_viewport_size({"width": 580, "height": 385})
            count = 0
            for key, item in game.cfg.economy["items"].items():
                styles = ["fine", "cute"] if "style" in item else [""]
                for style in styles:
                    wid = item.get("weapon", key)
                    await page.goto(url + "?preview=" + wid + "&style=" + style + "&skin=" + (key if wid != key else ""))
                    await page.wait_for_selector('#asset-preview[data-ready="' + wid + '"]')
                    await capture(page, "model-" + key + ("-" + style if style else ""))
                    count += 1
            print("已用 WebGL2 渲染", count, "个预览", flush=True)
        await browser.close()
        assert not errors, errors


async def main():
    with TemporaryDirectory() as tmp:
        store = Store(Config(), Path(tmp) / "qa.sqlite3")
        game = GameServer(store.cfg)
        runner = web.AppRunner(build_app(game, store))
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", 0).start()
            await asyncio.wait_for(check(game, f"http://127.0.0.1:{runner.addresses[0][1]}/"), 220)
        finally:
            await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
