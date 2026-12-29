"""按房间的真实帧顺序检查人机切枪、换弹和近战命中。"""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from game.bots import BotBrain
from game.config import Config
from game.entity import Player
from game.room import PLAYING, Room


class CloseCombatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Config()

    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        random.seed(14)
        self.room = r = Room(self.cfg.maps["greenhouse"], self.cfg, iter(range(10, 100)).__next__, 0)
        self.bot = p = Player(1, "守卫", None, self.cfg)
        self.zombie = z = Player(2, "感染者", None, self.cfg)
        r.players = {p.id: p, z.id: z}
        r.state, r.now = PLAYING, 10
        p.become_human()
        p.teleport(0, 0, 16, 0, r.now)
        z.become_zombie(r.now - 5, False)
        z.teleport(0, 0, 15, 0, r.now)
        p.brain = BotBrain(p)
        # 固定射击位置，避免用撤退后的距离测量贴脸出手。
        p.brain.hold = (0, 0, 16)
        p.brain.need_path = False
        p.brain.next_flee = p.brain.next_escape = r.now + 10
        self.weapons = [p.weapon]

    def frames(self, count):
        r, p = self.room, self.bot
        dt = 1 / r.rules["tickRate"]
        for _ in range(count):
            r.now += dt
            r.path_budget = 2
            r.advance_action(p, r.now, dt)
            r._update_player(p, r.now, dt)
            if p.weapon != self.weapons[-1]:
                self.weapons.append(p.weapon)

    def test_loaded_sidearm_interrupts_partial_reload_and_fires(self):
        p, z = self.bot, self.zombie
        p.ammo["rifle"][0] = 2
        self.assertTrue(self.room.start_reload(p))
        self.frames(22)
        self.assertEqual(self.weapons, ["rifle", "pistol"])
        self.assertLess(z.hp, z.max_hp)

    def test_almost_finished_reload_is_faster_than_switching(self):
        r, p, z = self.room, self.bot, self.zombie
        p.ammo["rifle"][0] = 0
        self.assertTrue(r.start_reload(p))
        r.now = p.reload_end - 0.15
        self.frames(20)
        self.assertEqual(self.weapons, ["rifle"])
        self.assertLess(z.hp, z.max_hp)

    def test_brief_repeated_occlusion_does_not_restart_reaction(self):
        p, z = self.bot, self.zombie
        p.ammo["rifle"][0] = 0
        for _ in range(5):
            z.teleport(0, 0, 13.2, 0, self.room.now)
            self.frames(8)
            z.teleport(0, 0, 9, 0, self.room.now)
            ammo = p.ammo["pistol"][0]
            self.frames(1)
            self.assertEqual(p.ammo["pistol"][0], ammo)
        self.assertEqual(self.weapons, ["rifle", "pistol"])
        self.assertLess(z.hp, z.max_hp)

    def test_interrupted_reload_with_rounds_returns_to_gun_after_swing(self):
        p = self.bot
        p.ammo["rifle"][0] = 8
        p.ammo["pistol"][0] = 0
        self.assertTrue(self.room.start_reload(p))
        self.frames(15)
        self.assertLess(self.zombie.hp, self.zombie.max_hp)
        self.frames(25)
        self.assertEqual(self.weapons, ["rifle", "knife", "rifle"])
        self.assertLess(p.ammo["rifle"][0], 8)

    def test_empty_guns_in_melee_range_strike_before_retreat(self):
        p, z = self.bot, self.zombie
        p.ammo["rifle"][0] = p.ammo["pistol"][0] = 0
        p.brain.next_flee = p.brain.next_escape = 0
        z.teleport(0, 0, 14, 0, self.room.now)
        self.frames(22)
        self.assertEqual(self.weapons, ["rifle", "knife"])
        self.assertLess(z.hp, z.max_hp)

    def test_disappearing_target_does_not_cancel_swing(self):
        p, z = self.bot, self.zombie
        p.ammo["rifle"][0] = p.ammo["pistol"][0] = 0
        z.teleport(0, 0, 13.6, 0, self.room.now)
        self.frames(13)
        self.assertIsNotNone(p.pending)
        self.assertEqual(p.pending[0], "heavy")
        # 在攻击前摇中短暂离开视野，随后再次进入伤害范围。
        z.teleport(0, 0, 9, 0, self.room.now)
        self.frames(3)
        z.teleport(0, 0, 13.6, 0, self.room.now)
        self.frames(10)
        self.assertEqual(self.weapons, ["rifle", "knife"])
        self.assertLess(z.hp, z.max_hp)

    def test_knife_edge_movement_then_disengagement(self):
        p, z = self.bot, self.zombie
        p.ammo["rifle"][0] = p.ammo["pistol"][0] = 0
        for _ in range(4):
            for position in (13.6, 13.2):
                z.teleport(0, 0, position, 0, self.room.now)
                self.frames(4)
        self.assertEqual(self.weapons, ["rifle", "knife"])
        z.alive = False
        self.frames(25)
        self.assertEqual(self.weapons, ["rifle", "knife", "rifle"])
        self.assertGreater(p.reload_end, self.room.now)

    def test_beyond_knife_range_reloads_then_shoots(self):
        p, z = self.bot, self.zombie
        p.ammo["rifle"][0] = p.ammo["pistol"][0] = 0
        z.teleport(0, 0, 13.2, 0, self.room.now)
        self.frames(78)
        self.assertEqual(self.weapons, ["rifle"])
        self.assertGreater(p.ammo["rifle"][0], 0)
        self.assertLess(z.hp, z.max_hp)

    def test_safe_reload_finishes_once_without_visible_target(self):
        p = self.bot
        self.zombie.alive = False
        p.ammo["rifle"][0] = 0
        self.frames(78)
        self.assertEqual(p.reload_end, 0)
        self.assertEqual(p.ammo["rifle"][0], self.cfg.weapons["rifle"]["mag"])
