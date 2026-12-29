"""构建前端后运行 python tools/smoke_gunfight.py。仅使用本机临时端口。"""
import asyncio
import sys
from pathlib import Path

from aiohttp import web
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from main import Config, GameServer, build_app  # noqa: E402

# 检查战斗输入和房间导航保护的不同生效范围。
PROBE = """() => {
  const canvas = document.querySelector('#view')
  const events = []
  for (let i = 0; i < 6; ++i) {
    for (const type of ['keydown','keyup']) {
      events.push(new KeyboardEvent(type, { key:'Shift', code:i%2?'ShiftLeft':'ShiftRight',
        repeat:i===4, bubbles:true, cancelable:true }))
    }
  }
  for (const code of ['KeyW','KeyC','KeyX','KeyV','KeyR','Digit1','Space','Tab','ContextMenu','ArrowLeft']) {
    for (const type of ['keydown','keyup']) {
      events.push(new KeyboardEvent(type, {code, bubbles:true, cancelable:true}))
    }
  }
  for (const type of ['keydown','keyup'])
    events.push(new KeyboardEvent(type, {code:'KeyC',ctrlKey:true,bubbles:true,cancelable:true}))
  events.push(new WheelEvent('wheel', {deltaY:80,bubbles:true,cancelable:true}))
  const isBattle = !!document.pointerLockElement
  const results = events.map(e => !canvas.dispatchEvent(e) === isBattle)
  events.length = 0
  for (const [code,modifier] of [
      ['BrowserBack'],['BrowserForward'],['BrowserRefresh'],['Backspace'],['F5'],
      ['ArrowLeft','altKey'],['ArrowRight','altKey'],['Home','altKey'],
      ['KeyW','ctrlKey'],['KeyR','ctrlKey'],['KeyW','metaKey'],['F4','ctrlKey'],['KeyT','ctrlKey']]) {
    for (const type of ['keydown','keyup'])
      events.push(new KeyboardEvent(type,{code, [modifier]:true, bubbles:true,cancelable:true}))
  }
  for (const button of [1,2,3,4,5]) {
    for (const type of ['mousedown','mouseup','auxclick'])
      events.push(new MouseEvent(type,{button,bubbles:true,cancelable:true}))
  }
  events.push(new WheelEvent('wheel',{deltaX:90,deltaY:1,bubbles:true,cancelable:true}))
  events.push(new WheelEvent('wheel',{deltaY:90,shiftKey:true,bubbles:true,cancelable:true}))
  for (const type of ['pointerdown','pointermove','pointerup']) {
    events.push(new PointerEvent(type, {pointerType:'mouse', button:2,
      buttons:type==='pointerup'?0:2, bubbles:true, cancelable:true}))
  }
  for (const type of ['contextmenu', 'auxclick', 'mousemove']) {
    events.push(new MouseEvent(type, {button: type==='auxclick'?3:2, buttons:2, bubbles:true, cancelable:true}))
  }
  return [...results, ...events.map(e => !canvas.dispatchEvent(e))]
}"""


async def check(game, url):
    errors = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="msedge" if "--edge" in sys.argv else "chrome")
        host, guest = [await browser.new_page(viewport={"width": 1280, "height": 720}) for _ in range(2)]
        for page in (host, guest):
            page.set_default_timeout(15000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            await page.goto(url)
            await page.wait_for_selector("#gunfight:enabled")
        if "--preview" in sys.argv:
            await host.screenshot(path=str(ROOT / "tools/preview/tdm-lobby.png"))
        lobby = host
        async with lobby.context.expect_page() as opened:
            await lobby.click("#play-window")
        host = await opened.value
        host.on("pageerror", lambda e: errors.append(str(e)))
        host.set_default_timeout(12000)
        await host.wait_for_selector("#gunfight:enabled")
        assert await host.evaluate("!window.opener && history.length === 1")
        await host.click('[data-page="armory"]')
        await host.click('[data-gun="sniper"]')
        await host.click('[data-page="home"]')
        await host.click("#create")
        await host.click("#tdm-option")
        await host.click('#setup-maps [data-map="warehouse"]')
        assert not await host.is_checked("#autofill")
        await host.check("#autofill")
        assert await host.is_visible("#difficulty-settings")
        await host.uncheck("#autofill")
        assert not await host.is_visible("#difficulty-settings")
        await host.click("#deploy")
        await host.wait_for_selector("#waiting")
        assert all(await host.evaluate(PROBE))
        code = await host.inner_text("#room-code")
        assert not await host.is_enabled("#start")
        # 房主还在挑选难度时，好友刚好加入同一席位。
        await host.click('#members [data-seat="2"]')
        await host.wait_for_selector('#seat-picker[open]')
        await guest.evaluate("""() => {
            history.pushState(null,'','#test-current')
            history.pushState(null,'','#test-next')
            history.back()
        }""")
        await guest.wait_for_function("location.hash === '#test-current'")
        await guest.click("#join")
        await guest.fill("#code", code)
        await guest.click("#join-form button")
        await guest.wait_for_selector("#waiting")
        if await guest.evaluate("'navigation' in window"):
            assert await guest.evaluate("navigation.canGoBack && navigation.canGoForward")
            for direction in ['back','forward']:
                assert await guest.evaluate("""async direction => {
                    const {committed,finished} = navigation[direction]()
                    const results = await Promise.allSettled([committed,finished])
                    return results.every(r => r.status === 'rejected' && r.reason.name === 'AbortError')
                        && location.hash === '#test-current'
                }""", direction)
        await host.wait_for_selector("#start:enabled")
        await host.wait_for_selector('#seat-picker', state='hidden')
        assert "红队" in await host.inner_text("#members")
        assert not await guest.is_enabled("#bot-add")
        assert not await guest.is_enabled('#members [data-seat="5"]')
        await host.click('#members [data-seat="5"]')
        await host.click('#seat-picker [data-difficulty="easy"]')
        await guest.wait_for_selector('#members [data-seat="5"] .bot-easy')
        await host.click('#members [data-seat="5"]')
        await host.click('#seat-picker [data-difficulty="hard"]')
        await guest.wait_for_selector('#members [data-seat="5"] .bot-hard')
        await host.click('#members [data-seat="5"]')
        await host.click('#seat-remove')
        await guest.wait_for_selector('#members [data-seat="5"]:has-text("空位")')
        print("选位冲突、客人权限、指定席位添加、改难度和移除同步通过")
        await guest.click('#room-teams [data-side="blue"]')
        await host.wait_for_selector('#start:disabled')
        await host.click('#bot-add')
        await guest.wait_for_selector('#bot-count:text-is("1")')
        await host.wait_for_selector('#start:enabled')
        await guest.click('#room-teams [data-side="red"]')
        await host.wait_for_selector('#members .red')
        await host.click('#bot-clear')
        await guest.wait_for_selector('#bot-count:text-is("0")')
        print("双方换队、增减人机和开始条件同步通过")
        await host.bring_to_front()
        await host.click("#start")
        await host.wait_for_selector("#waiting", state="hidden")
        if await host.is_visible("#pause"):
            await host.click("#btn-resume")
        await host.wait_for_function("document.pointerLockElement?.id === 'view'")
        await host.wait_for_function("document.querySelector('#phase').textContent.includes('20')")
        room = game.rooms[code]
        blue, red = room.players.values()
        assert blue.side == "blue" and red.side == "red"
        print("双客户端进房与分队通过")
        await host.keyboard.down("f")
        await host.wait_for_selector("#scope.on")
        await host.mouse.move(680, 370, steps=5)
        await host.evaluate("window.dispatchEvent(new Event('blur'))")
        await host.wait_for_selector("#scope.on", state="detached")
        await host.keyboard.up("f")
        assert await host.evaluate("document.activeElement === document.pointerLockElement")
        assert all(await host.evaluate(PROBE))
        await host.keyboard.down("Control")
        await host.keyboard.press("r")
        await host.keyboard.press("1")
        await host.keyboard.up("Control")
        await host.keyboard.press("F3")
        await host.wait_for_selector("#perf")
        await host.keyboard.press("F3")
        await host.wait_for_selector("#perf", state="hidden")
        for _ in range(6):
            await host.keyboard.press("Shift")
        await host.mouse.down(button="right")
        await host.wait_for_selector("#scope.on")
        yaw = blue.yaw
        await host.mouse.move(340, 310, steps=6)
        await host.wait_for_timeout(180)
        assert abs(blue.yaw - yaw) > 0.01, "按住右键移动鼠标时视角没有转动"
        await host.mouse.up(button="right")
        await host.wait_for_selector("#scope.on", state="detached")
        assert await host.evaluate("history.length === 1")
        await host.evaluate("history.back()")
        await host.wait_for_timeout(450)
        assert await host.evaluate("!!document.pointerLockElement && history.length === 1")
        assert len(room.players) == 2
        print("右键拖动、连续 Shift 和独立窗口返回保护通过")
        room._place(blue, [0, 0, 12, 0])
        room._place(red, [0, 0, 7, 3.14])
        room._broadcast_spawns([blue, red])
        await host.wait_for_timeout(550)
        # 测试机速度和是否截图都会影响时间，等开场保护结束后再检查计分和徽章。
        while room.now < red.shield_until:
            await asyncio.sleep(.05)
        if "--preview" in sys.argv:
            await host.screenshot(path=str(ROOT / "tools/preview/tdm-play.png"))
        await host.mouse.down(button="right")
        await host.wait_for_selector("#scope.on")
        await host.mouse.down()
        try:
            await host.wait_for_function("document.querySelector('#n-human').textContent === '1'", timeout=4500)
        finally:
            await host.mouse.up()
            await host.mouse.up(button="right")
        assert red.deaths == blue.kills == 1
        assert await host.locator('#streak[data-kind="human"][data-chain="1"]').is_visible()
        await guest.wait_for_selector("#respawn")
        assert await guest.is_hidden("#streak")
        if "--preview" in sys.argv:
            await host.screenshot(path=str(ROOT / "tools/preview/tdm-medal.png"))
        await host.keyboard.press("m")
        assert await host.input_value("#vol-2") == "0"
        await host.keyboard.press("m")
        assert float(await host.input_value("#vol-2")) > 0
        await guest.wait_for_selector("#respawn", state="hidden")
        assert red.alive and red.hp == red.max_hp
        async def check_crouch(key):
            await host.keyboard.down(key)
            try:
                for _ in range(40):
                    if blue.crouch:
                        break
                    await asyncio.sleep(.05)
                assert blue.crouch, f"服务端未收到 {key} 蹲下"
            finally:
                await host.keyboard.up(key)
            for _ in range(40):
                if not blue.crouch:
                    return
                await asyncio.sleep(.05)
            raise AssertionError(f"松开 {key} 未站起")
        await host.keyboard.down("Control")
        await host.wait_for_timeout(250)
        assert not blue.crouch
        await host.keyboard.up("Control")
        await host.keyboard.press("Shift+w")
        await host.keyboard.down("w")
        await check_crouch("c")
        await host.keyboard.up("w")
        await host.keyboard.down("Tab")
        await host.wait_for_selector("#scoreboard")
        assert "阵亡" in await host.inner_text("#scoreboard")
        await host.keyboard.up("Tab")
        await host.evaluate("document.exitPointerLock()")
        await host.wait_for_selector("#pause")
        assert await host.evaluate("history.length === 1")
        assert all(await host.evaluate(PROBE))
        assert await host.get_attribute('#pause [data-crouch="KeyC"]', 'aria-pressed') == 'true'
        await host.click('#pause [data-crouch="KeyV"]')
        await host.click('#pause [data-aim="toggle"]')
        await host.click("#btn-resume")
        await host.wait_for_function("document.pointerLockElement?.id === 'view'")
        await check_crouch("v")
        await host.mouse.click(600, 360, button="right")
        await host.wait_for_selector("#scope.on")
        await host.mouse.move(570, 355, steps=5)
        await host.mouse.click(570, 355, button="right")
        await host.wait_for_selector("#scope.on", state="detached")
        await host.evaluate("document.exitPointerLock()")
        await host.wait_for_selector("#pause")
        print("按住 F、单击右键切换瞄准均通过")
        # 真实尝试关闭独立测试窗口，取消后应仍在原房间。
        async with host.expect_event('dialog', timeout=5000) as prompt:
            await host.close(run_before_unload=True)
        dialog = await prompt.value
        assert dialog.type == 'beforeunload'
        await dialog.dismiss()
        await host.wait_for_selector("#pause")
        assert len(room.players) == 2
        await host.click("#btn-leave")
        await guest.wait_for_selector("#waiting")
        assert not await guest.is_enabled("#start")
        await guest.click("#waiting [data-leave]")
        await guest.wait_for_selector("#lobby")
        await guest.bring_to_front()
        if await guest.evaluate("'navigation' in window"):
            status = await guest.evaluate("""async () => {
                const snap = () => [location.hash, navigation.currentEntry.index,
                    navigation.canGoForward, document.documentElement.className, history.length]
                const before = snap()
                try { await navigation.forward().finished } catch (e) { return [before, e.message, snap()] }
                return [before, 'ok', snap()]
            }""")
            assert status[2][0] == '#test-next', status
        await host.wait_for_selector("#lobby")
        assert await host.evaluate("window.dispatchEvent(new Event('beforeunload',{cancelable:true}))")
        assert await host.evaluate("""() => !document.documentElement.classList.contains('in-room') &&
            window.dispatchEvent(new KeyboardEvent('keydown',{code:'BrowserBack',cancelable:true})) &&
            window.dispatchEvent(new MouseEvent('mouseup',{button:4,cancelable:true}))""")
        print("计分、重生、暂停、离场及输入恢复通过")
        await host.click('[data-open="settings"]')
        assert await host.get_attribute('#settings [data-aim="toggle"]', "aria-pressed") == "true"
        assert await host.get_attribute('#settings [data-crouch="KeyV"]', 'aria-pressed') == 'true'
        await host.click('#settings [data-crouch="KeyX"]')
        await host.click("#settings [data-close]")
        await host.reload()
        await host.wait_for_selector('#gunfight:enabled')
        assert await host.text_content('#crouch-key') == 'X'
        print("蹲下改键、取消关页、离房解除确认和刷新保留键位通过")
        await host.click('#create')
        await host.click('#setup [data-mode="infection"]')
        await host.check('#autofill')
        await host.click('#deploy')
        await host.wait_for_selector('#waiting')
        await host.click('#room-sizes [data-capacity="12"]')
        await host.wait_for_selector('#bot-count:text-is("11")')
        assert await host.get_attribute('[data-capacity="12"]','aria-pressed') == 'true'
        await host.select_option('#initial-zombies', '4')
        await host.wait_for_selector('#opening-preview:has-text("4 只僵尸")')
        if "--room-preview" in sys.argv:
            await host.screenshot(path=str(ROOT / "tools/preview/room-infection-custom.png"))
        await host.click('#room-sizes [data-capacity="6"]')
        await host.wait_for_selector('#bot-count:text-is("5")')
        await host.click('#bot-remove')
        await host.wait_for_selector('#bot-count:text-is("4")')
        await host.select_option('#initial-zombies', '2')
        await host.wait_for_selector('#opening-preview:has-text("3 名人类")')
        for pos, difficulty in [(2,'easy'), (5,'hard')]:
            await host.click(f'#members [data-seat="{pos}"]')
            await host.click(f'#seat-picker [data-difficulty="{difficulty}"]')
            await host.wait_for_selector(f'#members [data-seat="{pos}"] .bot-{difficulty}')
        await host.click('#members [data-seat="3"]')
        await host.click('#seat-remove')
        await host.wait_for_selector('#members [data-seat="3"] .seat-plus')
        if "--room-preview" in sys.argv:
            await host.screenshot(path=str(ROOT / "tools/preview/room-bot-seats.png"))
        await host.click('#members [data-seat="6"]')
        await host.wait_for_selector('#seat-picker[open]')
        if "--room-preview" in sys.argv:
            await host.screenshot(path=str(ROOT / "tools/preview/room-bot-picker.png"))
        await host.keyboard.press('Escape')
        await host.wait_for_selector('#seat-picker', state='hidden')
        await host.click('#members [data-seat="6"]')
        await host.click('#seat-picker [data-difficulty="hard"]')
        await host.wait_for_selector('#members [data-seat="6"] .bot-hard')
        code = await host.inner_text("#room-code")
        await host.click('#start')
        await host.wait_for_selector('#waiting', state="hidden")
        room = game.rooms[code]
        assert room.initial_zombies == 2 and len(room.players) == 5
        assert {p.seat: p.bot_difficulty for p in room.players.values() if p.is_bot} == {
            2: "easy", 4: "normal", 5: "hard", 6: "hard"}
        print("跳过空位，2 号休闲、4 号标准、5 和 6 号困难按实际座号开局通过")
        for choice in ['back', 'join']:
            await guest.click('#join')
            await guest.fill('#code', code)
            await guest.click('#join-form button')
            await guest.wait_for_selector('#room-preview')
            assert await guest.inner_text('#preview-code') == code and room.real_count() == 1
            await guest.click(f'#room-preview [value="{choice}"]')
            await guest.wait_for_selector('#room-preview',state='hidden')
            if choice == 'back':
                await guest.wait_for_selector('html:not(.in-room) #lobby')
                assert room.real_count() == 1
        await guest.wait_for_selector('#pause')
        assert room.real_count() == 2
        await guest.click('#btn-leave')
        await host.evaluate('document.exitPointerLock()')
        await host.click('#btn-leave')
        await host.wait_for_selector('#lobby')
        print("感染房人数、开局僵尸预览、取消中途加入及确认补位通过")
        await host.click("#gunfight")
        await host.wait_for_selector("#hud")
        await host.wait_for_function("document.querySelector('#hint').textContent.includes('等待对手')")
        assert not errors, errors
        print("公开枪战等待通过")
        await browser.close()


async def main():
    game = GameServer(Config(), bot_fill=0)
    runner = web.AppRunner(build_app(game))
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        await asyncio.wait_for(check(game, f"http://127.0.0.1:{runner.addresses[0][1]}/"), 80)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
