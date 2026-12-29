"""Exercise the packaged game on loopback, using a disposable SQLite backup."""
import asyncio
from contextlib import closing
import logging
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile

sys.dont_write_bytecode = True
from aiohttp.test_utils import TestClient, TestServer


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


async def post(client, action, data, token=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    async with client.post("/api/" + action, json=data, headers=headers) as response:
        require(response.status == 200, f"{action}: HTTP {response.status}")
        return await response.json()


async def account(client):
    credentials = {"username": "check_" + secrets.token_hex(8), "password": secrets.token_hex(16)}
    created = await post(client, "register", credentials)
    await post(client, "logout", {}, created["token"])
    logged_in = await post(client, "login", credentials)
    require(created["profile"]["playerId"] == logged_in["profile"]["playerId"], "account mismatch")
    return logged_in["token"]


async def receive(ws, kind, match=lambda msg: True):
    while True:
        msg = await ws.receive_json(timeout=12)
        require(msg["t"] != "err", f"server rejected request while waiting for {kind}")
        if msg["t"] == kind and match(msg):
            return msg


async def verify(package, copy):
    sys.path.insert(0, str(package / "server"))
    from main import Config, GameServer, Store, build_app

    with closing(Store(Config(), copy)) as store:
        require(store.db.execute("PRAGMA quick_check").fetchone()[0] == "ok", "backup check failed")
        game = GameServer(store.cfg)
        server = TestServer(build_app(game, store), host="127.0.0.1", port=0)
        async with TestClient(server) as client:
            async with client.get("/api/info") as response:
                info = await response.json()
                require(info["accountRequired"] and info["maps"], "production mode required")
            first, second = await account(client), await account(client)
            saved = (await post(client, "equip", {"armor": "heavy", "bioSuit": True}, first))["profile"]
            require(saved["armor"] == "heavy" and saved["bioSuit"], "save protection")
            host = await client.ws_connect("/ws")
            guest = await client.ws_connect("/ws")
            await host.send_json({"t": "hello", "action": "create", "token": first,
                                  "map": "warehouse", "mode": "tdm", "capacity": 5, "fill": 0})
            a = await receive(host, "welcome")
            require(a["armor"] == "heavy" and a["bioSuit"], "account protection")
            require((await receive(host, "me"))["armorPoints"] == 80, "heavy armor")
            code = a["room"]["code"]
            require(len(code) == 6 and a["room"]["host"] == a["id"], "private room creation")
            await guest.send_json({"t": "hello", "action": "join", "token": second, "code": code})
            b = await receive(guest, "welcome")
            await guest.send_json({"t": "kit", "loadout": b["loadout"], "armor": "light"})
            require((await receive(guest, "kit"))["armor"] == "light", "room armor choice")
            await receive(guest, "me", lambda m: m["armorPoints"] == 40)
            ids = {a["id"], b["id"]}
            require(b["room"]["code"] == code and len(ids) == 2, "private room join")
            require(b["round"]["state"] == "waiting", "preparation room")
            await guest.send_json({"t": "switchTeam", "side": "blue"})
            await receive(host, "pi", lambda m: any(
                p["id"] == b["id"] and p["side"] == "blue" for p in m["players"]))
            await host.send_json({"t": "botSeat", "seat": 5, "difficulty": "easy", "previous": None})
            changed = await receive(guest, "room", lambda m: m["fill"] == 3)
            require(changed["seats"] == [a["id"], b["id"], None, None, "easy"], "targeted bot seat")
            await host.send_json({"t": "botSeat", "seat": 5, "difficulty": "hard", "previous": "easy"})
            require((await receive(guest, "room"))["seats"][4] == "hard", "per-bot difficulty sync")
            await host.send_json({"t": "start"})
            for ws in (host, guest):
                await receive(ws, "round", lambda msg: msg["state"] == "playing")
                await receive(ws, "s", lambda msg: len(msg["p"]) == 3 and ids <= {row[0] for row in msg["p"]})
            require(all((p.side == "red") == p.is_bot for p in game.rooms[code].players.values()),
                    "play on the same team against a bot")
            bot = next(p for p in game.rooms[code].players.values() if p.is_bot)
            require(bot.seat == 5 and bot.bot_difficulty == "hard" and
                    bot.brain.tuning == game.rooms[code].rules["bots"]["hard"], "fifth seat uses hard AI")
            duel = game.rooms[code]
            for ws, pid, absorbed, remaining in ((host, a["id"], 7, 73), (guest, b["id"], 4, 36)):
                target = duel.players[pid]
                before = target.hp
                duel._apply_hit(target, bot, 20, False, 0, 0, bot.weapon)
                hurt = await receive(ws, "hurt")
                require(hurt["absorbed"] == absorbed and target.hp == before - 20 + absorbed and
                        target.armor_points == remaining, "armor damage and durability")
            await guest.send_json({"t": "leave"})
            await receive(host, "left", lambda msg: msg["id"] == b["id"])
            await host.send_json({"t": "leave"})
            await host.send_json({"t": "ping", "c": 1})
            await receive(host, "pong")
            require(code not in game.rooms and not game.reserved, "room cleanup")
            await guest.close()
            await host.close()
            async with client.ws_connect("/ws") as infection:
                await infection.send_json({"t": "hello", "action": "create", "token": first,
                                           "map": "warehouse", "mode": "infection", "capacity": 6, "fill": 6})
                room = (await receive(infection, "welcome"))["room"]
                bio = await receive(infection, "me")
                require(bio["bioReady"] and bio["armorPoints"] == 0, "mode-specific protection")
                await infection.send_json({"t": "roomSettings", "initialZombies": 1})
                updated = await receive(infection, "room")
                require(updated["openingZombies"] == 1, "opening preview")
                await infection.send_json({"t": "start"})
                await receive(infection, "round", lambda msg: msg["state"] == "playing")
                from game.entity import ZOMBIE
                roster = game.rooms[room["code"]].players.values()
                require(len(roster) == 6 and sum(p.team == ZOMBIE for p in roster) == 1,
                        "custom infection lineup")
                arena = game.rooms[room["code"]]
                zombie = next(q for q in roster if q.team == ZOMBIE)
                human = next(q for q in roster if q.team != ZOMBIE)
                for i, q in enumerate(roster):
                    q.teleport(10, 0, i + 5, 0, arena.now)
                zombie.teleport(0, 0, 12, 0, arena.now)
                human.teleport(0, 0, 10.5, 0, arena.now)
                zombie.attack_ready = 0
                require(arena.zombie_attack(zombie, (0, 0, -1)) and human.alive and
                        human.team != ZOMBIE and not human.bio_ready and zombie.infects == 0, "first claw blocked")
                zombie.attack_ready = 0
                require(arena.zombie_attack(zombie, (0, 0, -1)) and human.team == ZOMBIE and
                        zombie.infects == 1, "second claw infects")
                await infection.send_json({"t": "leave"})
            for token in (first, second):
                await post(client, "logout", {}, token)


def run(package, source):
    logging.disable(logging.CRITICAL)
    with tempfile.TemporaryDirectory(prefix="bio-siege-verify-") as tmp:
        copy = Path(tmp) / "test.sqlite3"
        with closing(sqlite3.connect(source.resolve(strict=True).as_uri() + "?mode=ro", uri=True)) as src:
            src.execute("PRAGMA query_only=ON")
            with closing(sqlite3.connect(copy)) as dst:
                src.backup(dst)
        asyncio.run(asyncio.wait_for(verify(package.resolve(strict=True), copy), timeout=40))
    print("PASS isolated backup, two accounts, teams, seat 5 easy to hard, both armors, first claw block, infection")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python verify_isolated.py PACKAGE SOURCE_DB")
    run(Path(sys.argv[1]), Path(sys.argv[2]))
