"""用临时数据库和本机浏览器检查防具选择、实战显示与预选。"""
import asyncio
from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from aiohttp.test_utils import TestServer
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from main import Config, GameServer, Store, build_app
from game.entity import ZOMBIE


async def check(page, url, game):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(16000)

    async def capture(name):
        if "--preview" in sys.argv:
            dest = ROOT / "tools" / "preview"
            dest.mkdir(exist_ok=True)
            await page.screenshot(path=dest / ("guard-" + name + ".png"))

    async def create(mode):
        await page.click("#create")
        await page.click(f'[data-mode="{mode}"]')
        await page.click('#setup-maps [data-map="warehouse"]')
        await page.click("#deploy")
        await page.wait_for_selector("#waiting-kit .kit-guard")
        return game.rooms[await page.inner_text("#room-code")]

    async def start(r):
        await page.click("#start")
        await page.wait_for_selector("#waiting", state="hidden")
        if await page.is_visible("#pause"):
            await page.click("#btn-resume")
        assert r.state == "prep"
        r.state_ends = r.now
        await page.wait_for_selector("#guard-meter")
        await page.wait_for_timeout(250)
        assert r.state == "playing"
        for p in r.players.values():
            if p.is_bot:
                p.brain = None
        return r.players[r.host]

    await page.goto(url)
    await page.click("#nickname")
    await page.click('[data-auth="register"]')
    await page.fill("#alias", "防具测试员")
    await page.fill("#username", "vesttest")
    await page.fill("#password", "local-test123")
    await page.click("#authenticate")
    await page.wait_for_selector("#wallet")
    await page.click('[data-page="armory"]')
    await page.click('[data-open="protection"]')
    assert await page.is_checked("#bio-suit")
    await page.check('#armor-options input[value="heavy"]')
    await capture("select")
    await page.click("#save-protection")
    await page.wait_for_selector("#panel", state="hidden")
    await page.reload()
    await page.wait_for_selector("#wallet")
    await page.click('[data-page="armory"]')
    await page.wait_for_selector('#protection-summary:has-text("重甲")')
    await page.click('[data-page="home"]')
    r = await create("tdm")
    selector = "#waiting-kit .kit-guard"
    assert await page.input_value(selector) == "heavy"
    await page.click("#bot-add")
    await capture("room")
    await page.select_option(selector, "light")
    await page.click("#waiting-kit button")
    await page.wait_for_selector('#waiting-kit output:has-text("已换装")')
    p = await start(r)
    enemy = next(q for q in r.players.values() if q.is_bot)
    await page.wait_for_selector('#guard-value:text-is("40 / 40")')
    p.shield_until = 0
    r._apply_hit(p, enemy, 100, False, 0, 0, enemy.weapon)
    await page.wait_for_selector('#guard-value:text-is("20 / 40")')
    assert p.hp == p.max_hp - 80
    await capture("armor")
    await page.evaluate("document.exitPointerLock()")
    await page.select_option("#pause .kit-guard", "heavy")
    await page.click("#pause .room-kit button")
    await page.wait_for_selector('#pause .room-kit output:has-text("下次复活")')
    assert p.armor_points == 20
    await page.click("#btn-leave")
    await page.wait_for_selector("#lobby")
    print("PASS saved armor, room kit, HUD, combat queue", flush=True)

    r = await create("coop")
    assert await page.input_value(selector) == "on"
    p = await start(r)
    await page.wait_for_selector('#guard-value:text-is("1 次")')
    enemy = next(q for q in r.players.values() if q.team == ZOMBIE)
    for i, q in enumerate(r.players.values()):
        r._place(q, [10, 0, i + 5, 0])
    r._place(p, [0, 0, 10.5, 0])
    r._place(enemy, [0, 0, 12, 0])
    r._broadcast_spawns(r.players.values())
    p.shield_until = enemy.attack_ready = 0
    assert r.zombie_attack(enemy, (0, 0, -1))
    await page.wait_for_selector('#guard-value:text-is("已失效")')
    await page.wait_for_selector('#guard-notice:has-text("挡住")')
    assert p.alive and p.hp == p.max_hp
    await capture("suit")
    assert not errors, errors
    print("PASS blocked claw, full HP, suit HUD", flush=True)


async def main():
    with TemporaryDirectory() as tmp, closing(Store(Config(), Path(tmp) / "test.sqlite3")) as store:
        game = GameServer(store.cfg)
        async with TestServer(build_app(game, store)) as server, async_playwright() as pw:
            browser = await pw.chromium.launch(channel="msedge" if "--edge" in sys.argv else "chrome")
            try:
                page = await browser.new_page(viewport={"width": 1280, "height": 720})
                await check(page, str(server.make_url("/")), game)
            finally:
                await browser.close()


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), 90))
