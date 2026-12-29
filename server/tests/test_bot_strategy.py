"""验证人机感知、地形和真人动作共用规则。"""
import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from game.bots import BotBrain
from game.config import Config
from game.entity import Player
from game.room import Room, PLAYING
from game.navgrid import JUMP_UP


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Config()

    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        random.seed(14)
        self.room = r = Room(self.cfg.maps["greenhouse"], self.cfg, iter(range(10, 100)).__next__, 0)
        self.bot = p = Player(1, "B01", None, self.cfg)
        self.target = q = Player(2, "B02", None, self.cfg)
        r.players = {p.id:p, q.id:q}
        r.now = 10
        r.state = PLAYING
        p.zclass = "brute"
        p.become_zombie(r.now-5, mother=False)
        p.teleport(0, 0, 16, 0, r.now)
        q.become_human()
        q.teleport(0, 0, 13, 0, r.now)
        p.brain = self.ai = BotBrain(p)
        self.ai.tuning = r.rules["bots"]["normal"]

    def test_forget_behind_cover_and_blind(self):
        r, p, q, ai = self.room, self.bot, self.target, self.ai
        self.assertIs(ai._sense(r, 10), q)
        self.assertEqual(ai.memory, (0, 0, 13))
        q.teleport(0, 0, 9, 0, 10.5)
        self.assertIsNone(ai._sense(r, 10.5))
        self.assertEqual(ai.memory, (0, 0, 13))
        self.assertIsNone(ai._sense(r, 14))
        self.assertIsNone(ai.memory)
        q.teleport(0, 0, 13, 0, 15)
        p.ability_until = 20
        # 近距离目标在盲怒中完全不可见，声音只暴露模糊位置。
        self.assertIsNone(ai._sense(r, 15))
        q.next_fire = 16.5
        self.assertIsNone(ai._sense(r, 16))
        self.assertEqual(ai.memory, (0, 0, 12))
        self.assertIs(ai._sense(r, 20.1), q)

    def test_attack_uses_pending_action_and_cooldown(self):
        p, r, ai = self.bot, self.room, self.ai
        ai._claw(r)
        self.assertEqual(p.pending[0], "claw")
        self.assertAlmostEqual(p.pending[1], r.now+self.cfg.attack["windup"])
        self.assertGreater(p.attack_ready, p.pending[1])
        p.pending = None
        ai._claw(r)
        self.assertIsNone(p.pending)

    def test_hero_closes_distance_and_resolves_a_knife_swing(self):
        r, hero, zombie = self.room, self.target, self.bot
        hero.teleport(3, 0, 16, math.pi/2, r.now)
        zombie.teleport(-3, 0, 16, 0, r.now)
        hero.brain = BotBrain(hero)
        r.start_count = 5
        hero.can_transform = True
        self.assertTrue(r.transform(hero, "guardian"))
        before = zombie.hp
        for _ in range(90):
            r.now += 1/30
            r.path_budget = 2
            hero.brain.update(r, r.now, 1/30)
            self.assertEqual(hero.weapon, "knife")
            if hero.pending:
                self.assertIn(hero.pending[0], ("light", "heavy"))
                self.assertLessEqual(math.dist(hero.eye(), zombie.chest()), 2.75)
            r.advance_action(hero, r.now, 1/30)
            if zombie.hp < before:
                break
        self.assertLess(hero.x, 0)
        self.assertAlmostEqual(before-zombie.hp, self.cfg.rules["knife"]["heavy"]["damage"] * 1.12)

    def test_falcon_bot_approaches_and_opens_with_empowered_light(self):
        r, hero, zombie = self.room, self.target, self.bot
        hero.teleport(3, 0, 16, math.pi/2, r.now)
        zombie.teleport(-3, 0, 16, 0, r.now)
        hero.brain = BotBrain(hero)
        r.start_count = 5
        hero.can_transform = True
        self.assertTrue(r.transform(hero, "falcon"))
        before = zombie.hp
        approached = False
        for _ in range(90):
            r.now += 1/30
            r.path_budget = 2
            r.advance_action(hero, r.now, 1/30)
            hero.brain.update(r, r.now, 1/30)
            approached |= hero.move_input[0] < 0
            if zombie.hp < before:
                break
        self.assertTrue(approached)
        self.assertEqual(hero.blink_count, 1)
        self.assertGreater(hero.ability_until, r.now)
        self.assertAlmostEqual(before-zombie.hp, 408.375)

    def test_align_on_box_corner_even_for_two_millimeter_offset(self):
        p, r, ai = self.bot, self.room, self.ai
        p.teleport(-4.574391, 0.0, 7.251861, 0, r.now)
        ai.stalls = 2
        ai.anchor = True
        r.path_budget = 2
        self.assertTrue(ai._set_goal(r, -8, 0, 6))
        for i in range(15):
            ai._follow(r, r.now+i/30, 1/30, p.speed(r.now))
        self.assertLess(p.x, -5.2)

    def test_repeated_tree_island_jump_collision_avoids_same_node(self):
        p, r, ai = self.bot, self.room, self.ai
        landing = (3.25, 0.74, 3.75, JUMP_UP, False)
        p.teleport(3.91, 0.60, 3.75, 0, r.now)
        for _ in range(2):
            ai.seg = (3.91, 0, 3.75, landing, 2.8)
            ai._abort_jump(r)
            r.now += 0.5
        self.assertGreater(ai.avoid_jump_until, r.now)
        self.assertIn(r.map.nav.nearest_node(*landing[:3]), ai.failed_nodes)
        p.teleport(3.91, 0, 3.75, 0, r.now)
        ai.seg = None
        r.path_budget = 2
        self.assertTrue(ai._set_goal(r, *landing[:3]))
        self.assertTrue(ai.path)
        self.assertNotEqual(ai.path[-1][:3], landing[:3])

    def test_push_has_direction_and_stops_at_cover(self):
        p, r, ai = self.bot, self.room, self.ai
        p.teleport(0, 0, 13, 0, 10)
        self.target.teleport(6, 0, 14, 0, 10)
        ai.on_knockback(8, 10, 0, -8)
        for _ in range(24):
            ai._apply_push(r, 1/30)
        self.assertLess(p.z, 13)
        # 箱体外沿 z=12.2，角色还要留出半径。
        self.assertGreaterEqual(p.z, 12.2+self.cfg.rules["player"]["radius"])
        self.assertEqual(p.x, 0)
        ai.on_knockback(3, 11, 3, 0)
        ai._apply_push(r, 1/30)
        self.assertGreater(p.x, 0)
        self.assertEqual(ai.push_z, 0)

    def test_displaced_bot_descends_before_planning(self):
        p, r, ai = self.bot, self.room, self.ai
        p.teleport(2.52, 0.74, -0.24, 0, 10)
        for i in range(30):
            ai._follow(r, 10+i/30, 1/30, p.speed(10))
        self.assertTrue(p.ground)
        self.assertAlmostEqual(p.y, 0)
        self.assertAlmostEqual(p.x, 2.52)

    def test_corner_requires_support_and_jump_profile_matches_controller(self):
        nav = self.cfg.maps["solstice"].nav
        # 日轮天宫十字桥内角的两端同高，但斜线中段没有支撑。
        a, b = nav.nearest_node(-2.75, 4, -4.75), nav.nearest_node(-5.25, 4, -1.75)
        self.assertEqual((nav.ys[a],nav.ys[b]), (4,4))
        self.assertFalse(nav._walk_line(a, b))
        player = self.cfg.rules["player"]
        self.assertEqual(nav.radius, player["radius"])
        self.assertEqual(nav.step_height, player["stepHeight"])
        speed = player["jumpSpeed"]
        peak = 0
        while speed > 0:
            speed -= player["gravity"]/120
            peak += max(0, speed)/120
        self.assertTrue(math.isclose(nav.jump_height, peak, abs_tol=1e-6))

    def test_new_map_hold_connectivity(self):
        m = self.cfg.maps["greenhouse"]
        nav = m.nav
        goals = [nav.nearest_node(*spot[:3]) for spot in m.holds]
        for n, hold in zip(goals, m.holds):
            self.assertLess(math.dist(nav.pos(n), hold), 0.65)
            reachable = nav.reachable_from(n)
            self.assertTrue(set(goals) <= reachable)
        for spot in m.spawns_human + m.spawns_zombie:
            self.assertIn(nav.nearest_node(*spot[:3]), nav.playable)

