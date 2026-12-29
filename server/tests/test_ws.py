"""端到端测试：真的把服务端跑起来，用 WebSocket 客户端连上去走一遍流程。

test_sim.py 测的是规则本身（直接调用 Room 的方法）；这里测的是"网络这一层"：
消息能不能正确收发、格式不对的消息会不会把连接搞挂、掉线之后别人能不能收到通知。

    python -m unittest discover -s server/tests -v
"""
from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from game.config import Config  # noqa: E402
from game.entity import HUMAN, ZOMBIE  # noqa: E402
from game.server import GameServer  # noqa: E402
from main import build_app  # noqa: E402


class WsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.cfg = Config()
        # 把各阶段改得很短，测试才跑得快；bot_fill=2 表示两个真人就满员，不补机器人
        self.cfg.rules.update(prepTime=1.0, roundTime=30, endTime=0.4)
        self.game = GameServer(self.cfg, bot_fill=2)
        self.server = TestServer(build_app(self.game))
        self.client = TestClient(self.server)
        await self.client.start_server()
        self.sockets = []

    async def asyncTearDown(self) -> None:
        for ws in self.sockets:
            await ws.close()
        await self.client.close()

    async def join(self, name: str, **options):
        ws = await self.client.ws_connect("/ws")
        self.sockets.append(ws)
        await ws.send_json({"t": "hello", "name": name, "map": "warehouse", "zclass": "hunter", **options})
        return ws, await self.recv(ws, "welcome")

    async def recv(self, ws, kind: str, timeout: float = 8.0, where=None) -> dict:
        """一直收，直到收到类型是 kind（并且满足 where）的消息；超时算失败。"""
        async def loop() -> dict:
            while True:
                msg = await ws.receive()
                if msg.type != WSMsgType.TEXT:
                    raise AssertionError(f"连接断了，还没等到 {kind}")
                data = msg.json()
                if data["t"] == kind and (where is None or where(data)):
                    return data
        return await asyncio.wait_for(loop(), timeout)

    async def test_lobby_info(self) -> None:
        res = await self.client.get("/api/info")
        self.assertEqual(res.status, 200)
        info = await res.json()
        self.assertEqual({m["id"] for m in info["maps"]}, set(self.cfg.maps))
        self.assertTrue({"warehouse", "lab", "dock"}.issubset(self.cfg.maps))
        self.assertEqual([len(ids) for ids in self.cfg.slots], [11, 4, 2])
        self.assertEqual(len(info["weapons"]["order"]), 17)
        self.assertEqual(len(info["zombies"]["order"]), 6)

    async def test_join_ping_and_snapshots(self) -> None:
        ws, welcome = await self.join("阿一")
        self.assertEqual(welcome["map"]["id"], "warehouse")
        self.assertIn("rules", welcome)
        self.assertEqual(welcome["spawn"][0], welcome["id"])
        await ws.send_json({"t": "ping", "c": 123.5})
        pong = await self.recv(ws, "pong")
        self.assertEqual(pong["c"], 123.5)
        self.assertGreater(pong["s"], 0)
        snap = await self.recv(ws, "s")          # 一个人也会收到快照（房间里只有自己）
        self.assertIn(welcome["id"], [row[0] for row in snap["p"]])

    async def test_performance_report(self) -> None:
        ws, _ = await self.join("观察员")
        report = await self.recv(ws, "perf")
        self.assertEqual(set(report), {"t", "hz", "workMs", "gapMs"})
        self.assertGreater(report["hz"], 0)
        self.assertGreater(report["gapMs"], 0)
        self.assertGreaterEqual(report["workMs"], 0)

    async def test_move_is_broadcast_to_others(self) -> None:
        a, wa = await self.join("阿一")
        b, _ = await self.join("阿二")
        # 等开打之后再动：准备阶段开始时所有人会被重新摆到出生点，位置序号会变
        await self.recv(a, "round", where=lambda m: m["state"] == "playing")
        me = self.game.rooms["warehouse"].players[wa["id"]]
        x, y, z = me.x, me.y, me.z
        await a.send_json({"t": "m", "q": me.spawn_seq, "p": [x + 0.3, y, z], "r": [1.0, 0.2], "f": 1})
        snap = await self.recv(b, "s", where=lambda m: any(
            r[0] == wa["id"] and abs(r[1] - (x + 0.3)) < 0.02 and abs(r[4] - 1.0) < 0.01 for r in m["p"]))
        self.assertTrue(snap)
        # 带着过期序号的移动消息会被丢掉
        await a.send_json({"t": "m", "q": me.spawn_seq - 1, "p": [x + 0.6, y, z], "r": [0, 0], "f": 1})
        await a.send_json({"t": "ping", "c": 7})
        await self.recv(a, "pong")
        self.assertAlmostEqual(me.x, x + 0.3, places=2)

    async def test_bad_messages_keep_connection_alive(self) -> None:
        ws, _ = await self.join("阿一")
        await ws.send_str("这不是 JSON")
        await ws.send_str("[1, 2, 3]")
        await ws.send_json({"t": "fire", "o": "x", "d": None})
        await ws.send_json({"t": "m", "p": [1e999, 0, 0], "r": [0, 0], "q": 0})
        await ws.send_json({"no_type": True})
        await ws.send_json({"t": "ping", "c": 1})
        self.assertEqual((await self.recv(ws, "pong"))["c"], 1)

    async def test_unknown_map_is_rejected(self) -> None:
        ws = await self.client.ws_connect("/ws")
        self.sockets.append(ws)
        await ws.send_json({"t": "hello", "name": "x", "map": "nowhere"})
        self.assertIn("地图", (await self.recv(ws, "err"))["text"])

    async def test_public_gunfight(self) -> None:
        self.cfg.rules["tdm"].update(prepTime=0.1, respawn=0.3)
        self.game.fill_override = 0
        a, wa = await self.join("蓝", mode="tdm")
        self.assertEqual(wa["round"]["state"], "waiting")
        self.assertEqual(wa["room"]["fill"], 0)
        self.assertEqual(wa["room"]["mode"], "tdm")
        self.assertEqual(len(wa["players"]), 1)
        b, wb = await self.join("红", mode="tdm")
        self.assertEqual([p["side"] for p in wb["players"]], ["blue", "red"])
        await self.recv(a, "round", where=lambda m: m["state"] == "playing")
        room = self.game.rooms["tdm-warehouse"]
        self.assertFalse(self.game.rooms["warehouse"].players)
        blue, red = room.players.values()
        self.assertEqual((blue.team, red.team, room.hero_limit), (HUMAN, HUMAN, 0))
        blue.teleport(0, 0, 12, 0, room.now)
        red.teleport(0, 0, 7, 3.14, room.now)
        self.assertGreater(red.shield_until,room.now)
        await asyncio.sleep(room.limits["spawnShield"]+.1)
        red.hp = 1
        await a.send_json({"t": "fire", "o": list(blue.eye()), "d": [[0, -0.1, -1]]})
        self.assertTrue((await self.recv(a, "hit"))["kill"])
        self.assertEqual((await self.recv(b, "kill"))["victim"], red.id)
        self.assertEqual((await self.recv(b, "round"))["scores"], {"blue": 1, "red": 0})
        self.assertEqual((blue.bonus, blue.kills, red.deaths), (0, 1, 1))
        await self.recv(b, "spawn", where=lambda m: len(m["list"]) == 1)
        self.assertTrue(red.alive and red.hp == red.max_hp and red.shield_until > room.now)
        await b.close()
        await self.recv(a, "round", where=lambda m: m["state"] == "waiting")
        self.assertEqual(room.scores["blue"], 0)

    async def test_private_gunfight(self) -> None:
        self.cfg.rules["tdm"].update(prepTime=0.1)
        host, first = await self.join("房主", action="create", mode="tdm", fill=0, capacity=16)
        code = first["room"]["code"]
        room = self.game.rooms[code]
        await host.send_json({"t": "start"})
        guest, _ = await self.join("访客", action="join", code=code)
        await guest.send_json({"t": "start"})
        await guest.send_json({"t": "ping", "ts": 0})
        await self.recv(guest, "pong")
        self.assertEqual(room.state, "waiting")
        await host.send_json({"t": "start"})
        await self.recv(guest, "round", where=lambda m: m["state"] == "playing")
        _, late = await self.join("中途", action="join", code=code)
        self.assertEqual(late["players"][-1]["side"], "blue")
        self.assertEqual(len(room.players), 3)
        self.assertFalse(any(p.is_bot for p in room.players.values()))

    async def test_preparation_changes_and_opening_roster(self) -> None:
        host, first = await self.join("房主", action="create", fill=8)
        code = first["room"]["code"]
        room = self.game.rooms[code]
        self.assertEqual(first["room"]["sizes"], [6, 8, 12, 16])
        self.assertEqual(first["room"]["openingZombies"], 3)
        guest, joined = await self.join("访客", action="join", code=code, previewActive=True)
        self.assertEqual(joined["round"]["state"], "waiting")
        await self.recv(host, "room")
        await guest.send_json({"t": "roomSettings", "fill": 0})
        self.assertIn("房主", (await self.recv(guest, "notice"))["text"])
        await host.send_json({"t": "switchTeam", "side": "red"})
        await self.recv(host, "notice")
        for bad in ({"capacity": 5}, {"fill": True}, {"fill": 9}, {"initialZombies": -1},
                    {"initialZombies": 1.5}, {"capacity": 6, "fill": 4, "initialZombies": 6}):
            await host.send_json({"t": "roomSettings", **bad})
            await self.recv(host, "notice")
            self.assertEqual((room.capacity, room.bot_fill, room.initial_zombies), (8, 8, 0))
        await host.send_json({"t": "roomSettings", "capacity": 12, "initialZombies": 9})
        self.assertEqual((await self.recv(guest, "room"))["fill"], 12)
        await host.send_json({"t": "roomSettings", "capacity": 6, "fill": 4})
        changed = await self.recv(guest, "room")
        self.assertEqual((changed["fill"], changed["initialZombies"], changed["openingZombies"]), (4, 5, 3))
        self.assertEqual(len(room.players), 2)  # 补位在开局时才生成
        await host.send_json({"t": "start"})
        await self.recv(guest, "round", where=lambda m: m["state"] == "prep")
        await host.send_json({"t": "roomSettings", "initialZombies": 1})
        await self.recv(host, "notice")
        await self.recv(guest, "round", where=lambda m: m["state"] == "playing")
        self.assertEqual(len(room.players), 4)
        self.assertEqual(sum(p.team == ZOMBIE for p in room.players.values()), 3)
        self.assertEqual(sum(p.mother for p in room.players.values()), 1)
        self.assertEqual(room._mother_hp_count, 1)

    async def test_preview_does_not_join_and_confirm_rechecks_room(self) -> None:
        host, first = await self.join("房主", action="create", fill=6)
        code = first["room"]["code"]
        room = self.game.rooms[code]
        await host.send_json({"t": "start"})
        await self.recv(host, "round", where=lambda m: m["state"] == "prep")
        ws = await self.client.ws_connect("/ws")
        self.sockets.append(ws)
        hello = {"t": "hello", "action": "join", "code": code}
        await ws.send_json({**hello, "previewActive": True})
        preview = await self.recv(ws, "roomPreview")
        self.assertEqual(preview["room"], room.room_info())
        self.assertEqual((preview["real"], preview["total"], preview["map"]), (1, 6, room.map.name))
        self.assertEqual(room.real_count(), 1)
        await ws.send_json({"t": "ping", "c": 12})
        self.assertEqual((await self.recv(ws, "pong"))["c"], 12)
        await ws.send_json(hello)
        welcome = await self.recv(ws, "welcome")
        self.assertEqual(welcome["room"]["code"], code)
        self.assertEqual((len(room.players), room.real_count()), (6, 2))

    async def test_private_team_selection_and_bot_opponent(self) -> None:
        for mode in ("tdm", "defuse"):
            host, first = await self.join("房主", action="create", mode=mode, capacity=5, fill=0)
            code = first["room"]["code"]
            room = self.game.rooms[code]
            side = first["players"][0]["side"]
            guest, second = await self.join("访客", action="join", code=code)
            await guest.send_json({"t": "switchTeam", "side": side})
            await self.recv(host, "pi", where=lambda m: any(
                p["id"] == second["id"] and p["side"] == side for p in m["players"]))
            await host.send_json({"t": "start"})
            self.assertTrue((await self.recv(host, "notice"))["startRejected"])
            self.assertEqual(room.state, "waiting")
            await host.send_json({"t": "roomSettings", "fill": 3})
            await self.recv(guest, "room")
            await host.send_json({"t": "start"})
            await self.recv(guest, "round", where=lambda m: m["state"] == "prep")
            self.assertEqual(len(room.players), 3)
            self.assertTrue(all((p.side == side) != p.is_bot for p in room.players.values()))
            other = "red" if side == "blue" else "blue"
            await guest.send_json({"t": "switchTeam", "side": other})
            await self.recv(guest, "notice")
            self.assertEqual(room.players[second["id"]].side, side)
            room._start_playing()
            room._end_round(side)
            room.state_ends = 0
            await self.recv(guest, "round", where=lambda m: m["state"] == "waiting")
            self.assertEqual(len(room.players), 2)
            self.assertEqual(room.players[first["id"]].side, other if mode == "defuse" else side)
            await host.send_json({"t": "roomSettings", "fill": 0})
            await self.recv(guest, "room")
            await guest.send_json({"t": "switchTeam", "side": side if mode == "defuse" else other})
            await self.recv(guest, "pi")
            await host.send_json({"t": "start"})
            await self.recv(guest, "round", where=lambda m: m["state"] == "prep")
            self.assertEqual(len(room.players), 2)
            self.assertEqual(room.players[first["id"]].side, other if mode == "defuse" else side)
            await guest.close()
            await self.recv(host, "round", where=lambda m: m["state"] == "waiting" and
                            room.state == "waiting")
            await host.close()

    async def test_coop_and_public_settings_boundaries(self) -> None:
        public, _ = await self.join("路人", mode="infection")
        await public.send_json({"t": "roomSettings", "fill": 12})
        await self.recv(public, "notice")
        self.assertEqual(self.game.rooms["warehouse"].bot_fill, 2)
        host, first = await self.join("房主", action="create", mode="coop")
        room = self.game.rooms[first["room"]["code"]]
        self.assertEqual(first["room"]["sizes"], [self.cfg.rules["coop"]["maxHumans"]])
        for bad in ({"capacity": 8}, {"fill": 7}, {"initialZombies": 1}):
            await host.send_json({"t": "roomSettings", **bad})
            await self.recv(host, "notice")
        await host.send_json({"t": "roomSettings", "fill": 0})
        self.assertEqual((await self.recv(host, "room"))["fill"], 0)
        await host.send_json({"t": "start"})
        await self.recv(host, "round", where=lambda m: m["state"] == "playing")
        self.assertEqual(len(room.players), 2)
        self.assertEqual(sum(q.team == HUMAN for q in room.players.values()), 1)

    async def test_full_round_over_the_wire(self) -> None:
        """两个真人：等母体出现 → 人类开枪打中丧尸 → 丧尸抓到人类 → 丧尸获胜。"""
        a, wa = await self.join("阿一")
        b, wb = await self.join("阿二")
        sockets = {wa["id"]: a, wb["id"]: b}
        room = self.game.rooms["warehouse"]
        mother = (await self.recv(a, "infect"))["victim"]
        await self.recv(a, "round", where=lambda m: m["state"] == "playing")
        zombie = room.players[mother]
        human = next(p for p in room.players.values() if p.id != mother)
        self.assertEqual((zombie.team, human.team), (ZOMBIE, HUMAN))
        self.assertTrue(zombie.mother)
        zws, hws = sockets[zombie.id], sockets[human.id]

        # 把两个人摆到空地上面对面站好（直接改服务端的数据，省得模拟走路）
        now = self.game.now()
        human.teleport(0.0, 0.0, 12.0, 0.0, now)
        zombie.teleport(0.0, 0.0, 7.0, 3.14, now)

        # 人类开一枪，瞄丧尸的胸口
        eye = human.eye()
        await hws.send_json({"t": "fire", "w": "rifle", "o": list(eye), "d": [[0.0, -0.1, -1.0]], "rt": now})
        hit = await self.recv(hws, "hit")
        self.assertEqual(hit["target"], zombie.id)
        self.assertGreater(hit["dmg"], 0)
        # 丧尸那边：先收到"有人开枪了"（画弹道用），再收到"你挨打了"
        await self.recv(zws, "shot", where=lambda m: m["id"] == human.id)
        hurt = await self.recv(zws, "hurt")
        self.assertLess(hurt["kb"][1], 0)                     # 被往 -z 方向（远离开枪的人）推
        me = await self.recv(hws, "me", where=lambda m: m["mag"] == 29)
        self.assertEqual(me["w"], "rifle")

        # 第一爪打破防化服，双方都能看见反馈，第二爪才感染。
        zombie.teleport(0.0, 0.0, 10.5, 3.14, self.game.now())
        await asyncio.sleep(1.0)                              # 等刚变身的那段"不能抓人"的时间过去
        await zws.send_json({"t": "atk", "d": [0.0, 0.0, 1.0]})
        block = await self.recv(hws, "bioBlock")
        self.assertEqual(block, await self.recv(zws, "bioBlock"))
        self.assertEqual((block["victim"], block["by"]), (human.id, zombie.id))
        self.assertFalse((await self.recv(hws, "me"))["bioReady"])
        self.assertEqual((human.team, human.hp, zombie.infects), (HUMAN, human.max_hp, 0))
        await asyncio.sleep(max(0, zombie.attack_ready - self.game.now()) + .1)
        await zws.send_json({"t": "atk", "d": [0.0, 0.0, 1.0]})
        infect = await self.recv(hws, "infect", where=lambda m: m["by"] == zombie.id)
        self.assertEqual(infect["victim"], human.id)
        ended = await self.recv(hws, "round", where=lambda m: m["state"] == "ended")
        self.assertEqual(ended["winner"], "zombie")
        # 下一局自动开始，所有人变回人类
        await self.recv(hws, "round", where=lambda m: m["state"] == "prep")
        self.assertTrue(all(p.team == HUMAN for p in room.players.values()))

    async def test_disconnect_notifies_others(self) -> None:
        a, _ = await self.join("阿一")
        b, wb = await self.join("阿二")
        await b.close()
        left = await self.recv(a, "left", where=lambda m: m["id"] == wb["id"])
        self.assertEqual(left["id"], wb["id"])
        self.assertEqual(self.game.rooms["warehouse"].real_count(), 1)

    async def test_private_room_transfer_and_cleanup(self) -> None:
        a, wa = await self.join("房主", action="create", mode="coop", difficulty="hard",
                                loadout=["dmr", "auto", "knife"])
        room = wa["room"]
        self.assertEqual(wa["round"]["state"], "waiting")
        self.assertEqual(wa["loadout"], ["dmr", "auto", "knife"])
        self.assertEqual(room["host"], wa["id"])
        self.assertRegex(room["code"], "^[A-Z0-9]{6}$")
        b, wb = await self.join("队员", action="join", map="dock", code=room["code"].lower(),
                                difficulty="easy", loadout=["knife", "smg", "knife"])
        self.assertEqual(wb["map"]["id"], "warehouse")
        self.assertEqual(room["seats"][:3], [wa["id"], "hard", "hard"])
        self.assertEqual(wb["room"], {**room, "seats": [wa["id"], wb["id"], *room["seats"][2:]]})
        self.assertEqual(wb["loadout"], ["rifle", "pistol", "knife"])
        self.assertEqual(self.game.rooms["warehouse"].real_count(), 0)
        await b.send_json({"t": "start"})
        await b.send_json({"t": "ping", "c": 1})
        await self.recv(b, "pong")
        self.assertEqual(self.game.rooms[room["code"]].state, "waiting")
        await a.close()
        self.assertEqual((await self.recv(b, "room"))["host"], wb["id"])
        await b.send_json({"t": "start"})
        self.assertEqual((await self.recv(b, "round"))["state"], "prep")
        started = await self.recv(b, "round", where=lambda m: m["state"] == "playing")
        self.assertEqual((started["wave"], started["waves"]), (1, 3))
        await b.close()
        ws = await self.client.ws_connect("/ws")
        self.sockets.append(ws)
        await ws.send_json({"t": "hello", "action": "join", "code": room["code"]})
        self.assertIn("房间", (await self.recv(ws, "err"))["text"])
        self.assertNotIn(room["code"], self.game.rooms)

    async def test_solo_room_auto_starts_and_stays_private(self) -> None:
        a, wa = await self.join("甲", action="solo", fill=6)
        b, wb = await self.join("乙", action="solo", fill=12)
        self.assertEqual(wa["room"]["code"], "")
        self.assertEqual(wb["room"]["host"], 0)
        self.assertEqual(len(wa["players"]), 6)
        self.assertEqual(len(wb["players"]), 12)
        self.assertFalse({p["id"] for p in wa["players"]} & {p["id"] for p in wb["players"]})
        self.assertEqual((await self.recv(a, "round"))["state"], "prep")
        self.assertEqual((await self.recv(b, "round"))["state"], "prep")
        await a.close()
        await b.close()
        await self.client.get("/api/info")
        self.assertEqual(set(self.game.rooms), set(self.cfg.maps))

    async def test_five_players_still_available_in_team_modes(self) -> None:
        for mode in ("tdm", "defuse"):
            with self.subTest(mode=mode):
                ws, welcome = await self.join("房主", action="create", mode=mode, fill=5)
                self.assertEqual(welcome["room"]["mode"], mode)
                self.assertEqual(welcome["room"]["capacity"], 5)
                await ws.close()

    async def test_invalid_room_options_are_rejected_without_creating_rooms(self) -> None:
        ws = await self.client.ws_connect("/ws")
        self.sockets.append(ws)
        for options in ({"fill": 5}, {"fill": 0, "capacity": 5}, {"mode": "tdm", "fill": 6},
                        {"mode": "defuse", "fill": 6}, {"mode": []}, {"difficulty": "unknown"},
                        {"action": "join", "code": ""}):
            await ws.send_json({"t": "hello", "map": "warehouse", "action": "create", **options})
            self.assertTrue((await self.recv(ws, "err"))["text"])
        self.assertEqual(set(self.game.rooms), set(self.cfg.maps))


if __name__ == "__main__":
    unittest.main()
