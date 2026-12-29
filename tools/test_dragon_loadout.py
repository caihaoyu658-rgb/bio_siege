"""龙裔武器、旧配置、抽奖与实战回归。只使用内存存档。"""
import asyncio
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))

from game.config import Config
from game.entity import Player
from game.gunfight import GunfightRoom
from game.room import PLAYING, Room
from game.store import Problem, Store
from game.validation import validate

GEAR = ["leilong", "chilong", "longya"]
PRIZES = {wid + suffix for wid in GEAR for suffix in ("", "_1", "_2")}


class DragonLoadout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Config()

    def test_legacy_publish_and_revalidate(self):
        defaults = self.cfg.snapshot()
        old = deepcopy(defaults)
        w, eco = old["weapons"], old["economy"]
        for wid in GEAR:
            w["order"].remove(wid)
            del w["weapons"][wid]
        for key in PRIZES:
            del eco["items"][key]
        del eco["pools"]["dragonkin"]
        w["weapons"]["rifle"]["damage"] = 48
        eco["pools"]["dragon"]["price"] = 40
        validate(old, defaults)
        self.assertEqual(w["order"], self.cfg.weapon_order)
        self.assertEqual(w["weapons"]["rifle"]["damage"], 48)
        self.assertEqual(eco["pools"]["dragon"]["price"], 40)
        self.assertEqual(set(eco["pools"]["dragonkin"]["weights"]), PRIZES)
        w["weapons"]["longya"]["heavyDamage"] = 815
        eco["items"]["chilong_1"]["price"] = 1200
        validate(old, defaults)
        self.assertEqual(w["weapons"]["longya"]["heavyDamage"], 815)
        self.assertEqual(eco["items"]["chilong_1"]["price"], 1200)

    def test_invalid_melee_override_and_limited_access(self):
        defaults = self.cfg.snapshot()
        for edit in (lambda d: d["rules"]["tdm"]["damage"].update(longya=500),
                     lambda d: d["economy"]["items"]["leilong"].update(shop=True),
                     lambda d: d["economy"]["starter"].append("chilong")):
            data = deepcopy(defaults)
            edit(data)
            with self.assertRaises(Problem):
                validate(data, defaults)

    def test_draw_and_equip(self):
        store = Store(Config())
        self.addCleanup(store.close)
        _, player = asyncio.run(store.authenticate(dict(username="dragon", password="test123"), register=True))
        pid = player["playerId"]
        before = store.reward(pid, "trial", 10000, 1000, {})
        with self.assertRaises(Problem):
            store.transact(pid, "buy", dict(requestId="limited", version=1, item="longya"))
        request = dict(requestId="bundle", version=1, pool="dragonkin", count=9)
        after, prizes = store.transact(pid, "draw", request)
        self.assertEqual(set(prizes), PRIZES)
        self.assertEqual(before["points"] - after["points"], 540)
        self.assertEqual(store.transact(pid, "draw", request), (after, prizes))
        with self.assertRaises(Problem):
            store.transact(pid, "draw", dict(request, count=1, requestId="extra"))
        skins = {wid: wid + "_2" for wid in GEAR}
        equipped = store.equip(pid, dict(loadout=GEAR, skins=skins))
        self.assertEqual((equipped["loadout"], equipped["skins"]), (GEAR, skins))
        with self.assertRaises(Problem):
            store.equip(pid, dict(skins={"chilong": "longya_1"}))

    def arena(self, mode="infection"):
        args = (self.cfg.maps["warehouse"], self.cfg, iter(range(3, 100)).__next__)
        room = GunfightRoom(*args) if mode == "tdm" else Room(*args, mode=mode, bot_fill=0)
        room.state, room.now = PLAYING, 5
        p = Player(1, "A", None, self.cfg)
        z = Player(2, "B", None, self.cfg)
        room.players = {1: p, 2: z}
        p.loadout = GEAR.copy()
        p.become_human()
        if mode == "tdm":
            z.become_human()
            p.side, z.side = "red", "blue"
        else:
            z.become_zombie(room.now, False)
        p.teleport(0, 0, 12, 0, room.now)
        z.teleport(0, 0, 10.5, 0, room.now)
        z.hp = z.max_hp = 10000
        return room, p, z

    def test_rifle_and_pistol(self):
        room, p, z = self.arena()
        for wid, dmg, mag, reserve in (("leilong", 39, 42, 252), ("chilong", 118, 9, 54)):
            p.weapon = wid
            hp = z.hp
            self.assertTrue(room.shoot(p, p.eye(), [(0, -.45, -1)], room.now))
            self.assertEqual(hp - z.hp, dmg)
            self.assertEqual(p.ammo[p.weapon], [mag-1, reserve])
            room.now += 1

    def swing(self, room, p, kind):
        room.now = max(room.now, p.next_fire)
        room.on_fire(p, {"w": p.weapon, "o": list(p.eye()), "d": [[0, 0, -1]], "heavy": kind == "heavy"})
        self.assertEqual(p.pending[0], kind)
        room.now = p.pending[1]
        room.advance_action(p, room.now, 1/30)
        self.assertIsNone(p.pending)

    def test_knife_damage_and_elimination(self):
        room, p, z = self.arena()
        p.weapon, p.bonus = "longya", 200
        for hero, light, heavy in (("", 330, 900), ("guardian", 275*1.12, 780*1.12)):
            p.hero, p.hero_id = bool(hero), hero
            for kind, damage in (("light", light), ("heavy", heavy)):
                hp = z.hp
                self.swing(room, p, kind)
                self.assertAlmostEqual(hp - z.hp, damage)
        p.hero, p.hero_id = False, ""
        z.hp = 500
        self.swing(room, p, "heavy")
        self.assertTrue(z.eliminated)
        self.assertEqual(z.respawn_at, 0)

    def test_coop_blade_damage(self):
        room, p, z = self.arena("coop")
        for blade, light, heavy in (("knife", 275, 780), ("longya", 330, 900)):
            p.weapon = p.loadout[2] = blade
            hp = z.hp
            self.swing(room, p, "light")
            self.assertEqual(hp - z.hp, light)
            self.swing(room, p, "heavy")
            self.assertEqual(hp - z.hp, light+heavy)

    def test_pvp_knife_damage(self):
        room, p, victim = self.arena("tdm")
        p.weapon = "longya"
        for kind, damage in (("light", 85), ("heavy", 165)):
            hp = victim.hp
            self.swing(room, p, kind)
            self.assertEqual(hp - victim.hp, damage)


if __name__ == "__main__":
    unittest.main()
