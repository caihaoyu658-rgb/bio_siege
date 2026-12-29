"""在同一客户端逐图检查包内封面、WebGL 场景、武器切换、开火和返回大厅。"""
import asyncio
from pathlib import Path
import sys

from aiohttp import web
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))
from main import Config, GameServer, build_app

SECTORS = ('tideport', 'cordon', 'terminus', 'silo', 'alpine')


async def check(game, url):
    preview = ROOT / 'tools/preview'
    preview.mkdir(exist_ok=True)
    errors = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel='chrome', args=['--enable-unsafe-swiftshader'])
        try:
            page = await browser.new_page(viewport={'width': 1280, 'height': 800})
            page.set_default_timeout(18000)
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
            page.on('response', lambda r: errors.append(r.url) if r.status >= 400 else None)
            await page.goto(url)
            await page.wait_for_selector('#btn-play:enabled')
            assert await page.inner_text('#map-title') == game.cfg.maps['tideport'].name
            for i, key in enumerate(SECTORS):
                await page.click('#map-cover')
                cards = page.locator('#map-options [data-map]')
                assert await cards.count() == len(game.cfg.maps)
                button = page.locator(f'#map-options [data-map="{key}"]')
                await button.wait_for()
                assert f'scene-{key}.webp' in await button.locator('.sheet').evaluate(
                    'el => getComputedStyle(el).backgroundImage')
                if i == 0:
                    assert await cards.first.get_attribute('data-map') == 'tideport'
                    await page.screenshot(path=preview/'sectors.png')
                await button.click()
                assert await page.inner_text('#map-title') == game.cfg.maps[key].name
                await page.click('#btn-play')
                await page.wait_for_selector('#identity-tag')
                if await page.is_visible('#pause'):
                    await page.click('#btn-resume')
                await page.wait_for_function("document.pointerLockElement?.id === 'view'")
                assert await page.inner_text('#location') == game.cfg.maps[key].name
                room = game.rooms[key]
                player = next(p for p in room.players.values() if not p.is_bot)
                for slot in ('1','2','3'):
                    await page.keyboard.press(slot)
                    await page.wait_for_function('n => document.querySelector("#slots .on")?.textContent.startsWith(n)',arg=slot)
                    await asyncio.sleep(.52)
                    assert player.weapon == player.loadout[int(slot)-1]
                    if key in ('tideport','cordon') or slot == '1':
                        await page.screenshot(path=preview/f'{key}-slot{slot}.jpg',quality=93)
                    if slot in ('1', '2'):
                        ammo = player.ammo[player.weapon]
                        before = ammo[0]
                        await page.mouse.click(640, 400)
                        for _ in range(40):
                            if ammo[0] < before:
                                break
                            await asyncio.sleep(.05)
                        assert ammo[0] < before, (key, player.weapon, before, ammo)
                await page.evaluate('document.exitPointerLock()')
                await page.click('#btn-leave')
                await page.wait_for_selector('#lobby')
                assert not errors, errors
                print(key, '选图、进房、切换三件武器、主副武器开火、离场正常', flush=True)
        except Exception:
            await page.screenshot(path=preview/'sector-error.jpg')
            if errors:
                print(errors, file=sys.stderr)
            raise
        finally:
            await browser.close()


async def main():
    cfg = Config()
    cfg.rules['prepTime'] = 120
    game = GameServer(cfg, bot_fill=6)
    runner = web.AppRunner(build_app(game), access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, '127.0.0.1', 0).start()
        await asyncio.wait_for(check(game, f'http://127.0.0.1:{runner.addresses[0][1]}/'), timeout=100)
    finally:
        await runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
