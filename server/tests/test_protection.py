"""用真实房间、进程内连接和内存存档验证防具，避免影响正式账号。"""
import asyncio
import json
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from game.config import Config
from game.entity import HUMAN, ZOMBIE
from game.server import GameServer
from game.store import Problem, Store


class Client:
    player = room = None
    dead = False

    def __init__(self):
        self.messages = []

    def send(self, text):
        self.messages.append(json.loads(text))

    def latest(self, kind):
        return next(m for m in reversed(self.messages) if m["t"] == kind)


class ProtectionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Config()

    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        random.seed(52)
        self.game = GameServer(self.cfg)

    def connect(self, **data):
        conn = Client()
        self.game.on_hello(conn, data)
        self.assertEqual(conn.messages[0]["t"], "welcome", conn.messages[0].get("text"))
        return conn.player

    def create(self, mode, **options):
        host = self.connect(action="create", mode=mode, map="warehouse", fill=0, **options)
        self.room = host.conn.room
        return host

    def play(self, host):
        r = self.room
        r.handle(host, "start", {})
        self.assertEqual(r.state, "prep")
        r.now = r.state_ends
        r._start_playing()
        r.now += 5
        return r

    def claws(self, mode="infection", enabled=True):
        host = self.create(mode, bioSuit=enabled)
        for _ in range(3):
            self.connect(action="join", code=self.room.code, bioSuit=enabled)
        r = self.play(host)
        zombie = next(p for p in r.players.values() if p.team == ZOMBIE)
        humans = [p for p in r.players.values() if p.team == HUMAN]
        for i, p in enumerate(humans):
            p.teleport(10, 0, 5 + i, 0, r.now)
        target = humans[0]
        zombie.teleport(0, 0, 12, 0, r.now)
        target.teleport(0, 0, 10.5, 0, r.now)
        return r, target, zombie

    def test_claw_block_consumes_one_swing_and_does_not_award_infection(self):
        r, p, z = self.claws()
        self.assertFalse(z.me(r.now)["bioReady"])
        self.assertTrue(p.me(r.now)["bioSuit"])
        self.assertTrue(p.me(r.now)["bioReady"])
        r.on_attack(z, {"d": [0, 0, -1]})
        r.now = z.pending[1]
        r.advance_action(z, r.now, 1/30)
        self.assertIsNone(z.pending)
        self.assertTrue(z.conn.latest("swingResult")["hit"])
        for player in (p, z):
            event = player.conn.latest("bioBlock")
            self.assertEqual((event["victim"], event["by"]), (p.id, z.id))
        self.assertFalse(p.me(r.now)["bioReady"])
        self.assertEqual((p.team, p.hp, z.infects, z.score), (HUMAN, p.max_hp, 0, 0))
        self.assertFalse(any(q.bonus for q in r.players.values()))
        r.handle(p, "kit", dict(loadout=p.loadout, bioSuit=True))
        r.reconnect(p)
        self.assertFalse(p.conn.latest("me")["bioReady"])
        r.now += 2
        self.assertTrue(r.zombie_attack(z, (0, 0, -1)))
        self.assertEqual((p.team, z.infects), (ZOMBIE, 1))
        r._start_prep()
        self.assertTrue(p.me(r.now)["bioReady"])

    def test_unequipped_and_hero(self):
        r, p, z = self.claws(enabled=False)
        self.assertTrue(r.zombie_attack(z, (0, 0, -1)))
        self.assertEqual(p.team, ZOMBIE)
        r, p, z = self.claws()
        for q in list(r.players.values()):
            if q.team == HUMAN and q != p:
                r.infect(q, z)
        self.assertTrue(r.transform(p, "guardian"))
        self.assertTrue(r.use_ability(p))
        before = p.shield
        self.assertTrue(r.zombie_attack(z, (0, 0, -1)))
        self.assertLess(p.shield, before)
        self.assertEqual(p.hp, p.max_hp)

    def test_coop_invulnerability_does_not_spend_suit_and_new_wave_refills(self):
        r, p, z = self.claws("coop")
        p.hp = 1
        p.shield_until = r.now + 1
        self.assertFalse(r.zombie_attack(z, (0, 0, -1)))
        self.assertTrue(p.me(r.now)["bioReady"])
        r.now += 2
        self.assertTrue(r.zombie_attack(z, (0, 0, -1)))
        self.assertTrue(p.alive)
        self.assertEqual(p.hp, 1)
        self.assertFalse(p.me(r.now)["bioReady"])
        r.now += 2
        self.assertTrue(r.zombie_attack(z, (0, 0, -1)))
        self.assertFalse(p.alive)
        r.now = p.respawn_at
        r._update_player(p, r.now, 1/30)
        self.assertTrue(p.alive)
        self.assertFalse(p.me(r.now)["bioReady"])
        r._start_wave()
        self.assertTrue(p.me(r.now)["bioReady"])

    def test_armor_absorption_durability_and_speed(self):
        for mode in ("tdm", "defuse"):
            for armor, points, blocked, speed in (("none", 0, 0, 1), ("light", 40, 20, 1), ("heavy", 80, 35, .95)):
                with self.subTest(mode=mode, armor=armor):
                    shooter = self.create(mode)
                    p = self.connect(action="join", code=self.room.code, armor=armor)
                    r = self.play(shooter)
                    self.assertFalse(p.me(r.now)["bioReady"])
                    self.assertEqual(p.me(r.now)["armorPoints"], points)
                    self.assertAlmostEqual(p.speed(r.now), shooter.speed(r.now) * speed)
                    # 提高测试靶的生命值，观察最后一点耐久耗尽和溢出伤害。
                    p.hp = p.max_hp = 500
                    for _ in range(4):
                        before = p.hp
                        absorbed = min(points, blocked)
                        points -= absorbed
                        r._apply_hit(p, shooter, 100, False, 0, 0, shooter.weapon)
                        self.assertEqual(p.hp, before - 100 + absorbed)
                        self.assertEqual(p.me(r.now)["armorPoints"], points)
                        for event in (shooter.conn.latest("hit"), p.conn.latest("hurt")):
                            self.assertEqual(event["dmg"], 100 - absorbed)
                            self.assertEqual(event.get("absorbed", 0), absorbed)
                            self.assertIs(event.get("armorBroken", False), absorbed > 0 and points == 0)
                    self.assertAlmostEqual(p.speed(r.now), shooter.speed(r.now))

    def test_heavy_armor_exact_lethal_and_sub_one_hp(self):
        shooter = self.create("defuse")
        p = self.connect(action="join", code=self.room.code, armor="heavy")
        r = self.play(shooter)
        p.hp = .24
        self.assertEqual(p.me(r.now)["hp"], 1)
        p.hp = 150
        for damage in (34, 165, 31):
            r._apply_hit(p, shooter, damage, False, 0, 0, shooter.weapon)
        self.assertEqual((p.hp, p.alive, p.eliminated), (0, False, True))
        self.assertEqual(r.state, "ended")

    def test_same_wave_rejoin_without_a_bot_does_not_refill_suit(self):
        store = self.game.store = Store(Config())
        self.addCleanup(store.close)
        token, _ = asyncio.run(store.authenticate(dict(username="guard", password="test123"), register=True))
        host = self.create("coop", token=token)
        r = self.room
        for _ in range(3):
            self.connect(action="join", code=r.code)
        self.play(host)
        host.bio_ready = False
        r.leave(host)
        self.assertFalse(any(q.team == HUMAN and q.is_bot for q in r.players.values()))
        back = self.connect(action="join", code=r.code, token=token)
        self.assertFalse(back.conn.latest("me")["bioReady"])
        r.leave(back)
        r._start_wave()
        back = self.connect(action="join", code=r.code, token=token)
        self.assertTrue(back.conn.latest("me")["bioReady"])

    def test_kit_timing_spawn_shield_and_respawn(self):
        shooter = self.create("tdm")
        r = self.room
        p = self.connect(action="join", code=r.code)
        r.handle(p, "kit", dict(loadout=p.loadout, armor="light"))
        self.assertEqual(p.conn.latest("kit")["armor"], "light")
        r.handle(p, "kit", dict(loadout=p.loadout, armor=["heavy"]))
        self.play(shooter)
        self.assertEqual(p.me(r.now)["armorPoints"], 40)
        shooter.teleport(0, 0, 12, 0, r.now)
        p.teleport(0, 0, 7, 0, r.now)
        p.shield_until = r.now + 1
        with patch.dict(r.limits["damage"], {shooter.weapon: 100}):
            self.assertTrue(r.shoot(shooter, shooter.eye(), [(0, -.1, -1)], r.now))
            self.assertEqual(p.me(r.now)["armorPoints"], 40)
            r.now += 2
            self.assertTrue(r.shoot(shooter, shooter.eye(), [(0, -.1, -1)], r.now))
        self.assertEqual(p.hp, p.max_hp - 80)
        r.handle(p, "kit", dict(loadout=p.loadout, armor="heavy", armorPoints=999))
        r.reconnect(p)
        self.assertEqual(p.conn.latest("welcome")["armor"], "heavy")
        self.assertEqual(p.conn.latest("me")["armorPoints"], 20)
        r._apply_hit(p, shooter, 100, False, 0, 0, shooter.weapon)
        self.assertFalse(p.alive)
        r.tick(p.respawn_at, 1/30)
        self.assertTrue(p.alive)
        self.assertEqual(p.me(r.now)["armorPoints"], 80)

    def test_replacement_preserves_damage(self):
        shooter = self.create("tdm")
        r = self.room
        p = self.connect(action="join", code=r.code, armor="heavy")
        r.handle(shooter, "roomSettings", {"fill": 2})
        self.play(shooter)
        r._apply_hit(p, shooter, 100, False, 0, 0, shooter.weapon)
        r.leave(p)
        replacement = self.connect(action="join", code=r.code, armor="heavy")
        self.assertEqual(replacement.conn.latest("me")["armorPoints"], 45)

    def test_account_defaults_validation_and_server_authority(self):
        store = self.game.store = Store(Config())
        self.addCleanup(store.close)
        token, profile = asyncio.run(store.authenticate(dict(username="tester", password="test123"), register=True))
        pid = profile["playerId"]
        self.assertEqual((profile["bioSuit"], profile["armor"]), (True, "none"))
        legacy = {k: v for k, v in profile.items() if k not in ("bioSuit", "armor")}
        with store.db:
            store.db.execute("UPDATE accounts SET profile=? WHERE id=?", (json.dumps(legacy), pid - 100000))
        self.assertEqual(store.profile_for_token(token), profile)
        for invalid in ({"bioSuit": 1}, {"bioSuit": "false"}, {"armor": {}}, {"armor": "super"}):
            with self.assertRaises(Problem):
                store.equip(pid, invalid)
        self.assertEqual(store.profile(pid), profile)
        store.equip(pid, {"armor": "heavy", "bioSuit": False})
        p = self.create("tdm", token=token, armor="none", bioSuit=True, armorPoints=200)
        self.assertEqual((p.bio_suit, p.armor), (False, "heavy"))
        self.assertEqual(p.conn.latest("me")["armorPoints"], 80)
