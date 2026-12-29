"""本机管理台冒烟测试。使用内存测试服及两个随机回环端口，不占用实际游戏服。"""
import asyncio
from pathlib import Path
import sys

from aiohttp import web
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from main import Config, GameServer, build_app, build_editor


async def check(game, editor_url, game_url):
    credentials = {"username":"测试玩家","password":"测试密码-888"}
    await game.store.authenticate(credentials, True)
    errors = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="msedge" if "--edge" in sys.argv else "chrome")
        page = await browser.new_page(viewport={"width":1440,"height":900})
        page.set_default_timeout(6000)
        page.on('pageerror', lambda exc:errors.append(str(exc)))
        if "--no-webgl" in sys.argv:
            await page.route("**/?preview=*", lambda route:route.fulfill(body=''))
        await page.goto(editor_url)
        await page.wait_for_selector('[data-path="weapons.weapons.rifle.damage"]')
        if "--preview" in sys.argv:
            await page.wait_for_timeout(800)
            (ROOT/'tools'/'preview').mkdir(exist_ok=True)
            await page.screenshot(path=str(ROOT/'tools'/'preview'/'editor.png'))
        async def select(category, choice):
            await page.click(f'[data-category="{category}"]')
            await page.click(f'[data-choice="{choice}"]')
        async def preview(item):
            if "--no-webgl" not in sys.argv:
                await page.frame_locator('iframe').locator(f'#asset-preview[data-ready="{item}"]').wait_for()
        await preview('rifle')
        fixed='[data-path="weapons.weapons.rifle.bioBonus"]'
        await page.fill(fixed,'20')
        await page.fill('#kills','1')
        await page.fill('#lostHumans','1')
        assert '61.2' in await page.inner_text('#calc')  # 34 × (1 + 20% + 30% + 30%)
        await page.fill('[data-path="weapons.weapons.rifle.damage"]', "49")
        await page.click('#save')
        await page.reload()
        await page.wait_for_selector('[data-path="weapons.weapons.rifle.damage"]')
        assert await page.input_value('[data-path="weapons.weapons.rifle.damage"]') == '49'
        assert await page.input_value(fixed)=='20'
        await preview('rifle')
        await page.click('[data-choice="pistol"]')
        await page.fill('[data-path="weapons.weapons.pistol.bioBonus"]','15')
        await page.click('[data-choice="knife"]')
        assert not await page.locator('[data-path$=".bioBonus"]').count()
        await preview('knife')
        await page.check('#heavy')
        assert '780' in await page.inner_text('#calc')
        await select('role', 'swat')
        await preview('swat')
        await page.select_option('[data-path="economy.items.swat.style"]','cute')
        await preview('swat')
        await select('weapon','tianlong')
        await page.fill('[data-path="rules.dragonBurst.burstDamage"]','182')
        await select('zombie', 'general')
        assert await page.locator('[data-path^="zombies.classes."][data-path$=".hp"]').count()==len(game.cfg.zombies)
        await page.fill('[data-path="zombies.classes.brute.hp"]','4123')
        await select('zombie', 'brute')
        await preview('brute')
        await page.check('#skill')
        assert '50' in await page.inner_text('#calc')
        await select('hero','tiers')
        await page.fill('[data-path="rules.heroes.tiers.5.hp"]','1400')
        await page.click('[data-choice="general"]')
        await page.fill('[data-path="rules.bulletBonus.perInfection"]','35')
        await select('room', 'match')
        await page.select_option('[data-path="rules.match.default"]','3')
        await select('store','starter')
        await page.select_option('[data-starter="human"]','scout')
        await page.click('[data-choice="smg"]')
        await preview('smg')
        await page.fill('[data-path="economy.items.smg.price"]','333')
        await page.fill('#lookup','100001')
        await page.click('#loadLookup')
        await page.wait_for_selector('#calc:has-text("还差 333 金币")')
        await page.wait_for_selector('#calc:has-text("100001")')
        await select('pool','dragon')
        await page.click('#trialDraw')
        assert '10' in await page.inner_text('#calc')
        await select('rewards','trial')
        await page.click('#simulate')
        await page.wait_for_selector('#result .kpis')
        assert '240' in await page.inner_text('#result')
        await page.click('[data-choice="multiplayer"]')
        await page.click('#rankBoard')
        await page.wait_for_selector('#result tbody tr')
        board=await page.locator('#result tbody tr').all_inner_texts()
        assert len(board)==5 and '240 / 12' in board[2] and board[3].startswith('4')
        await page.click('#publish')
        await page.wait_for_selector('#confirmDialog[open]')
        await page.fill('#note','临时发布')
        await page.click('#confirm')
        await page.wait_for_selector('#version:has-text("V2")')
        assert game.cfg.rules['heroes']['tiers']['5']['hp']==1400
        assert game.cfg.economy['items']['swat']['style']=='cute'
        assert game.cfg.economy['items']['smg']['price']==333
        assert game.cfg.rules["dragonBurst"]["burstDamage"]==182
        assert game.cfg.zombies["brute"]["hp"]==4123
        assert game.cfg.weapons['rifle']['damage']==49
        assert game.cfg.weapons['rifle']['bioBonus']==20 and game.cfg.weapons['pistol']['bioBonus']==15
        assert game.cfg.rules['bulletBonus']['perInfection']==35
        assert game.store.new_profile('新号')['human']=='scout'
        initial = game.store.profile(100001)
        assert initial['human']=='swat'

        # 内存服允许游客，从商城打开登录框。之后只在编辑器操作，大厅保留同一页。
        lobby = await browser.new_page(viewport={"width":1440,"height":900})
        lobby.set_default_timeout(7500)
        lobby.on('pageerror', lambda exc:errors.append(str(exc)))
        await lobby.goto(game_url)
        await lobby.wait_for_selector('#btn-play:enabled')
        await lobby.click('[data-page="shop"]')
        await lobby.click('[data-inspect="smg"]')
        await lobby.click('[data-use]')
        await lobby.fill('#username', credentials['username'])
        await lobby.fill('#password', credentials['password'])
        await lobby.click('#authenticate')
        await lobby.wait_for_selector('#wallet')
        await lobby.click('[data-page="armory"]')
        await lobby.wait_for_selector('[data-gun="rifle"].on')
        assert '+20%' in await lobby.inner_text('#weapon-info')
        await lobby.wait_for_selector('[data-gun="smg"] .availability')
        assert await lobby.inner_text('#coins') == '0' and await lobby.inner_text('#points') == '0'

        await select('players','100001')
        await page.wait_for_selector('#playerForm #coins')
        assert await page.is_hidden('#save') and await page.is_hidden('#publish')
        assert await page.is_disabled('#reviewUser')
        await page.fill('#coins','742')
        await page.fill('#points','38')
        await page.get_by_text('武器 · 3',exact=True).click()
        await page.check('[data-owned="smg"]')
        await page.wait_for_selector('#dirty:has-text("未写入")')
        await page.click('[data-category="store"]')
        await page.wait_for_selector('#dialogTitle:has-text("放弃 #100001")')
        await page.click('#cancel')
        assert await page.input_value('#coins') == '742' and await page.is_checked('[data-owned="smg"]')
        await page.click('#reviewUser')
        await page.wait_for_selector('#confirmDialog[open]')
        assert '发到背包' in await page.inner_text('#dialogBody')
        assert game.store.profile(100001) == initial
        await page.click('#confirm')
        await page.wait_for_selector('#notice:has-text("账号已更新")')
        granted = game.store.profile(100001)
        assert (granted['coins'], granted['points']) == (742, 38)
        assert 'smg' in granted['weapons'] and granted['loadout'] == initial['loadout']
        await lobby.bring_to_front()
        await lobby.wait_for_selector('#coins:text-is("742")')
        assert await lobby.inner_text('#points') == '38'
        assert await lobby.is_visible('[data-gun="rifle"].on')
        assert await lobby.is_visible('[data-gun="smg"]:not(:has(.availability))')

        # 刷新可选搭配只演算。第二次确认写入后，军械库自动更新为新搭配。
        await page.get_by_text('皮肤 · 0',exact=True).click()
        await page.check('[data-owned="smg_1"]')
        await page.click('#repair')
        await page.wait_for_selector('#skin-smg option[value="smg_1"]', state='attached')
        await page.select_option('#slot-0','smg')
        await page.select_option('#skin-smg','smg_1')
        await page.wait_for_selector('#dirty:has-text("未写入")')
        await page.click('#saveUser')
        await page.wait_for_selector('#confirmDialog[open]')
        assert game.store.profile(100001) == granted
        await page.click('#confirm')
        await page.wait_for_selector('#notice:has-text("账号已更新")')
        profile = game.store.profile(100001)
        assert profile['loadout'][0]=='smg' and profile['skins']['smg']=='smg_1'
        await lobby.bring_to_front()
        await lobby.wait_for_selector('[data-gun="smg"].on')
        if "--no-webgl" not in sys.argv:
            await lobby.wait_for_selector('[data-finish="smg_1"].on')
        await lobby.close()
        print('已验证编辑器预览不落库、发放不自动装备、大厅无需刷新同步双币与配装', flush=True)
        # 核对期间的结算不能被旧表单覆盖。更新未编辑的金币后必须再核对一次。
        await page.select_option('#currency','points')
        await page.fill('#delta','7')
        await page.click('#reviewUser')
        await page.wait_for_selector('#confirmDialog[open]')
        game.store.reward(100001,'smoke-reward',11,0,{})
        await page.click('#confirm')
        await page.wait_for_selector('#confirm:text-is("保留修改并更新余额")')
        await page.click('#confirm')
        assert await page.input_value('#coins') == '753' and await page.input_value('#points') == '45'
        assert game.store.profile(100001)['points'] == 38
        await page.click('#reviewUser')
        await page.click('#confirm')
        await page.wait_for_selector('#reviewUser:disabled')
        await page.wait_for_selector('#dirty:has-text("已读取存档")')
        profile=game.store.profile(100001)
        assert profile['coins']==753 and profile['points']==45
        assert sum(row['kind']=='admin' for row in game.store.history(100001))==3
        print('已验证切页取消、并发奖励冲突、重新核对和增减量只计一次', flush=True)
        await select('versions','v1')
        await page.click('#restore')
        await page.click('#confirm')
        await page.click('#publish')
        await page.click('#confirm')
        await page.wait_for_selector('#version:has-text("V3")')
        assert game.cfg.weapons['rifle']['damage']!=49
        assert game.cfg.weapons['rifle']['bioBonus']==0 and game.cfg.rules['bulletBonus']['perInfection']==30
        assert game.store.profile(100001)==profile
        if "--all-fields" in sys.argv:
            total = 0
            for category in await page.locator('[data-category]').evaluate_all('xs=>xs.map(x=>x.dataset.category)'):
                await page.click(f'[data-category="{category}"]')
                await page.wait_for_selector(f'[data-category="{category}"].active')
                for choice in await page.locator('[data-choice]').evaluate_all('xs=>xs.map(x=>x.dataset.choice)'):
                    await page.click(f'[data-choice="{choice}"]')
                    await page.wait_for_selector(f'.eyebrow:text-is("{category} / {choice}")')
                    if category=='versions' and choice.startswith('v'):
                        await page.wait_for_selector('#restore')
                    assert not await page.locator('#notice.bad:visible').count(), await page.inner_text('#notice')
                    assert not await page.locator('input[data-path]:invalid').count(), (category,choice)
                    total += 1
            print(f'已核对 {total} 个编辑器条目')
        assert not errors,errors
        await browser.close()
        print('已验证编辑器草稿恢复、规则与商城、试算、发布、玩家发放及版本恢复')


async def main():
    game = GameServer(Config())
    public = web.AppRunner(build_app(game))
    await public.setup()
    try:
        await web.TCPSite(public,'127.0.0.1',0).start()
        admin = web.AppRunner(build_editor(game, public.addresses[0][1]))
        await admin.setup()
        try:
            await web.TCPSite(admin,'127.0.0.1',0).start()
            editor_url = f"http://127.0.0.1:{admin.addresses[0][1]}/"
            game_url = f"http://127.0.0.1:{public.addresses[0][1]}/"
            await asyncio.wait_for(check(game, editor_url, game_url), 75)
        finally:
            await admin.cleanup()
    finally:
        await public.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
