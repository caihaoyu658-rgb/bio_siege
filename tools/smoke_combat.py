"""已打包客户端 + 内存服务器，验证浏览器内主动变身、重击、盲怒和多局结算。

仅测试进程控制阵营、准备倒计时与人机输入。真实的客户端使用键鼠和 WebSocket。
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import sys
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))

from main import build_app, Config, DIST, GameServer, Store
from game.entity import HUMAN, ZOMBIE


async def check(game, url):
    errors = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome", args=["--enable-unsafe-swiftshader"])
        page = await browser.new_page(viewport={"width": 1200, "height": 720})
        page.set_default_timeout(22000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        try:
            await page.goto(url)
            await page.click("#btn-play:enabled")
            await page.wait_for_selector("#identity-tag")
            if await page.is_visible("#pause"):
                await page.click("#btn-resume")
            await page.wait_for_function("document.pointerLockElement?.id === 'view'")
            await page.wait_for_selector("#battle-series")
            room = next(r for r in game.rooms.values() if r.real_count())
            p = next(q for q in room.players.values() if not q.is_bot)
            bots = [q for q in room.players.values() if q.is_bot]
            for q in bots:
                q.brain = None
            assert p.player_id in await page.inner_text("#identity-tag")
            # 第一局确保测试员是人类，母体和普通感染体均由人机担任。
            with patch('game.room.random.sample', lambda pool, n: sorted(pool, key=lambda q: q is p)[:n]):
                room._start_playing()
            assert p.team == HUMAN and sum(q.team == ZOMBIE for q in bots) == 2
            mother = next(q for q in bots if q.mother)
            await page.wait_for_selector('#weapon-boost:has-text("+20%")')
            assert p.bonus == 0
            # 回放服务器确认的飞龙消息，实际命中与模式差异另由服务端测试覆盖。
            from game.combat import facing
            end = [a + b*48 for a,b in zip(p.eye(), facing(p))]
            room.broadcast({"t":"shot","w":"tianlong","id":p.id,"o":p.eye(),"e":[end]})
            await asyncio.sleep(.95)
            # 队友的击杀广播只写入右上角战报。
            ally = next(q for q in bots if q.team == HUMAN)
            room.broadcast({"t": "kill", "by": ally.id, "victim": mother.id,
                            "w": "rifle", "head": True, "eliminated": False})
            await page.wait_for_selector('#feed .x:has-text("爆头")')
            assert await page.is_hidden("#streak")
            for q in bots:
                if q.team == HUMAN:
                    room.infect(q, mother)
            await page.wait_for_selector('#boost-value:text-is("+90%")')
            await page.keyboard.press("2")
            await page.wait_for_selector('#weapon-boost:has-text("+15%")')
            assert p.bonus == 90
            print("已验证三名队友被感染累计 +90%，主副武器独立显示固定加成", flush=True)
            # 增伤消息在 hit 私发和 kill 广播之后到达，此时每个目标应只计一次。
            for i, target in enumerate(bots[:2], 1):
                room._damage_zombie(target, p, target.hp, i == 2, 0, 0, "pistol")
                await page.wait_for_selector(f'#boost-value:text-is("+{p.bonus}%")')
                badge = page.locator(f'#streak[data-kind="mutant"][data-chain="{i}"]')
                assert await badge.is_visible()
                assert await badge.evaluate("el => el.classList.contains('head')") == (i == 2)
            await page.wait_for_function("document.querySelector('#hint').textContent.includes('变身')")
            await page.keyboard.press("h")
            await page.wait_for_selector("#hero-select article.ready")
            assert await page.locator("#hero-select article.locked").count() == 1
            await page.keyboard.press("1")
            await page.wait_for_selector("#hero-badge")
            assert p.hero_id == "guardian" and p.hp == 1440
            await page.keyboard.press("e")
            await page.wait_for_function("document.querySelector('#skill-meter').textContent.includes('护盾')")
            assert p.shield == 600
            await page.wait_for_selector('#slots:has-text("英雄专属")')
            assert "重击 874" in await page.inner_text("#slots")
            for key in ("1", "2", "q", "r"):
                await page.keyboard.press(key)
            await page.mouse.wheel(0, 120)
            await asyncio.sleep(.5)
            assert await page.inner_text('#w-name') == '曜阳刃'
            assert await page.is_hidden("#weapon-boost") and await page.is_hidden('#boost-value')
            assert p.weapon == "knife" and not p.reload_end
            if '--preview' in sys.argv:
                await page.screenshot(path=str(Path(__file__).parent/'preview'/'guardian-battle.png'))
            await page.mouse.click(600, 360, button="right")
            for _ in range(40):
                if p.pending:
                    break
                await asyncio.sleep(.025)
            assert p.weapon == "knife" and p.pending and p.pending[0] == 'heavy'
            assert p.next_fire > room.now
            assert await page.evaluate("!!document.pointerLockElement")
            print("已验证玩家 ID、H 变身、E 护盾、锁定曜阳刃、禁止换枪和右键重击判定", flush=True)
            room._end_round("human")
            await page.wait_for_selector("#round-receipt")
            assert "第 1 局结算" in await page.inner_text("#round-receipt")
            room._start_prep()
            room._last_mothers = {q.id for q in bots}
            p.zclass = "brute"
            room._start_playing()
            p.ability_ready = 0
            p.me_dirty = True
            await page.wait_for_selector("#hud.zombie")
            assert await page.is_hidden("#streak")
            await page.wait_for_function("document.querySelector('#ability').classList.contains('cooling') === false")
            await page.keyboard.press("e")
            await page.wait_for_selector("#hud.blinded")
            assert p.ability_active(room.now, "brute")
            await page.keyboard.down("Tab")
            await page.wait_for_selector("#scoreboard")
            assert "玩家 ID" in await page.inner_text("#scoreboard")
            await page.keyboard.up("Tab")
            # 普通击杀中止盲怒，复活后可再次发动。刀杀后改为跟随本阵营队友。
            opponent, victim = [q for q in bots if q.team == HUMAN][:2]
            mother_hp = p.max_hp
            room._damage_zombie(p, opponent, p.hp * 3, False, 0, 0, "rifle")
            await page.wait_for_selector("#hud.blinded", state="hidden")
            await page.wait_for_selector("#respawn")
            assert not p.eliminated and not p.alive
            p.respawn_at = room.now
            await page.wait_for_selector("#respawn", state="hidden")
            assert p.alive and not p.ability_active(room.now, "brute")
            assert p.mother and p.max_hp == p.hp == mother_hp
            room.infect(victim, p)
            await page.wait_for_selector('#streak[data-kind="infect"][data-chain="1"]:not(.head)')
            print("已验证个人击杀去重、爆头连杀、阵营切换及感染成功徽章", flush=True)
            p.ability_ready = 0
            p.me_dirty = True
            await page.wait_for_function("document.querySelector('#ability').classList.contains('cooling') === false")
            await page.keyboard.press("e")
            await page.wait_for_selector("#hud.blinded")
            room._damage_zombie(p, opponent, p.hp * 3, False, 0, 0, "knife", heavy=True)
            await page.wait_for_selector("#spectating")
            await page.wait_for_selector("#hud.blinded", state="hidden")
            assert p.eliminated
            await page.wait_for_function("document.querySelector('#spectator-target').textContent.includes('HP')")
            spectating = await page.inner_text("#spectating")
            assert any(q.player_id in spectating for q in bots if q.team == ZOMBIE)
            room._end_round("human")
            await page.wait_for_selector("#spectating", state="hidden")
            await page.wait_for_selector("#round-receipt")
            assert "整场结束" in await page.inner_text("#round-receipt")
            await page.evaluate("document.exitPointerLock()")
            await page.locator("#pause").get_by_text("查看战报与奖励").click()
            await page.wait_for_selector("#match-report[open]")
            assert await page.locator("#match-report .round-history > div").count() == 2
            assert "人类胜利" in await page.inner_text("#match-report")
            assert not errors, errors
            print("已验证盲怒死亡与重生、刀杀淘汰、队友观战、Tab 身份、三局两胜与两局战报", flush=True)
        except Exception:
            if errors:
                print("浏览器错误", errors, file=sys.stderr)
            raise
        finally:
            await browser.close()


async def main():
    if not (DIST / "index.html").exists():
        raise SystemExit("请先打包客户端")
    store = Store(Config(), ":memory:")
    cfg = store.cfg
    cfg.weapons['rifle']['bioBonus']=20
    cfg.weapons['pistol']['bioBonus']=15
    cfg.rules.update(prepTime=120, endTime=30, botFill=6)
    cfg.rules["match"]["default"] = 3
    game = GameServer(cfg)
    runner = web.AppRunner(build_app(game, store), access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        url = f"http://127.0.0.1:{runner.addresses[0][1]}/"
        await asyncio.wait_for(check(game, url), timeout=95)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
