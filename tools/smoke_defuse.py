"""用本机临时房间和两个浏览器验证爆破、瞄具、切换武器。先构建 client/dist。"""
import asyncio
import sys
from pathlib import Path

from aiohttp import web
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from main import Config, GameServer, build_app  # noqa: E402


async def snap(page, name):
    if "--preview" in sys.argv:
        folder = ROOT / "tools" / "preview"
        folder.mkdir(exist_ok=True)
        await page.screenshot(path=str(folder / f"{name}.jpg"), quality=93)


async def resume(page):
    await page.bring_to_front()
    if await page.is_visible("#pause"):
        await page.click("#btn-resume")
    await page.wait_for_function("document.pointerLockElement?.id === 'view'")


async def check(game, url):
    errors = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome", args=["--enable-unsafe-swiftshader"])
        host, guest = [await browser.new_page(viewport={"width": 1280, "height": 720}) for _ in range(2)]
        for page, primary in [(host, "yanlong"), (guest, "tianlong")]:
            page.set_default_timeout(15000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            await page.goto(url)
            await page.wait_for_selector("#defuse:enabled")
            await snap(page, "bastion-lobby")
            await page.click('[data-page="armory"]')
            await page.click(f'[data-gun="{primary}"]')
            await page.click('[data-slot="1"]')
            await page.click('[data-gun="chilong"]')
            await page.click('[data-slot="2"]')
            await page.click('[data-gun="longya"]')
            assert "900" in await page.inner_text("#weapon-info")
            await page.click('[data-page="home"]')
        await host.click("#create")
        await host.click('[data-mode="defuse"]')
        assert await host.is_hidden("#setup-maps") and await host.is_visible("#defuse-map")
        await host.uncheck("#autofill")
        await snap(host, "bastion-setup")
        await host.click("#deploy")
        await host.wait_for_selector("#waiting")
        code = await host.inner_text("#room-code")
        await guest.click("#join")
        await guest.fill("#code", code)
        await guest.click("#join-form button")
        await guest.wait_for_selector("#waiting")
        await host.bring_to_front()
        await host.click("#start")
        await host.wait_for_selector("#waiting", state="hidden")
        await resume(host)
        await host.wait_for_function("document.querySelector('#phase').textContent.includes('进攻')")
        room = game.rooms[code]
        red, blue = room.players.values()
        assert room.map.id == "bastion" and red.side == "red" and blue.side == "blue"
        assert red.loadout == ["yanlong", "chilong", "longya"], red.loadout
        room._place(red, [-16, 0, 6.75, 3.14])
        room._place(blue, [-16, 0, 11, 0])
        room._broadcast_spawns([red, blue])
        await host.wait_for_function("document.querySelector('#hint').textContent.includes('按住 E')")
        await host.mouse.down(button="right")
        await host.wait_for_selector('#scope.on[data-weapon="yanlong"] svg')
        await host.wait_for_timeout(500)
        await snap(host, "yanlong-aim")
        await host.mouse.up(button="right")
        await host.keyboard.press("2")
        await host.wait_for_timeout(650)
        await host.keyboard.down("f")
        await host.wait_for_timeout(500)
        assert red.weapon == "chilong" and not await host.is_visible("#scope")
        await host.keyboard.up("f")
        await host.keyboard.press("3")
        await host.wait_for_timeout(650)
        assert red.weapon == "longya"
        print("双客户端分队、炎龙开镜、赤龙禁用开镜、龙牙切换通过", flush=True)
        await host.keyboard.down("e")
        await host.wait_for_selector("#bomb-action")
        await host.keyboard.up("e")
        await host.wait_for_selector("#bomb-action", state="hidden")
        assert not room.actor and not room.planted
        await host.keyboard.down("e")
        await host.wait_for_selector("#bomb-action")
        await host.wait_for_timeout(950)
        await snap(host, "bastion-plant")
        await host.wait_for_function("document.querySelector('#phase').textContent.includes('引爆')")
        await host.keyboard.up("e")
        assert room.planted == "A"
        room._place(blue, [-16, 0, 10, 0])
        room._broadcast_spawns([blue])
        await resume(guest)
        await guest.keyboard.down("f")
        await guest.wait_for_selector('#scope.on[data-weapon="tianlong"] svg')
        await guest.wait_for_timeout(600)
        await snap(guest, "tianlong-aim")
        await guest.keyboard.up("f")
        # 安放后即便进攻方全灭，蓝队也必须继续拆除。红队不能借此观战对手。
        room._apply_hit(red, blue, 500, False, 0, 0, "tianlong")
        await host.wait_for_function("document.querySelector('#spectator-target').textContent.includes('等待爆破结果')")
        assert red.eliminated and room.state == "playing" and await host.is_hidden("#respawn")
        await guest.keyboard.down("e")
        await guest.wait_for_selector("#bomb-action")
        await guest.wait_for_timeout(1850)
        await snap(guest, "bastion-disarm")
        await guest.wait_for_function("document.querySelector('#phase').textContent.includes('结束')")
        await guest.keyboard.up("e")
        assert room.reason == "defused" and room.winner == "blue"
        assert not errors, errors
        print("中断、重新安放、倒计时、天龙开镜及蓝队拆除结算通过")
        await browser.close()


async def main():
    game = GameServer(Config(), bot_fill=0)
    runner = web.AppRunner(build_app(game))
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        await asyncio.wait_for(check(game, f"http://127.0.0.1:{runner.addresses[0][1]}/"), 90)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
