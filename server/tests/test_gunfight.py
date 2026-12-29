"""真人枪战独立规则与回合边界。"""
import json
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from game.config import Config
from game.entity import Player
from game.gunfight import GunfightRoom


class Client:
    def __init__(self):
        self.messages = []

    def send(self, text):
        self.messages.append(json.loads(text))


class GunfightTests(unittest.TestCase):
    def setUp(self):
        self.cfg = Config()
        self.room = GunfightRoom(self.cfg.maps["warehouse"], self.cfg, lambda: 0)
        self.blue, self.red, self.mate = [Player(i, str(i), Client(), self.cfg) for i in (1, 2, 3)]
        for p in (self.blue, self.red, self.mate):
            self.room.join(p)
        self.room.tick(100, 0.03)
        self.assertEqual(self.room.state, "prep")
        self.assertFalse(self.fire(self.blue))
        self.room.tick(self.room.state_ends, 0.03)
        self.assertGreater(self.red.shield_until, self.room.now)
        self.room.now += self.room.limits["spawnShield"] + .01
        self.blue.teleport(0, 0, 12, 0, self.room.now)
        self.red.teleport(0, 0, 7, 3.14, self.room.now)
        self.mate.teleport(0, 0, 10, 0, self.room.now)

    def fire(self, p):
        return self.room.shoot(p, p.eye(), [(0, -0.1, -1)], self.room.now)

    def test_gunfight_ignores_bio_bonus_and_keeps_damage_override(self):
        weapon = self.blue.weapon
        self.cfg.weapons[weapon]["bioBonus"] = 80
        self.cfg.rules["tdm"]["damage"][weapon] = 17
        self.assertTrue(self.fire(self.blue))
        self.assertAlmostEqual(self.red.hp, self.red.max_hp - 17)

    def test_dragon_in_gunfight_is_visual_only(self):
        self.blue.loadout[0] = self.blue.weapon = 'tianlong'
        self.blue.refill_ammo()
        self.red.teleport(.56,0,7,0,self.room.now)
        self.assertTrue(self.fire(self.blue))
        self.assertEqual(self.red.hp, self.red.max_hp)
        self.assertTrue(any(m.get('w')=='tianlong' and m['t']=='shot' for m in self.blue.conn.messages))

    def test_regroup_kit_and_bases(self):
        r,p=self.room,self.blue
        original=p.weapon
        request=['smg',*p.loadout[1:]]
        p.allowed_loadout=set(p.loadout)
        r.handle(p,'kit',{'loadout':request})
        self.assertIsNone(p.room_loadout)
        p.allowed_loadout.add('smg')
        r.handle(p,'kit',{'loadout':request})
        self.assertEqual(p.weapon,original)
        for _ in range(12):
            for q in (p,self.red):
                r._spawn_defender(q)
                self.assertIn([q.x,q.y,q.z],[pt[:3] for pt in r.map.data['bases'][q.side]])
        self.assertEqual(p.weapon,'smg')
        self.assertGreater(p.shield_until,r.now)

    def test_teammates_and_spawn_protection(self):
        r = self.room
        r.on_mark(self.blue, {"p": [0, 0, 0]})
        self.assertEqual(self.mate.conn.messages[-1]["t"], "mark")
        self.assertNotEqual(self.red.conn.messages[-1]["t"], "mark")
        self.red.shield_until = r.now + 2
        self.assertTrue(self.fire(self.blue))
        self.assertEqual(self.red.hp, self.red.max_hp)
        self.assertEqual(self.mate.hp, self.mate.max_hp)
        self.assertTrue(self.fire(self.red))
        self.assertEqual(self.red.shield_until, 0)
        r.tick(r.now + 0.3, 0.03)
        self.fire(self.blue)
        self.assertLess(self.red.hp, self.red.max_hp)
        self.assertEqual(self.mate.hp, self.mate.max_hp)

    def test_score_limit_and_new_round(self):
        r = self.room
        r.scores["blue"] = r.limits["scoreLimit"] - 1
        self.red.hp = 1
        self.fire(self.blue)
        self.assertEqual((r.state, r.winner), ("ended", "blue"))
        self.assertFalse(self.fire(self.blue))
        match = r.match_id
        r.tick(r.state_ends, 0.03)
        self.assertEqual((r.state, r.round_no), ("prep", 1))
        self.assertNotEqual(r.match_id, match)
        self.assertEqual(r.scores, {"red": 0, "blue": 0})
        self.assertTrue(self.red.alive)
        self.assertEqual((self.blue.kills, self.red.deaths), (0, 0))

    def test_timeout_and_forfeit(self):
        r = self.room
        for red, result in [(0, "draw"), (1, "red")]:
            r.scores["red"] = red
            r.tick(r.state_ends, 0.03)
            self.assertEqual(r.winner, result)
            r.tick(r.state_ends, 0.03)
            r.tick(r.state_ends, 0.03)
        r.leave(self.red)
        self.assertEqual(r.winner, "blue")
        r.tick(r.state_ends, 0.03)
        self.assertNotEqual(self.blue.side, self.mate.side)

    def test_full_rooms_on_all_maps(self):
        for gmap in self.cfg.maps.values():
            r = GunfightRoom(gmap, self.cfg, lambda: 0)
            for i in range(1, self.cfg.rules["maxPlayers"] + 1):
                r.join(Player(i, str(i), Client(), self.cfg))
            r.tick(1, 0.03)
            self.assertEqual(r._balance(), 0)
            for p in r.players.values():
                self.assertTrue(r._body_free(p, p.x, p.y, p.z), gmap.id)
                self.assertEqual(p.z > 0, p.side == "blue", gmap.id)

class GunfightFillTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        random.seed(703)
        self.cfg = Config()
        ids = iter(range(100, 1000))
        self.host = Player(1, 'host', Client(), self.cfg)
        self.guest = Player(2, 'guest', Client(), self.cfg)
        self.room = GunfightRoom(self.cfg.maps['greenhouse'], self.cfg, lambda: next(ids),
                                 5, capacity=5, code="1234", difficulty='hard')
        self.room.join(self.host)
        self.room.on_start(self.host, {})
        self.room.tick(self.room.state_ends, 1/30)

    def test_replacement_preserves_score_and_balance(self):
        r = self.room
        self.assertEqual((r.state, len(r.players), r._balance()), ('playing', 5, 1))
        r.scores['blue'] = 6
        for p in r.players.values():
            if p.is_bot and p.side != self.host.side:
                p.hp = 38
                p.next_fire = r.now + 0.7
                p.score = 120
        r.join(self.guest)
        self.assertEqual((self.guest.hp, self.guest.next_fire, self.guest.score), (38, r.now+0.7, 0))
        self.assertNotEqual(self.host.side, self.guest.side)
        self.assertEqual((r.real_count(), len(r.players), r._balance()), (2, 5, 1))
        self.assertEqual(r.scores['blue'], 6)
        r.leave(self.host)
        self.assertEqual(r.host, self.guest.id)
        self.assertEqual((r.real_count(), len(r.players), r._balance()), (1, 5, 1))
        self.assertEqual(r.scores['blue'], 6)
        r.leave(self.guest)
        self.assertEqual((r.state, len(r.players)), ('waiting', 0))

    def test_leave_then_retake_same_seat(self):
        r = self.room
        r.join(self.guest)
        self.guest.player_id = "312901"
        self.guest.hp = 47
        self.guest.next_fire = r.now+0.84
        side = self.guest.side
        r.leave(self.guest)
        temporary = next(q for q in r.players.values() if q.replacing_uid == "312901")
        self.assertEqual((temporary.hp, temporary.side), (47, side))
        self.assertAlmostEqual(temporary.next_fire, r.now+0.84)
        returning = Player(7, "return", Client(), self.cfg)
        returning.player_id = self.guest.player_id
        r.join(returning)
        self.assertEqual((returning.hp, returning.side), (47, side))
        self.assertNotIn(temporary.id, r.players)

    def test_odd_team_advantage_rotates(self):
        r = self.room
        self.assertEqual(r._balance(), 1)
        r.tick(r.state_ends, 1/30)
        r.tick(r.state_ends, 1/30)
        self.assertEqual(r.state, 'waiting')
        r.on_start(self.host, {})
        self.assertEqual(r._balance(), -1)

    def test_private_friends_can_play_three_against_one(self):
        r = self.room
        r.tick(r.state_ends, 1/30)
        r.tick(r.state_ends, 1/30)
        r.join(self.guest)
        third = Player(3, 'third', Client(), self.cfg)
        r.join(third)
        for p in (self.host, self.guest, third):
            r.handle(p, "switchTeam", {"side": "red"})
        r.handle(self.host, "roomSettings", {"fill": 4})
        r.on_start(self.host, {})
        self.assertEqual((r.state, len(r.players), r._balance()), ("prep", 4, -2))
        self.assertTrue(all(p.side == "red" for p in (self.host, self.guest, third)))
        self.assertEqual(next(p.side for p in r.players.values() if p.is_bot), "blue")

    def test_visible_side_and_shield(self):
        r = self.room
        bot = next(p for p in r.players.values() if p.side != self.host.side)
        mate = next(p for p in r.players.values() if p is not bot and p.side == bot.side)
        r.now+=r.limits["spawnShield"]+.1
        bot.teleport(0, 0, 16, 0, r.now)
        self.host.teleport(0, 0, 13, 0, r.now)
        mate.teleport(1, 0, 14, 0, r.now)
        self.assertTrue(bot.brain._visible(r, self.host, r.now))
        self.assertFalse(bot.brain._visible(r, mate, r.now))
        self.host.shield_until = r.now+1
        self.assertFalse(bot.brain._visible(r, self.host, r.now))
        self.host.teleport(0, 0, 9, 0, r.now)
        # 由树岛入口的实心遮挡隔开，即使保护到期也不能直接锁定。
        self.assertFalse(bot.brain._visible(r, self.host, r.now+2))

    def test_public_bots_fight(self):
        ids = iter(range(200, 500))
        r = GunfightRoom(self.cfg.maps['greenhouse'], self.cfg, lambda: next(ids), bot_fill=8)
        r.join(Player(99, 'solo', Client(), self.cfg))
        r.tick(1, 1/30)
        self.assertEqual((r.state, len(r.players), r._balance()), ('prep', 8, 0))
        r.tick(r.state_ends, 1/30)
        for _ in range(25*30):
            r.tick(r.now+1/30, 1/30)
        bots = [p for p in r.players.values() if p.is_bot]
        self.assertTrue(any(p.brain.first_contact is not None for p in bots))
        self.assertGreater(sum(p.kills for p in bots), 0)
        for p in bots:
            self.assertTrue(set(p.loadout) <= set(self.cfg.rules['bots']['weapons']))

