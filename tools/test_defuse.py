"""无网络、无数据库的爆破模式与残血标志回归。运行 python tools/test_defuse.py。"""
import json
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))

from game.bots import BotBrain
from game.config import Config
from game.defuse import DefuseRoom
from game.entity import F_LOW_HP, Player, ZOMBIE
from game.match import reward_preview
from game.server import GameServer


class Client:
    dead = False

    def __init__(self):
        self.latest = {}

    def send(self, text):
        message = json.loads(text)
        self.latest[message["t"]] = message


class DefuseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Config()

    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        random.seed(101)
        self.game = GameServer(self.cfg, bot_fill=0)
        self.room = self.game._select_room({"mode": "defuse", "map": "warehouse"})
        self.red = self.join()
        self.blue = self.join()

    def join(self):
        pid = self.game.new_id()
        p = Player(pid, str(pid), Client(), self.cfg)
        self.room.join(p)
        return p

    def start(self):
        room = self.room
        room.tick(1, 1/30)
        room.tick(room.state_ends, 1/30)
        self.assertEqual((room.state, self.red.side, self.blue.side), ("playing", "red", "blue"))
        self.assertEqual(room.state_ends - room.now, 120)
        return room

    def move_to(self, p, site, dx=0):
        x, y, z = self.room.sites[site]
        p.teleport(x + dx, y, z, 0, self.room.now)

    def hold(self, p, steps, use=True):
        room = self.room
        for _ in range(steps):
            room.handle(p, "m", dict(p=[p.x, p.y, p.z], f=1, r=[0, 0], q=p.spawn_seq, use=use))
            room.tick(room.now + .1, .1)

    def plant(self, site):
        self.move_to(self.red, site)
        self.hold(self.red, 32)
        self.assertEqual(self.room.planted, site)
        self.assertAlmostEqual(self.room.state_ends - self.room.now, 35, delta=.2)

    def kill(self, shooter, target):
        self.room._apply_hit(target, shooter, 1000, False, 0, 0, shooter.weapon)
        self.assertTrue(target.eliminated)
        self.assertTrue(shooter.conn.latest["kill"]["eliminated"])

    def test_map_and_lobbies(self):
        choose = self.game._select_room
        self.assertIsInstance(self.room, DefuseRoom)
        self.assertEqual(self.red.conn.latest["welcome"]["map"]["id"], "bastion")
        for mode in ("tdm", "infection", "coop"):
            with self.assertRaises(ValueError):
                choose(dict(action="create", mode=mode, map="bastion"))
        solo = choose(dict(action="solo", mode="defuse", capacity=5, fill=5))
        self.assertTrue(solo.training)
        self.assertEqual((solo.mode, solo.map.id, solo.bot_fill), ("defuse", "bastion", 5))
        room = choose(dict(action="create", mode="defuse", fill=0))
        self.assertIs(room, choose(dict(action="join", code=room.code.lower())))
        self.assertEqual(room.rounds, 1)
        self.room = room
        host, guest = self.join(), self.join()
        room.handle(guest, "start", {})
        self.assertEqual(room.state, "waiting")
        room.handle(host, "start", {})
        room.tick(room.state_ends, .03)
        self.kill(host, guest)
        room.tick(room.state_ends, .03)
        self.assertEqual((room.state, room.reason, guest.alive), ("waiting", "", True))
        self.assertFalse(room.finished)
        room.handle(host, "start", {})
        self.assertEqual((host.side, guest.side), ("blue", "red"))

    def test_bot_replacement_preserves_life_and_resets_interaction(self):
        self.room = r = self.game._select_room(dict(action="create", mode="defuse", fill=8))
        host = self.join()
        r.handle(host, "start", {})
        r.tick(r.state_ends, .03)
        *others, worker = [p for p in r.players.values() if p.side == "blue"]
        for bot in others:
            self.kill(host, bot)
        worker.hp = 38
        r.planted = r.working_site = "A"
        r.actor, r.started = worker.id, r.now
        guest = self.join()
        self.assertEqual(next(iter(guest.conn.latest)), "welcome")
        self.assertEqual((guest.side, guest.hp, guest.alive), ("blue", 38, True))
        self.assertEqual((r.planted, r.actor), ("A", 0))

    def test_authoritative_input_and_interruptions(self):
        r = self.start()
        self.hold(self.red, 3)
        self.move_to(self.blue, "B")
        self.hold(self.blue, 3)
        self.assertEqual(r.actor, 0)
        self.move_to(self.red, "A")
        self.hold(self.red, 23)
        self.assertEqual((r.actor, r.round_msg()["bomb"]["duration"]), (self.red.id, 3))
        self.hold(self.red, 1, False)
        self.assertEqual(r.actor, 0)
        self.hold(self.red, 13)
        r.tick(r.now + .6, .03)
        self.assertEqual((r.actor, r.planted), (0, ""))
        self.hold(self.red, 5)
        self.move_to(self.red, "A", 3.2)
        self.hold(self.red, 1)
        self.assertEqual(r.actor, 0)
        self.move_to(self.red, "A")
        self.hold(self.red, 10)
        self.red.conn.dead = True
        r.tick(r.now + .03, .03)
        self.assertEqual((r.actor, r.planted), (0, ""))

    def test_defuse_survives_attacker_wipe_and_swaps_sides(self):
        r = self.start()
        self.plant("A")
        self.kill(self.blue, self.red)
        self.move_to(self.blue, "B")
        self.hold(self.blue, 15)
        self.assertEqual((r.actor, r.state), (0, "playing"))
        self.move_to(self.blue, "A")
        self.hold(self.blue, 48)
        self.assertEqual(r.actor, self.blue.id)
        self.assertFalse(self.red.alive)
        self.assertEqual(self.red.conn.latest["me"]["teammates"], {})
        self.hold(self.blue, 4)
        self.assertEqual((r.winner, r.reason), ("blue", "defused"))
        report = r.reports[self.blue.player_id]
        self.assertEqual(report["played"], 1)
        self.assertEqual(report["reward"], reward_preview(r.rules, "tdm", 1, 1, 1, 1))
        r.tick(r.state_ends, .03)
        self.assertEqual((r.state, self.red.side, self.red.alive), ("prep", "blue", True))
        self.assertEqual((r.planted, r.actor, r.reason), ("", 0, ""))

    def test_explosion_beats_late_disarm_after_attackers_leave(self):
        r = self.start()
        self.plant("B")
        r.leave(self.red)
        self.assertEqual(r.state, "playing")
        r.tick(r.state_ends - 4.9, .03)
        self.move_to(self.blue, "B")
        self.hold(self.blue, 50)
        self.assertEqual((r.winner, r.reason), ("red", "exploded"))
        r.tick(r.state_ends, .03)
        self.assertEqual((r.state, r.planted), ("waiting", ""))

    def test_timeout_beats_late_plant(self):
        r = self.start()
        r.tick(r.state_ends - 2.95, .03)
        self.move_to(self.red, "B")
        self.hold(self.red, 31)
        self.assertEqual((r.winner, r.reason), ("blue", "timeout"))

    def test_plant_completed_before_deadline_despite_delayed_tick(self):
        r = self.start()
        self.move_to(self.red, "B")
        self.hold(self.red, 29)
        r.state_ends = r.started + 3.01
        r.tick(r.state_ends + .01, .03)
        self.assertEqual((r.state, r.planted), ("playing", "B"))

    def test_no_respawn_or_score_limit_and_late_spectator(self):
        mate = self.join()
        r = self.start()
        r.scores["red"] = r.limits["scoreLimit"] - 1
        self.kill(self.red, self.blue)
        late = self.join()
        self.assertTrue(late.eliminated)
        r.tick(r.now + 10, .03)
        self.assertFalse(late.alive or self.blue.alive)
        self.assertEqual(self.blue.conn.latest["me"]["teammates"], {str(mate.id): mate.hp})
        self.kill(self.red, mate)
        self.assertEqual((r.winner, r.reason), ("red", "eliminated"))

    def test_attacker_dies_during_plant(self):
        r = self.start()
        self.move_to(self.red, "A")
        self.hold(self.red, 26)
        self.kill(self.blue, self.red)
        self.assertEqual((r.actor, r.winner, r.reason), (0, "blue", "eliminated"))

    def test_bots_navigate_plant_and_disarm(self):
        r = self.start()
        # 一人旁观，另一人用真实人机寻路和操作，避免对枪随机性掩盖任务逻辑。
        for bot, observer in ((self.red, self.blue), (self.blue, self.red)):
            bot.conn, bot.brain = None, BotBrain(bot)
            observer.shield_until = r.now + 60
            for _ in range(30 * 25):
                r.tick(r.now + 1/30, 1/30)
                if r.finished or (bot is self.red and r.planted):
                    break
            self.assertIn(r.planted, ("A", "B"))
            bot.conn, bot.brain = Client(), None
        self.assertEqual((r.winner, r.reason), ("blue", "defused"))

    def test_low_health_only_for_living_zombies(self):
        p = self.blue
        self.assertFalse(p.flags(0) & F_LOW_HP)
        p.team = ZOMBIE
        for p.hp, p.alive, expected in ((501, True, False), (500, True, True), (1, True, True),
                                        (0, True, False), (1, False, False)):
            self.room._send_snapshot(0)
            row = self.red.conn.latest["s"]["p"][-1]
            self.assertEqual((row[0], bool(row[-1] & F_LOW_HP)), (p.id, expected))


if __name__ == "__main__":
    unittest.main()
