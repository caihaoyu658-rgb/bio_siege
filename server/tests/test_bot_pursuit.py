"""用实际房间的移动、碰撞和挥爪结算验证高低差追击。"""
import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from game.bots import BotBrain
from game.config import Config
from game.entity import Player, ZOMBIE
from game.gamemap import GameMap
from game.navgrid import JUMP_GAP, JUMP_UP
from game.room import PLAYING, Room


class PursuitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Config()

    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())

    def place(self, map_id, start, goal, difficulty="normal"):
        random.seed(14)
        self.room = r = Room(self.cfg.maps[map_id], self.cfg, iter(range(10, 100)).__next__, 0,
                             difficulty=difficulty)
        self.bot = p = Player(1, "追兵", None, self.cfg)
        self.target = q = Player(2, "守卫", None, self.cfg)
        r.players = {p.id: p, q.id: q}
        r.now, r.state = 10, PLAYING
        p.zclass = "brute"
        p.become_zombie(r.now-5, mother=False)
        p.teleport(*start, math.atan2(start[0]-goal[0], start[2]-goal[2]), r.now)
        q.become_human()
        q.teleport(*goal, 0, r.now)
        p.brain = BotBrain(p)
        self.assertTrue(p.brain._visible(r, q, r.now))

    def step(self, budget=1):
        r, p = self.room, self.bot
        dt = 1 / r.rules["tickRate"]
        r.now += dt
        r.path_budget = budget
        r.advance_action(p, r.now, dt)
        r._update_player(p, r.now, dt)
        self.assertGreaterEqual(r.path_budget, 0)
        nav = r.map.nav
        height = nav.crouch_height if p.crouch else nav.height
        self.assertTrue(r.map.box_free(p.x-nav.radius, p.y+.002, p.z-nav.radius,
                                      p.x+nav.radius, p.y+height, p.z+nav.radius))

    def chase(self, seconds):
        heights, jumps = [], set()
        for _ in range(seconds * self.room.rules["tickRate"]):
            self.step()
            heights.append(self.bot.y)
            seg = self.bot.brain.seg
            if seg and seg[3][3] in (JUMP_GAP, JUMP_UP):
                jumps.add(seg[3])
            if self.target.team == ZOMBIE:
                return heights, jumps
        self.fail(f"未能感染目标，最后停在 {self.bot.x, self.bot.y, self.bot.z}")

    def test_detour_to_boxes_and_train_roof(self):
        for key, start, goal in (
            ("cordon", (-5.25, 0, -6.25), (-5.25, 4, -7.75)),
            ("terminus", (3.75, 0, 2.25), (5.25, 3.5, 2.25)),
        ):
            with self.subTest(map=key):
                self.place(key, start, goal)
                self.step()
                pending = self.bot.brain.route_search
                self.assertIsNotNone(pending)
                self.step(budget=0)
                self.assertIs(self.bot.brain.route_search, pending)
                heights, jumps = self.chase(12)
                self.assertGreaterEqual(max(heights), goal[1])
                self.assertGreaterEqual(len(jumps), 3)

    def test_jump_across_without_falling_to_floor(self):
        for key, start, goal in (
            ("cordon", (-.75, 4, -8.75), (3.25, 4, -8.75)),
            ("silo", (.25, 6, 9.75), (.25, 6, 13.25)),
            ("alpine", (-4.25, 5.5, .75), (-.25, 5.5, .75)),
        ):
            with self.subTest(map=key):
                self.place(key, start, goal)
                heights, jumps = self.chase(2)
                self.assertGreaterEqual(min(heights), start[1])
                self.assertTrue(any(wp[3] == JUMP_GAP for wp in jumps))

    def test_isolated_crate_requires_jump_before_hit(self):
        for level in ("easy", "normal", "hard"):
            with self.subTest(level=level):
                self.place("warehouse", (-10.75, 0, -4.25), (-9.05, 2.4, -4.25), level)
                heights, _ = self.chase(2)
                self.assertGreater(heights[-1], 2.4 - self.cfg.attack["heightTolerance"])
                self.assertFalse(self.bot.ground)

    def test_reset_discards_unfinished_search(self):
        self.place("cordon", (-5.25, 0, -6.25), (-5.25, 4, -7.75))
        self.step()
        self.assertIsNotNone(self.bot.brain.route_search)
        self.bot.brain.reset()
        self.assertIsNone(self.bot.brain.route_search)
        self.assertIsNone(self.bot.brain.goal)

    def test_light_push_preserves_route_but_target_can_drop_down(self):
        self.place("cordon", (-5.25, 0, -6.25), (-5.25, 4, -7.75))
        self.step()
        brain = self.bot.brain
        pending = brain.route_search
        self.assertIsNotNone(pending)
        brain.on_knockback(1, self.room.now, 0, 1)
        self.step()
        self.assertGreater(self.bot.z, -6.25)
        self.assertIs(brain.route_search, pending)
        # 目标从桥上掉下来，不能沿旧路线跑向远处的楼梯。
        self.target.teleport(-5.25, 0, -7.75, 0, self.room.now)
        heights, _ = self.chase(2)
        self.assertEqual(max(heights), 0)

    def test_gap_needs_headroom_and_reachable_landing(self):
        # 宽 1 米时两个相邻格心都能站人，但走过中点就会踩空。
        for gap, roof, can_jump in ((1, False, True), (2, False, True), (1, True, False), (4, False, False)):
            with self.subTest(gap=gap, roof=roof):
                boxes = [[-5, 0, -1, -gap/2, 3, 1, 0, 0], [gap/2, 0, -1, 5, 3, 1, 0, 0]]
                if roof:
                    boxes.append([-2, 5, -1, 2, 6, 1, 0, 0])
                m = GameMap(dict(id="gap", name="断口", boxes=boxes,
                                 bounds=dict(min=[-5, 0, -1], max=[5, 8, 1]),
                                 spawns=dict(human=[[-3, 3, 0]], zombie=[])))
                m.configure_navigation(self.cfg.rules["player"])
                nav = m.nav
                a, b = nav.nearest_node(-3, 3, .25), nav.nearest_node(3, 3, .25)
                self.assertEqual(b in nav.playable, can_jump)
                if can_jump:
                    path = nav.find_path(a, b)
                    self.assertIn(JUMP_GAP, [wp[3] for wp in nav.waypoints(path)])
