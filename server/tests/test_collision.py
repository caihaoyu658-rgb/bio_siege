"""仓库空地上的人物碰撞，覆盖客户端上报的位置和机器人路径。"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from game.bots import BotBrain  # noqa: E402
from game.config import Config  # noqa: E402
from game.entity import F_GROUND, Player  # noqa: E402
from game.navgrid import WALK  # noqa: E402
from game.room import PLAYING, PREP, Room  # noqa: E402

CFG = Config()
BODY = CFG.rules["player"]
DIAMETER = 2 * BODY["radius"]


class NullConn:
    def send(self, text: str) -> None:
        pass


class CollisionTest(unittest.TestCase):
    def setUp(self) -> None:
        ids = iter(range(1, 100))
        self.room = Room(CFG.maps["warehouse"], CFG, lambda: next(ids), bot_fill=0)
        self.room.state = PLAYING
        self.me = Player(self.room.next_id(), "移动者", NullConn(), CFG)
        self.other = Player(self.room.next_id(), "阻挡者", NullConn(), CFG)
        for p, x in [(self.me, -1), (self.other, 0)]:
            self.room.players[p.id] = p
            p.teleport(x, 0, 12, 0, self.room.now)

    def move(self, x: float, y: float = 0, z: float = 12) -> None:
        # 两米的跨步在移动额度内，能区分碰撞和超速拉回。
        self.room.now += 0.5
        self.room.on_move(self.me, {"q": self.me.spawn_seq, "p": [x, y, z],
                                    "r": [0, 0], "f": F_GROUND})

    def test_cannot_cross_teammate_or_enemy_in_one_packet(self) -> None:
        for state, enemy in [(PREP, False), (PLAYING, False), (PLAYING, True)]:
            with self.subTest(state=state, enemy=enemy):
                self.room.state = state
                if enemy:
                    self.other.become_zombie(self.room.now, mother=True)
                self.move(1)
                self.assertAlmostEqual(self.me.x, -DIAMETER, delta=0.01)
                self.assertEqual(self.other.x, 0)
                self.move(-1)
                self.assertAlmostEqual(self.me.x, -1)

    def test_dead_and_eliminated_bodies_do_not_block(self) -> None:
        self.other.become_zombie(self.room.now, mother=False)
        self.other.alive = False
        self.move(1)
        self.assertAlmostEqual(self.me.x, 1)
        self.other.eliminated = True
        self.move(-1)
        self.assertAlmostEqual(self.me.x, -1)

    def test_separate_floors_and_landing_on_heads(self) -> None:
        for crouch, height in [(False, BODY["height"]), (True, BODY["crouchHeight"])]:
            with self.subTest(crouch=crouch):
                self.other.crouch = crouch
                self.me.teleport(-1, height + 0.2, 12, 0, self.room.now)
                self.move(1, height + 0.2)
                self.assertAlmostEqual(self.me.x, 1)
                self.me.teleport(0, height + 0.2, 12, 0, self.room.now)
                self.move(0, 0)
                self.assertAlmostEqual(self.me.y, height, delta=0.01)
                self.move(1, height)
                self.assertAlmostEqual(self.me.x, 1)

    def test_cannot_stand_up_into_another_player(self) -> None:
        self.me.teleport(0, 0, 12, 0, self.room.now)
        self.me.crouch = True
        self.other.y = BODY["crouchHeight"]
        self.move(0)
        self.assertTrue(self.me.crouch)
        self.other.x = 1
        self.move(0)
        self.assertFalse(self.me.crouch)

    def test_overlapping_spawns_can_separate(self) -> None:
        self.me.teleport(0, 0, 12, 0, self.room.now)
        self.move(-1)
        self.assertAlmostEqual(self.me.x, -1)
        self.assertEqual(self.other.x, 0)

    def test_busy_infected_spawns_use_free_space(self) -> None:
        room = self.room
        for spawn in room.map.spawns_zombie:
            bot = Player(room.next_id(), "占位", None, CFG)
            bot.become_zombie(room.now, mother=False)
            room._place(bot, spawn)
            room.players[bot.id] = bot
        room._spawn_enemy(self.me)
        for q in room.players.values():
            if q is not self.me:
                self.assertGreaterEqual(math.hypot(q.x - self.me.x, q.z - self.me.z), DIAMETER)

    def test_diagonal_descent_near_head_cannot_clip_inside(self) -> None:
        self.me.teleport(-1, BODY["height"] + 0.3, 12, 0, self.room.now)
        x, y, _ = self.room.clip_move(self.me, 0, BODY["height"] - 0.701, 12, False)
        self.assertAlmostEqual(x, -DIAMETER, places=5)
        self.assertAlmostEqual(y, BODY["height"], delta=0.001)

    def test_collision_corrects_stale_packets_but_does_not_block_jump(self) -> None:
        seq = self.me.spawn_seq
        self.room.now += 0.5
        self.room.on_move(self.me, {"q": seq, "p": [-0.5, 0.6, 12], "r": [0, 0], "f": 0})
        self.assertAlmostEqual(self.me.x, -DIAMETER)
        self.assertAlmostEqual(self.me.y, 0.6)
        self.assertFalse(self.me.ground)
        self.assertNotEqual(self.me.spawn_seq, seq)
        self.room.on_move(self.me, {"q": seq, "p": [-1, 0, 12], "r": [0, 0], "f": F_GROUND})
        self.assertAlmostEqual(self.me.x, -DIAMETER)

    def test_bot_and_player_block_each_other(self) -> None:
        bot = self.other
        bot.conn = None
        bot.brain = BotBrain(bot)
        self.move(1)
        self.assertAlmostEqual(self.me.x, -DIAMETER, delta=0.01)
        bot.brain.path = [(-1.5, 0, 12, WALK, False)]
        for _ in range(10):
            self.room.now += 1 / 30
            bot.brain._follow(self.room, self.room.now, 1 / 30, 5.0)
            distance = math.hypot(bot.x - self.me.x, bot.z - self.me.z)
            self.assertGreaterEqual(distance, DIAMETER - 0.01)
