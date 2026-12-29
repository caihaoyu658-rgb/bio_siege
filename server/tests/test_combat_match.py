"""扩展战斗与赛制回归，使用真实地图与假连接，完全在进程内执行。"""
from __future__ import annotations

import json
import math
import unittest
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from game.config import Config, upgrade_snapshot
from game.entity import HUMAN, ZOMBIE, Player
from game.match import reward_preview
from game.room import Room, WAITING, PLAYING, ENDED


class Conn:
    dead = False

    def __init__(self):
        self.messages = []

    def send(self, data):
        self.messages.append(json.loads(data))

    def last(self, t):
        return next(m for m in reversed(self.messages) if m["t"] == t)


class Wallet:
    def __init__(self):
        self.transactions = {}

    def reward(self, uid, tx, coins, points, details):
        if tx in self.transactions:
            raise AssertionError("重复发奖")
        self.transactions[tx] = (uid, coins, points, details)
        return {"coins": coins, "points": points}


class MatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Config()

    def start(self, count=5, **kwargs):
        ids = iter(range(1, 100))
        room = Room(self.cfg.maps["warehouse"], self.cfg, lambda: next(ids), bot_fill=0, **kwargs)
        for _ in range(count):
            p = Player(room.next_id(), "同名", Conn(), self.cfg)
            p.player_id = str(100000+p.id)
            room.join(p)
        room._start_prep()
        room._start_playing()
        humans = [p for p in room.players.values() if p.team == HUMAN]
        mother = next(p for p in room.players.values() if p.mother)
        for i, p in enumerate(humans):
            p.teleport(10, 0, 5 + i, 0, room.now)
        mother.teleport(0, 0, 12, 0, room.now)
        room.now = 5
        return room, humans, mother

    def eligible(self):
        room, humans, mother = self.start()
        for player in humans[1:]:
            room.infect(player, mother)
        return room, humans[0], humans[1], mother

    def test_infection_bonus_once_per_conversion_and_broadcast_to_everyone(self):
        room, humans, mother = self.start()
        victim, *survivors = humans
        self.assertTrue(all(p.bonus == 0 for p in room.players.values()))
        for p in room.players.values():
            p.conn.messages.clear()
        room.infect(victim, mother)
        self.assertEqual((victim.team, victim.bonus, mother.bonus), (ZOMBIE, 0, 0))
        for viewer in room.players.values():
            updates = {p["id"]: p["bonus"] for msg in viewer.conn.messages
                       if msg["t"] == "pi" for p in msg["players"]}
            self.assertEqual([updates[p.id] for p in survivors], [30, 30, 30])
        room.infect(victim, mother)
        room._spawn_enemy(victim)
        self.assertEqual([p.bonus for p in survivors], [30, 30, 30])
        room._start_prep()
        self.assertTrue(all(p.bonus == 0 for p in room.players.values()))

    def test_infection_bonus_includes_live_heroes_but_not_hero_damage_or_elimination(self):
        with patch.dict(self.cfg.rules["heroes"]["tiers"]["5"], trigger=3, slots=1):
            room, (hero, first, second, last), mother = self.start()
            room.infect(first, mother)
            self.assertTrue(room.transform(hero, "guardian"))
            room._hurt_hero(hero, first)
            room.infect(hero, mother)
            self.assertEqual((hero.bonus, last.bonus), (30, 30))
            room.infect(second, first)
            self.assertEqual((hero.bonus, last.bonus), (60, 60))
            hero.hp = 1
            room._hurt_hero(hero, mother)
            self.assertTrue(hero.eliminated)
            self.assertEqual(last.bonus, 60)
            previous = hero.bonus
            room.infect(last, first)
            self.assertEqual(hero.bonus, previous)

    def test_infection_bonus_shares_kill_cap_and_can_be_disabled(self):
        room, (first, second, scorer, teammate), mother = self.start()
        with patch.dict(room.rules["bulletBonus"], perInfection=17, perKill=19, cap=40):
            room.infect(first, mother)
            room._damage_zombie(first, scorer, first.hp, False, 0, 0, "rifle")
            self.assertEqual((scorer.bonus, teammate.bonus), (36, 17))
            room.infect(second, mother)
            self.assertEqual((scorer.bonus, teammate.bonus), (40, 34))
            room.rules["bulletBonus"]["perInfection"] = 0
            room.infect(scorer, mother)
            self.assertEqual(teammate.bonus, 34)

    def test_dragon_wide_hit_and_splash(self):
        for mode in ('infection','coop'):
            with self.subTest(mode=mode):
                room, h, z, mother = self.eligible()
                room.mode, room.coop = mode, mode == "coop"
                h.loadout[0] = h.weapon = 'tianlong'
                h.refill_ammo()
                h.teleport(0,0,12,0,room.now)
                z.teleport(.56,0,7,0,room.now)
                mother.teleport(-.95,0,7,0,room.now)
                zhp, mhp = z.hp, mother.hp
                self.assertTrue(room.shoot(h,h.eye(),[(0,-.1,-1)],room.now))
                self.assertGreater(zhp-z.hp, room.rules["dragonBurst"]["burstDamage"])
                self.assertTrue(0 < mhp-mother.hp < room.rules["dragonBurst"]["burstDamage"])

    def test_hero_only_has_knife_and_ability_does_not_clear_recovery(self):
        for role, mul in (('guardian', 1.12), ('dash', 1.2), ('overdrive', 1.28), ('falcon', 1.1)):
            with self.subTest(role=role):
                room, h, z, mother = self.eligible()
                h.owned_heroes = {role}
                h.ammo["rifle"][0] = 4
                self.assertTrue(room.start_reload(h))
                self.assertTrue(room.transform(h, role))
                self.assertEqual((h.weapon, h.reload_end, h.ammo["rifle"][0]), ("knife", 0, 4))
                self.assertFalse(room.start_reload(h))
                mother.teleport(-6, 0, 10, 0, room.now)
                h.teleport(0, 0, 12, 0, room.now)
                z.teleport(0, 0, 10, 0, room.now)
                aim = (0, -.35, -1)
                fire = {"o": h.eye(), "d": [aim], "heavy": True}
                for weapon in ("rifle", "pistol", role):
                    room.handle(h, "sw", {"w": weapon})
                    room.handle(h, "fire", dict(fire, w=weapon))
                    self.assertEqual(h.weapon, "knife")
                    self.assertIsNone(h.pending)
                self.assertFalse(room.shoot(h, h.eye(), [aim], room.now))
                self.assertEqual(z.hp, z.max_hp)
                room.handle(h, "fire", dict(fire, w="knife"))
                self.assertEqual(h.pending[0], "heavy")
                self.assertEqual(z.hp, z.max_hp)
                room.now = h.pending[1]
                room.advance_action(h, room.now, .03)
                self.assertAlmostEqual(z.max_hp-z.hp, room.rules["knife"]["heavy"]["damage"] * mul)
                ready = h.next_fire
                self.assertTrue(room.use_ability(h, aim))
                self.assertEqual(ready, h.next_fire)
                self.assertFalse(room.start_knife(h, False, aim))
                room.reconnect(h)
                self.assertEqual(h.conn.last("me")["w"], "knife")
                self.assertGreater(h.conn.last("me")["attack"], 0)
                replacement = Player(50, "补位", None, self.cfg)
                replacement.take_seat(h, room.now)
                self.assertEqual((replacement.hero_id, replacement.weapon, replacement.next_fire),
                                 (role, "knife", ready))

    def test_hero_unlock_shield_and_no_reinfection(self):
        room, h, z, mother = self.eligible()
        h.ammo["rifle"] = [3, 0]
        self.assertTrue(h.can_transform)
        room.handle(h, "hero", {"id": "overdrive"})
        self.assertIn("无法变身", h.conn.last("notice")["text"])
        room.handle(h, "hero", {"id": "guardian"})
        self.assertEqual((h.hp, h.hero_id, h.ammo["rifle"][0]), (1440, "guardian", 3))
        h.hp -= 100
        self.assertFalse(room.transform(h, "dash"))
        self.assertEqual(h.hp, 1340)
        self.assertTrue(room.use_ability(h))
        self.assertFalse(room.use_ability(h))
        self.assertEqual(h.shield, 600)
        for _ in range(3):
            room._hurt_hero(h, z)
        self.assertTrue(z.conn.last("shieldHit")["broken"])
        self.assertFalse(any(m["t"] == "hurt" for m in h.conn.messages))
        self.assertEqual(h.me(room.now)["ablOn"], 0)
        self.assertEqual((h.shield, h.hp, z.score), (0, 1340, 0))
        room._hurt_hero(h, z)
        self.assertEqual((h.hp, z.score), (1140, 1))
        room.infect(h, mother)
        self.assertEqual(h.team, HUMAN)
        for _ in range(6):
            room._hurt_hero(h, z)
        self.assertEqual((h.alive, h.eliminated, h.team), (False, True, HUMAN))
        self.assertEqual((z.score, z.level, z.infects), (26, 1, 0))
        self.assertEqual((room.state, room.winner), (ENDED, "zombie"))

    def test_guardian_shield_feedback_and_damage_spillover(self):
        room, hero, z, _ = self.eligible()
        self.assertTrue(room.transform(hero, "guardian"))
        self.assertTrue(room.use_ability(hero))
        ready = hero.ability_ready
        room._hurt_hero(hero, z)
        self.assertFalse(hero.conn.last("shieldHit")["broken"])
        self.assertEqual(hero.shield, 400)
        hero.shield = 120
        room._hurt_hero(hero, z)
        self.assertTrue(hero.conn.last("shieldHit")["broken"])
        self.assertEqual(hero.conn.last("hurt")["dmg"], 80)
        self.assertEqual((hero.hp, hero.shield), (hero.max_hp - 80, 0))
        self.assertEqual(hero.ability_ready, ready)
        self.assertFalse(room.use_ability(hero))

    def test_overdrive_multiplies_knife_damage_and_expires(self):
        room, h, z, mother = self.eligible()
        mother.teleport(-6, 0, 10, 0, room.now)
        h.owned_heroes.add("overdrive")
        room.transform(h, "overdrive")
        self.assertEqual(h.hp, 1080)
        h.bonus = 60
        self.assertTrue(room.use_ability(h))
        h.teleport(0, 0, 12, 0, room.now)
        z.teleport(0, 0, 10, 0, room.now)
        self.assertTrue(room.start_knife(h, False, (0, 0, -1)))
        room.now = h.pending[1]
        room.advance_action(h, room.now, .03)
        self.assertAlmostEqual(z.max_hp-z.hp, room.rules["knife"]["light"]["damage"] * 1.28 * 1.35)
        room.now += 6.1
        self.assertAlmostEqual(room._knife_multiplier(h), 1.28)
        self.assertFalse(room.use_ability(h))

    def falcon(self):
        room, h, z, mother = self.eligible()
        mother.teleport(-6, 0, 10, 0, room.now)
        h.teleport(0, 0, 12, 0, room.now)
        self.assertTrue(room.transform(h, "falcon"))
        return room, h, z

    def swing(self, room, h, move, heavy=False):
        room.now = max(room.now, h.next_fire)
        self.assertTrue(room.start_knife(h, heavy, (0, 0, -1)))
        self.assertFalse(room.start_knife(h, heavy, (0, 0, -1)))
        _, hit, end, _ = h.pending
        room.now = hit
        room.handle(h, "m", dict(p=[h.x, h.y, h.z], r=[0, 0], q=h.spawn_seq, move=move, f=1))
        room.advance_action(h, room.now, .03)
        if h.pending:
            room.now = end
            room.advance_action(h, room.now, .03)
        self.assertIsNone(h.pending)
        return h.conn.last("swingResult")["hit"]

    def test_falcon_four_swings_blink_in_current_input_direction_and_ignore_late_position(self):
        room, h, z = self.falcon()
        seq = h.spawn_seq
        self.assertTrue(room.start_knife(h, False, (0, 0, -1)))
        room.on_cancel(h, {})
        for count in (1, 2, 3):
            self.assertFalse(self.swing(room, h, [0, -1]))
            self.assertEqual(h.me(room.now)["blinkCount"], count)
        self.assertEqual((h.x, h.z), (0, 12))
        room.reconnect(h)
        self.assertEqual(h.conn.last("me")["blinkCount"], 3)
        replacement = Player(80, "接手", None, self.cfg)
        replacement.take_seat(h, room.now)
        self.assertEqual((replacement.blink_count, replacement.move_input), (3, (0, 0)))
        self.assertFalse(self.swing(room, h, [1, 1]))
        self.assertAlmostEqual(h.x, .5 / math.sqrt(2))
        self.assertAlmostEqual(h.z, 12 + h.x)
        self.assertEqual((h.blink_count, h.spawn_seq), (0, seq+1))
        self.assertTrue(h.conn.last("tp")["blink"])
        self.assertEqual(z.conn.last("blink")["from"], [0, 0, 12])
        self.assertEqual(z.conn.last("blink")["p"], [h.x, h.y, h.z])
        room.on_move(h, dict(p=[0, 0, 12], r=[0, 0], q=seq, move=[0, 0]))
        self.assertGreater(h.z, 12)
        self.assertIsNone(h.motion)
        self.assertGreater(h.next_fire, room.now)

    def test_falcon_power_resets_counter_and_only_boosts_light(self):
        room, h, z = self.falcon()
        z.teleport(0, 0, 8.9, 0, room.now)
        self.assertTrue(self.swing(room, h, [1, 0]))
        self.assertAlmostEqual(z.max_hp-z.hp, 302.5)
        self.assertEqual(h.blink_count, 1)
        self.assertTrue(room.use_ability(h))
        self.assertEqual(h.blink_count, 0)
        for heavy, expected, count in ((False, 408.375, 1), (True, 858, 1), (False, 408.375, 0)):
            before = z.hp
            self.assertTrue(self.swing(room, h, [-1, 0], heavy))
            self.assertAlmostEqual(before - z.hp, expected)
            self.assertEqual(h.blink_count, count)
        self.assertAlmostEqual(h.x, -.5)
        self.assertFalse(self.swing(room, h, [1, 0]))
        self.assertEqual(h.blink_count, 1)
        room.now = h.ability_until
        room.advance_action(h, room.now, .03)
        self.assertEqual(h.blink_count, 0)
        self.assertAlmostEqual(room._knife_multiplier(h), 1.1)
        self.assertFalse(room.use_ability(h))
        self.assertFalse(self.swing(room, h, [1, 0]))
        self.assertFalse(self.swing(room, h, [1, 0]))
        self.assertAlmostEqual(h.x, -.5)
        self.assertEqual(h.blink_count, 2)
        room._start_prep()
        self.assertEqual(h.blink_count, 0)

    def test_falcon_reach_and_safe_blink(self):
        room, h, z = self.falcon()
        spec = room.rules["heroes"]["classes"]["falcon"]
        for kind in ("light", "heavy"):
            self.assertAlmostEqual(h.knife_reach(kind), 3.15)
            z.teleport(0, 0, 8.85, 0, room.now)
            self.assertFalse(room._knife_hit(h, kind, (0, 0, -1)))
            with patch.dict(self.cfg.attack, range=2.5):
                self.assertTrue(room._knife_hit(h, kind, (0, 0, -1)))
        with patch.dict(spec, blinkEvery=1), patch.dict(spec["ability"], distance=2):
            seq = h.spawn_seq
            for invalid in ([0, 0], [1, float("nan")], [9, 9], [1], None):
                self.swing(room, h, invalid)
            with patch.object(room.map, "box_free", return_value=False):
                self.swing(room, h, [1, 0])
            self.assertEqual((h.x, h.z, h.spawn_seq), (0, 12, seq))
            z.teleport(1, 0, 12, 0, room.now)
            self.swing(room, h, [1, 0])
            self.assertTrue(0 < h.x <= .301)
            stop = h.x
            self.swing(room, h, [-1, 0])
            self.assertAlmostEqual(h.x, stop-2)

    def test_upgrade_legacy_hero_rules_only_once(self):
        for custom in (False, True):
            data = Config().snapshot()
            heroes = data["rules"]["heroes"]
            heroes["refill"] = True
            classes = heroes["classes"]
            del classes["falcon"], data["economy"]["items"]["falcon"]
            data["economy"]["starter"].remove("falcon")
            for spec in classes.values():
                spec.update(bonus=10, meleeMul=1)
            if custom:
                classes["guardian"]["meleeMul"] = .87
            ab = classes["overdrive"]["ability"]
            ab["bonus"] = 33 if custom else 50
            upgrade_snapshot(data)
            self.assertNotIn("refill", heroes)
            self.assertTrue(all("bonus" not in spec for spec in classes.values()))
            self.assertEqual([spec["meleeMul"] for spec in classes.values()],
                             [.87 if custom else 1.12, 1.2, 1.28, 1.1])
            self.assertEqual(ab["bonus"], 33 if custom else 35)
            classes["guardian"]["meleeMul"] = 1
            ab["bonus"] = 50
            upgrade_snapshot(data)
            self.assertEqual((classes["guardian"]["meleeMul"], ab["bonus"]), (1, 50))

    def test_old_knife_snapshot_preserves_custom_settings(self):
        data = Config().snapshot()
        roles = data["rules"]["heroes"]["classes"]
        del roles["falcon"], data["economy"]["items"]["falcon"]
        data["economy"]["starter"].remove("falcon")
        for spec in roles.values():
            del spec["speedMul"], spec["reachBonus"]
        roles["guardian"]["meleeMul"] = .5
        roles["guardian"]["ability"].update(cooldown=24, duration=21, shield=444)
        roles["dash"].update(hpMul=1, meleeMul=.55)
        roles["dash"]["ability"].update(cooldown=14, distance=4)
        roles["overdrive"]["meleeMul"] = .7
        roles["overdrive"]["ability"].update(cooldown=28, bonus=20)
        upgrade_snapshot(data)
        self.assertEqual(roles["guardian"]["meleeMul"], 1.12)
        self.assertEqual(roles["guardian"]["ability"]["shield"], 444)
        self.assertEqual(roles["guardian"]["ability"]["cooldown"], 24)
        self.assertEqual(roles["dash"], self.cfg.rules["heroes"]["classes"]["dash"])
        self.assertEqual(roles["overdrive"]["meleeMul"], .7)
        self.assertEqual(roles["overdrive"]["ability"]["bonus"], 35)
        roles["guardian"]["meleeMul"] = .5
        self.assertEqual(upgrade_snapshot(data)["rules"]["heroes"]["classes"]["guardian"]["meleeMul"], .5)

    def test_blade_reach_and_speed_only_apply_to_transformed_human(self):
        room, h, z, mother = self.eligible()
        mother.teleport(-6, 0, 10, 0, room.now)
        h.teleport(0, 0, 12, 0, room.now)
        z.teleport(0, 0, 9.45, 0, room.now)
        room.on_switch(h, {"w":"knife"})
        self.assertAlmostEqual(h.speed(room.now), 5 * 1.18)
        self.assertFalse(room._knife_hit(h, "heavy", (0,0,-1)))
        self.assertTrue(room.transform(h, "dash"))
        self.assertAlmostEqual(h.speed(room.now), 5 * 1.22)
        self.assertTrue(room._knife_hit(h, "heavy", (0,0,-1)))
        z.teleport(0, 0, 9.2, 0, room.now)
        self.assertFalse(room._knife_hit(h, "heavy", (0,0,-1)))
        h.become_human()
        self.assertAlmostEqual(h.knife_reach("heavy"), 2.5)

    def test_hero_dash_blocks_on_players_and_geometry(self):
        room, h, z, _ = self.eligible()
        self.assertTrue(room.transform(h, "dash"))
        h.teleport(0, 0, 12, 0, room.now)
        z.teleport(0, 0, 10, 0, room.now)
        self.assertTrue(room.use_ability(h, (0, 0, -1)))
        room.advance_action(h, room.now, .25)
        self.assertTrue(10.69 <= h.z < 11)
        self.assertIsNone(h.motion)
        self.assertTrue(h.conn.last("tp")["motion"])
        room.now += 20
        self.assertTrue(room.use_ability(h, (1, 0, 0)))
        with patch.object(room.map, "box_free", return_value=False):
            room.advance_action(h, room.now, .25)
        self.assertEqual(h.x, 0)

    def test_hook_requires_sight_range_and_living_connected_source(self):
        room, humans, mother = self.start()
        mother.zclass = "hook"
        target = humans[0]
        mother.teleport(-5, 0, 12, 0, room.now)
        target.teleport(-5, 0, 6, 0, room.now)
        d = (0, -.14, -1)
        direction = tuple(v/math.hypot(*d) for v in d)
        with patch.object(room.map, "line_of_sight", return_value=False):
            room._hook(mother, direction)
        self.assertIsNone(target.motion)
        self.assertTrue(room.use_ability(mother, direction))
        self.assertFalse(room.use_ability(mother, direction))
        room.advance_action(mother, room.now, .03)
        self.assertIsNone(target.motion)
        room.now += .5
        room.advance_action(mother, room.now, .03)
        self.assertEqual(target.conn.last("chain")["target"], target.id)
        room.advance_action(target, room.now, .08)
        self.assertGreater(target.z, 6)
        stop = target.z
        mother.conn.dead = True
        room.advance_action(target, room.now, .5)
        self.assertEqual(target.z, stop)
        self.assertIsNone(target.motion)
        mother.conn.dead = False
        room._hook(mother, direction)
        room.advance_action(target, room.now, 1)
        self.assertAlmostEqual(target.z, stop + 4)
        self.assertEqual(target.team, HUMAN)

    def test_brute_reduction_knockback_speed_and_expiration(self):
        room, humans, z = self.start()
        z.zclass = "brute"
        base = z.speed(room.now)
        self.assertTrue(room.use_ability(z))
        self.assertAlmostEqual(z.speed(room.now), base * 1.2)
        before = z.hp
        room._damage_zombie(z, humans[0], 100, False, 4, 0, "rifle")
        self.assertEqual(before - z.hp, 50)
        self.assertAlmostEqual(z.conn.last("hurt")["kb"][0], z.zcfg()["kbResist"]*2)
        room.now += 6
        room._damage_zombie(z, humans[0], 100, False, 4, 0, "rifle")
        self.assertEqual(before - z.hp, 150)

    def test_claw_windup_and_level_persists_until_next_round(self):
        room, humans, z = self.start()
        mother_hp = z.max_hp
        h = humans[0]
        h.teleport(0, 0, 10, 0, room.now)
        room.handle(z, "atk", {"d": [0, 0, 1]})
        room.now += .25
        room.advance_action(z, room.now, .03)
        self.assertEqual(h.team, HUMAN)
        self.assertFalse(z.conn.last("swingResult")["hit"])
        self.assertTrue(h.bio_ready)
        room.now += 1
        room.handle(z, "atk", {"d": [0, 0, -1]})
        room.advance_action(z, room.now, .03)
        self.assertEqual(h.team, HUMAN)
        room.now += .15
        room.advance_action(z, room.now, .03)
        self.assertEqual((h.team, h.bio_ready, z.infects, z.score), (HUMAN, False, 0, 0))
        self.assertTrue(z.conn.last("swingResult")["hit"])
        room.now = z.attack_ready
        room.handle(z, "atk", {"d": [0, 0, -1]})
        room.now = z.pending[1]
        room.advance_action(z, room.now, .03)
        self.assertEqual(h.team, ZOMBIE)
        self.assertTrue(z.conn.last("swingResult")["hit"])
        room.infect(h, z)
        room.infect(humans[1], z)
        self.assertEqual((z.level, z.infects, z.score), (3, 2, 40))
        room._spawn_enemy(z)
        self.assertTrue(z.mother)
        self.assertEqual((z.level, z.max_hp), (3, mother_hp + 600))
        room._start_prep()
        self.assertEqual((z.level, z.score), (1, 40))

    def test_knife_terminal_mode_windup_interruption_and_cooldown(self):
        for finish, heavy, eliminated in [("heavy", False, False), ("heavy", True, True), ("any", False, True)]:
            with self.subTest(finish=finish, heavy=heavy):
                room, humans, z = self.start()
                h = humans[0]
                h.teleport(0, 0, 10, 0, room.now)
                z.hp = 1
                room.on_switch(h, {"w": "knife"})
                room.now += .4
                with patch.dict(room.rules["knife"], finish=finish):
                    fire = {"w":"knife", "heavy": heavy, "o":list(h.eye()), "d":[[0, 0, 1]]}
                    room.on_fire(h, fire)
                    self.assertIsNotNone(h.pending)
                    room.handle(h, "cancel", {})
                    self.assertIsNone(h.pending)
                    room.on_fire(h, fire)
                    self.assertIsNone(h.pending)
                    room.now += 1
                    room.on_fire(h, fire)
                    self.assertEqual(h.pending[0], "heavy" if heavy else "light")
                    room.advance_action(h, room.now, .03)
                    self.assertTrue(z.alive)
                    room.now += room.rules["knife"][h.pending[0]]["windup"] + .02
                    room.advance_action(h, room.now, .03)
                    room.advance_action(h, room.now+.01, .01)
                    self.assertEqual((h.kills, h.score), (1, 8 if eliminated else 5))
                    self.assertEqual(z.eliminated, eliminated)
                    self.assertEqual(room.state, ENDED if eliminated else PLAYING)

    def test_five_round_series_ends_at_three_private_rematch_refreshes_once(self):
        room, humans, z = self.start(code="ABCD12", rounds=5)
        p = humans[0]
        room.store = Wallet()
        refresh = []
        room.refresh_config = lambda: refresh.append(True)
        match = room.match_id
        for index, winner in enumerate(["human", "zombie", "human", "human"], 1):
            room.award(p, "kill")
            room._end_round(winner)
            room._end_round("zombie")
            self.assertEqual(room.round_no, index)
            self.assertEqual(p.score, index*5)
            self.assertEqual(room.finished, index == 4)
            if index < 4:
                room.tick(room.state_ends, .03)
                self.assertEqual(room.match_id, match)
                room._start_playing()
        receipt = p.conn.last("result")
        self.assertEqual(receipt["wins"], {"human":3, "zombie":1})
        self.assertEqual((receipt["rank"], receipt["played"], receipt["final"]), (1, 4, True))
        self.assertEqual((receipt["reward"]["totalCoins"], receipt["reward"]["totalPoints"]), (580, 30))
        room.reconnect(p)
        self.assertEqual(len(room.store.transactions), 5)
        self.assertEqual(p.conn.last("result"), receipt)
        self.assertEqual(refresh, [])
        room.tick(room.state_ends, .03)
        self.assertEqual(room.state, WAITING)
        room.on_start(room.players[room.host], {})
        self.assertNotEqual(room.match_id, match)
        self.assertEqual((p.score, room.round_no, refresh), (0, 1, [True]))

    def test_bots_occupy_rank_ties_share_rewards_and_idle_receives_none(self):
        room, humans, _ = self.start(count=4, rounds=1)
        room.store = Wallet()
        room._add_bot()
        bot = next(p for p in room.players.values() if p.is_bot)
        room.award(bot, "kill", 3)
        for p in humans[:2]:
            room.award(p, "kill")
        room._end_round("human")
        report = humans[0].conn.last("result")
        self.assertEqual([row["rank"] for row in report["board"]], [1,2,2,4,4])
        self.assertEqual(len(room.store.transactions), 4)
        self.assertFalse(humans[2].conn.last("result")["history"][-1]["valid"])

    def test_late_and_training_rewards_are_floored_and_proportional(self):
        result = reward_preview(self.cfg.rules, "infection", 5, 2, 2, 3, True)
        self.assertEqual((result["coins"], result["points"], result["totalCoins"]), (133, 8, 153))

    def test_bot_handover_preserves_mother_cooldown_and_own_inventory(self):
        room, humans, z = self.start(count=3)
        # 让一个真人母体离场，由人机临时代替，再让另一个真人接手。
        room.capacity = room.bot_fill = 3
        z.zclass = "hook"
        z.hp = 52
        z.ability_ready = room.now + 16
        z.attack_ready = room.now + .4
        room.award(z, "infect")
        room.leave(z)
        bot = next(q for q in room.players.values() if q.is_bot)
        self.assertTrue(bot.mother)
        self.assertEqual((bot.hp, bot.ability_ready, bot.score), (52, z.ability_ready, 0))
        room.award(bot, "infect", 2)
        guest = Player(room.next_id(), "新队员", Conn(), self.cfg)
        guest.zclass = "brute"
        guest.loadout = ["sniper", "pistol", "knife"]
        room.join(guest)
        self.assertEqual((guest.hp, guest.max_hp, guest.team), (52, z.max_hp, ZOMBIE))
        self.assertEqual((guest.mother, guest.zclass, guest.next_zclass), (True, "hook", "brute"))
        self.assertEqual((guest.ability_ready, guest.attack_ready), (z.ability_ready, z.attack_ready))
        self.assertIn(guest.id, room._last_mothers)
        self.assertEqual((guest.loadout[0], guest.score, guest.infects), ("sniper", 0, 0))
        room._end_round("human")
        report = guest.conn.last("result")
        self.assertEqual(report["rank"], 3)
        self.assertEqual(report["board"][0]["playerId"], bot.player_id)
        self.assertTrue(report["board"][0]["left"])
        self.assertTrue(report["board"][1]["left"])
        room._start_prep()
        self.assertEqual(guest.zclass, "brute")

    def test_replacement_preserves_elimination_and_own_score_on_rejoin(self):
        room, humans, z = self.start(count=4)
        room.capacity = room.bot_fill = 4
        old = humans[0]
        room.award(old, "kill")
        room.infect(old, z)
        room._damage_zombie(old, humans[1], old.hp, False, 0, 0, "knife")
        self.assertTrue(old.eliminated)
        room.leave(old)
        bot = next(q for q in room.players.values() if q.is_bot)
        self.assertTrue(bot.eliminated)
        revived = Player(room.next_id(), "本人", Conn(), self.cfg)
        revived.player_id = old.player_id
        room.join(revived)
        self.assertEqual((revived.alive, revived.eliminated, revived.hp, revived.score), (False, True, 0, 5))
        self.assertEqual(revived.conn.last("welcome")["preferredClass"], revived.next_zclass)
        self.assertNotIn(revived.player_id, room.departed)
        room._update_player(revived, room.now+30, .03)
        self.assertFalse(revived.alive)

    def test_unfilled_private_room_requires_two_real_players(self):
        ids = iter(range(1, 100))
        room = Room(self.cfg.maps["warehouse"], self.cfg, lambda: next(ids), bot_fill=0, code="123456")
        host = Player(room.next_id(), "房主", Conn(), self.cfg)
        room.join(host)
        room.handle(host, "start", {})
        self.assertEqual((room.state, room.round_no), (WAITING, 0))
        guest = Player(room.next_id(), "队友", Conn(), self.cfg)
        room.join(guest)
        room.handle(host, "start", {})
        room.leave(guest)
        room.tick(room.state_ends, .03)
        self.assertEqual((room.state, room.round_no), (WAITING, 0))
        room.join(guest)
        room.handle(host, "start", {})
        self.assertEqual(room.round_no, 1)

    def test_hold_state_when_all_connections_are_awaiting_reconnect(self):
        room, humans, z = self.start()
        left = room.state_ends - room.now
        z.ability_ready = room.now + 10
        for q in room.players.values():
            q.conn.dead = True
        room.tick(room.now + 15, .03)
        self.assertEqual(room.state_ends - room.now, left)
        self.assertEqual(z.ability_ready - room.now, 10)
        z.conn.dead = False
        room.reconnect(z)
        self.assertEqual(z.conn.last("me")["abl"], 10)
        room.tick(room.now + 1, .03)
        self.assertEqual(room.state_ends - room.now, left-1)

    def test_all_series_lengths_ending_in_sweep_split_and_decider(self):
        for rounds in self.cfg.rules["match"]["options"]:
            need = rounds // 2 + 1
            for lost in range(need):
                with self.subTest(rounds=rounds, lost=lost):
                    room, humans, first = self.start(rounds=rounds)
                    room.store = Wallet()
                    initial = room.match_id
                    sequence = ["zombie"]*lost + ["human"]*need
                    for n, side in enumerate(sequence, 1):
                        room.now += 10
                        for p in room.players.values():
                            p.participated = True
                        if side == "human":
                            room._time_up()
                        else:
                            mother = next(q for q in room.players.values() if q.mother)
                            for p in list(room.players.values()):
                                if p.team == HUMAN:
                                    room.infect(p, mother)
                        self.assertEqual((room.state, room.winner), (ENDED, side))
                        room._time_up()
                        room._check_win()
                        self.assertEqual(sum(room.wins.values()), n)
                        self.assertEqual(room.finished, n == len(sequence))
                        if not room.finished:
                            room.tick(room.state_ends, .03)
                            for q in room.players.values():
                                self.assertTrue(q.alive)
                                self.assertFalse(q.hero or q.eliminated or q.can_transform or q.mother)
                                self.assertEqual((q.level, q.shield, q.bonus), (1, 0, 0))
                                self.assertIsNone(q.pending)
                                self.assertIsNone(q.motion)
                            room.tick(room.state_ends, .03)
                    self.assertEqual(len(room.store.transactions), 5 * (len(sequence)+1))
                    self.assertEqual((room.wins["human"], room.wins["zombie"]), (need, lost))
                    for p in room.players.values():
                        report = p.conn.last("result")
                        self.assertEqual(report["played"], len(sequence))
                        self.assertEqual(sum(h["score"] for h in report["history"]), p.score)
                        self.assertEqual(len(report["history"]), len(sequence))
                        self.assertFalse(report["failed"])
                    room.tick(room.state_ends, .03)
                    self.assertNotEqual(initial, room.match_id)
                    self.assertTrue(all(p.score == 0 for p in room.players.values()))

    def test_hero_slots_stay_consumed_after_death_and_receipt_is_not_repeated(self):
        with patch.dict(self.cfg.rules["heroes"]["tiers"]["5"], trigger=2, slots=1):
            room, humans, z = self.start()
            h, waiting, first, second = humans
            room.infect(first, z)
            room.infect(second, z)
            self.assertTrue(h.can_transform and waiting.can_transform)
            self.assertTrue(room.transform(h, "guardian"))
            self.assertFalse(waiting.can_transform)
            h.hp = 1
            room._hurt_hero(h, first)
            room._hurt_hero(h, first)
            self.assertEqual((h.deaths, first.kills, first.score), (1, 1, 20))
            self.assertEqual((room.state, waiting.can_transform), (PLAYING, False))
            self.assertFalse(room.transform(waiting, "dash"))
            room._update_player(h, room.now+50, .1)
            self.assertTrue(h.eliminated and not h.alive)
            self.assertEqual((first.infects, first.level), (0, 1))

    def test_blind_death_respawn_and_knife_spectating_clear_ability(self):
        room, humans, z = self.start()
        z.zclass = "brute"
        self.assertTrue(room.use_ability(z))
        room._damage_zombie(z, humans[0], z.hp*3, False, 0, 0, "rifle")
        self.assertFalse(z.ability_active(room.now, "brute"))
        self.assertIsNone(z.pending)
        self.assertFalse(z.alive or z.eliminated)
        room.tick(z.respawn_at, .03)
        self.assertTrue(z.alive)
        self.assertEqual((z.me(room.now)["ablOn"], z.me(room.now)["abl"]), (0, 3))
        room.infect(humans[1], z)
        room.now += 3.1
        self.assertTrue(room.use_ability(z))
        room._damage_zombie(z, humans[0], z.hp*3, False, 0, 0, "knife", heavy=True)
        self.assertTrue(z.eliminated)
        room.tick(room.now + 6, .5)
        self.assertFalse(z.alive)
        self.assertFalse(z.ability_active(room.now, "brute"))
        self.assertEqual(z.conn.last("me")["teammates"], {str(humans[1].id):round(humans[1].hp)})
        room._time_up()
        room.tick(room.state_ends, .03)
        self.assertTrue(z.alive and not z.eliminated)
        self.assertEqual((z.team, z.level), (HUMAN, 1))

    def test_level_cap_respawn_policy_and_actual_damage_remainders(self):
        # 感染五人后还要留一名射手，使用七人实到的单母体房间。
        room, humans, z = self.start(7)
        initial = z.max_hp
        for h in humans[:5]:
            room.infect(h, z)
        self.assertEqual((z.level, z.infects, z.max_hp), (5, 5, initial + 1200))
        with patch.dict(room.rules["zombieLevels"], keepOnRespawn=False):
            room._spawn_enemy(z)
            self.assertTrue(z.mother)
            self.assertEqual((z.level, z.hp, z.max_hp), (1, initial, initial))
        h = humans[-1]
        z.hp = 199
        room._damage_zombie(z, h, 9000, False, 0, 0, "rifle")
        self.assertEqual((h.score, h.dmg_acc), (5, 199))
        room._time_up()
        room.tick(room.state_ends, .03)
        self.assertEqual(h.dmg_acc, 199)
        room.award_damage(h, 1)
        self.assertEqual((h.score, h.dmg_acc), (6, 0))

    def test_pending_knife_cancels_on_switch_and_infection(self):
        room, humans, z = self.start()
        h = humans[0]
        room.on_switch(h, {"w": "knife"})
        room.now += .5
        self.assertTrue(room.start_knife(h, True, (0, 0, 1)))
        room.on_switch(h, {"w":"pistol"})
        self.assertIsNone(h.pending)
        room.on_switch(h, {"w":"knife"})
        room.now += .4
        self.assertFalse(room.start_knife(h, True, (0, 0, 1)))
        room.now += .6
        self.assertTrue(room.start_knife(h, True, (0, 0, 1)))
        room.infect(h, z)
        self.assertIsNone(h.pending)
        self.assertFalse(room.start_knife(h, True, (0, 0, 1)))

    def test_coop_can_start_with_one_defender_when_configured(self):
        with patch.dict(self.cfg.rules["coop"], minDefenders=1):
            ids = iter(range(1, 100))
            room = Room(self.cfg.maps["warehouse"], self.cfg, lambda: next(ids), mode="coop", code="123456")
            host = Player(room.next_id(), "房主", Conn(), self.cfg)
            room.join(host)
            room.on_start(host, {})
            room.tick(room.state_ends, .03)
            self.assertEqual((room.state, len(room.players), room.hero_limit), (PLAYING, 2, 0))
            self.assertTrue(any(q.team == ZOMBIE for q in room.players.values()))

    def test_equipment_and_permissions_refresh_only_on_next_match(self):
        room, humans, _ = self.start(rounds=3)
        p = humans[0]
        p.loadout = ["yanlong", "pistol", "knife"]
        p.skins = {"yanlong":"yanlong_1"}
        p.owned_heroes.add("overdrive")

        def change():
            p.loadout = ["rifle", "pistol", "knife"]
            p.skins = {}
            p.owned_heroes = {"dash"}
            p.owned_zombies = {"hook"}
            p.zclass = "hook"

        room.refresh_config = change
        room._end_round("human")
        room.tick(room.state_ends, .03)
        self.assertIn("overdrive", p.owned_heroes)
        self.assertEqual(p.weapon, "yanlong")
        room.tick(room.state_ends, .03)
        room._end_round("human")
        room.tick(room.state_ends, .03)
        gear = p.conn.last("gear")
        self.assertEqual((p.weapon, gear["loadout"], gear["skins"]), ("rifle", p.loadout, {}))
        self.assertEqual((gear["ownedHeroes"], gear["ownedZombies"], gear["zc"]), (["dash"], ["hook"], "hook"))
        self.assertNotIn("yanlong", p.ammo)
        self.assertIn("overdrive", gear["heroSources"])

    def test_infinite_reserve_when_already_out_of_ammo(self):
        room, h, _, _ = self.eligible()
        h.ammo[h.weapon] = [0, 0]
        self.assertTrue(room.start_reload(h))
        room._update_player(h, h.reload_end, .03)
        self.assertEqual(h.ammo[h.weapon], [30, 0])


if __name__ == "__main__":
    unittest.main()
