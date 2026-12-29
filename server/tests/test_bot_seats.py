"""私房逐席添加人机。使用实际消息处理、出生与 AI 更新，不连接正式服。"""
import json
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from game.config import Config
from game.entity import HUMAN, Player
from game.server import GameServer


class Client:
    def __init__(self):
        self.messages = []

    def send(self, text):
        self.messages.append(json.loads(text))

    def latest(self, kind):
        return next(m for m in reversed(self.messages) if m["t"] == kind)


class BotSeats(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Config()

    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        random.seed(812)
        self.game = GameServer(self.cfg)
        self.game.new_id()  # 确保玩家 ID 和席位号不同

    def create(self, mode="infection", capacity=8, fill=0, difficulty="normal"):
        self.room = self.game._select_room(dict(action="create", mode=mode, map="warehouse",
                                                capacity=capacity, fill=fill, rounds=1, difficulty=difficulty))
        self.host = self.join()
        return self.room

    def join(self):
        p = Player(self.game.new_id(), "玩家", Client(), self.cfg)
        self.room.join(p)
        return p

    def seats(self):
        return self.room.room_info()["seats"]

    def command(self, kind="botSeat", **data):
        self.room.handle(self.host, kind, {"t": kind, **data})

    def test_targeted_updates_are_broadcast_and_check_previous(self):
        r = self.create(capacity=6)
        guest = self.join()
        self.assertEqual(guest.conn.latest("welcome")["room"]["seats"], [self.host.id, guest.id] + [None]*4)
        self.command(seat=6, difficulty="easy", previous=None)
        self.command(seat=4, difficulty="normal")
        self.command(seat=6, difficulty="hard", previous="easy")
        expected = [self.host.id, guest.id, None, "normal", None, "hard"]
        for player in (self.host, guest):
            self.assertEqual(player.conn.latest("room")["seats"], expected)
        self.command(seat=6, difficulty=None, previous="easy")  # 另一操作已经修改该席位
        self.command(seat=4, difficulty="easy", previous=None)
        self.assertEqual(self.seats(), expected)
        self.command(seat=4, difficulty=None, previous="normal")
        self.assertEqual(self.seats(), [self.host.id, guest.id, None, None, None, "hard"])
        self.assertEqual(r.real_count(), 2)

    def test_manual_bot_count_drives_the_opening_preview(self):
        r = self.create(capacity=6)
        self.command("roomSettings", initialZombies=3)
        for n, count in ((6, 1), (5, 2), (4, 3)):
            self.command(seat=n, difficulty="hard")
            self.assertEqual(self.host.conn.latest("room")["openingZombies"], count)
        self.command(seat=5, difficulty=None)
        self.assertEqual(self.host.conn.latest("room")["openingZombies"], 2)
        self.command("start")
        r.tick(r.state_ends, 1/30)
        self.assertEqual(len(r.players), 3)
        self.assertEqual(sum(p.team == HUMAN for p in r.players.values()), 1)

    def test_host_only_and_invalid_commands_leave_every_seat_unchanged(self):
        r = self.create(capacity=6)
        guest = self.join()
        self.command(seat=5, difficulty="easy")
        expected = self.seats().copy()
        r.handle(guest, "botSeat", {"seat": 4, "difficulty": "hard"})
        self.assertEqual(self.seats(), expected)
        cases = [{"seat": s, "difficulty": "hard"} for s in (0, 7, -1, "3", 3.0, None, True, [], {}, guest.seat)]
        cases.extend({"seat": 5, "difficulty": d} for d in ("", "unknown", 1, False, [], {}))
        cases.extend([{"seat": 5}, {"difficulty": "hard"}, {"seat": guest.seat, "difficulty": None},
                      {"seat": 5, "difficulty": None, "previous": []}])
        for payload in cases:
            with self.subTest(payload=payload):
                self.command(**payload)
                self.assertEqual(self.seats(), expected)
        r.leave(self.host)
        self.assertEqual(r.host, guest.id)
        r.handle(guest, "botSeat", {"seat": 5, "difficulty": "hard", "previous": "easy"})
        self.assertEqual(self.seats()[4], "hard")

    def test_humans_fill_empty_seats_before_replacing_a_manual_bot(self):
        self.create(capacity=6)
        self.command(seat=2, difficulty="hard")
        others = [self.join() for _ in range(4)]
        self.assertEqual({p.seat for p in others}, {3, 4, 5, 6})
        self.assertEqual(self.seats()[1], "hard")
        last = self.join()
        self.assertEqual(last.seat, 2)
        self.command(seat=2, difficulty=None, previous="hard")
        self.assertEqual(self.seats()[1], last.id)
        self.assertCountEqual(self.seats(), [self.host.id, last.id, *(p.id for p in others)])
        self.room.leave(last)
        self.assertEqual(self.seats()[1], "hard")

    def test_fill_and_clear_keep_existing_difficulties_and_players(self):
        self.create(capacity=6, difficulty="easy")
        guest = self.join()
        self.command(seat=5, difficulty="hard")
        self.command("roomSettings", fill=6)
        self.assertEqual(self.seats(), [self.host.id, guest.id, "easy", "easy", "hard", "easy"])
        self.command("roomSettings", capacity=8)
        self.assertEqual(self.seats(), [self.host.id, guest.id, "easy", "easy", "hard", "easy", "easy", "easy"])
        self.command("roomSettings", fill=0)
        self.assertEqual(self.seats(), [self.host.id, guest.id] + [None]*6)
        self.command("roomSettings", fill=4)
        self.assertEqual(self.seats().count("easy"), 2)

    def test_shrinking_moves_only_out_of_bounds_humans_and_removes_overflow_bots(self):
        self.create()
        for n in range(2, 7):
            self.command(seat=n, difficulty="hard")
        guest = self.join()
        self.assertGreater(guest.seat, 6)
        free = 8 if guest.seat == 7 else 7
        self.command(seat=free, difficulty="easy")
        self.command(seat=3, difficulty=None)
        self.command("roomSettings", capacity=6)
        self.assertEqual(guest.seat, 3)
        self.assertEqual(self.seats(), [self.host.id, "hard", guest.id, "hard", "hard", "hard"])

    def test_mixed_difficulties_reach_the_ai_and_survive_the_match(self):
        for mode in ("infection", "tdm", "defuse", "coop"):
            with self.subTest(mode=mode):
                r = self.create(mode)
                self.command("roomSettings", fill=0)  # 合作守卫默认有友方补位
                levels = {2: "hard", 4: "easy", 5: "normal"}
                for n, level in levels.items():
                    self.command(seat=n, difficulty=level)
                expected = self.seats().copy()
                self.command("start")
                self.assertEqual(r.state, "prep")
                self.command(seat=2, difficulty=None)
                r.tick(r.state_ends, 1/30)
                self.assertEqual(r.state, "playing")
                self.command(seat=4, difficulty="hard")
                bots = [p for p in r.players.values() if p.is_bot and (not r.coop or p.team == HUMAN)]
                self.assertEqual(len(bots), 3)
                self.assertEqual({p.seat: p.bot_difficulty for p in bots}, levels)
                for p in bots:
                    self.assertEqual(p.brain.tuning, r.rules["bots"][levels[p.seat]])
                r._end_round("human" if mode in ("infection", "coop") else "blue")
                r.tick(r.state_ends, 1/30)
                self.assertEqual(r.state, "waiting")
                self.assertEqual(self.seats(), expected)

    def test_old_full_room_still_uses_room_difficulty(self):
        r = self.create(mode="tdm", capacity=5, fill=5, difficulty="hard")
        self.assertEqual(self.seats(), [self.host.id] + ["hard"]*4)
        self.command("start")
        r.tick(r.state_ends, 1/30)
        self.assertEqual(len(r.players), 5)
        for bot in r.players.values():
            if bot.is_bot:
                self.assertEqual(bot.brain.tuning, r.rules["bots"]["hard"])


if __name__ == "__main__":
    unittest.main()
