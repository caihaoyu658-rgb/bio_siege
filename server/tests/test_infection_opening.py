"""经典感染开局与复活规则，使用内存房间和真实地图。"""
import json
from itertools import count
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from game.config import Config
from game.entity import HUMAN, ZOMBIE, Player
from game.room import PLAYING, Room


class Connection:
    def __init__(self):
        self.infections = []

    def send(self, data):
        event = json.loads(data)
        if event["t"] == "infect":
            self.infections.append(event)


class InfectionOpeningTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Config()

    def start(self, players, fill=0):
        # 不限制房间上限，验证分配依据是准备结束时在场的真人和人机总数。
        room = Room(self.cfg.maps["warehouse"], self.cfg, count(1).__next__, bot_fill=fill)
        for _ in range(players):
            room.join(Player(room.next_id(), "队员", Connection(), self.cfg))
        room._start_prep()
        room._start_playing()
        self.assertEqual(room.state, PLAYING)
        return room

    def test_roles_opening_events_and_no_unearned_bonuses(self):
        for size, mothers, ordinary in [(6, 1, 1), (8, 1, 2), (5, 1, 0), (7, 1, 0),
                                        (9, 1, 0), (12, 2, 0), (16, 2, 0)]:
            with self.subTest(size=size):
                room = self.start(size)
                infected = {p.id: p.mother for p in room.players.values() if p.team == ZOMBIE}
                self.assertEqual(sum(infected.values()), mothers)
                self.assertEqual(len(infected), mothers + ordinary)
                self.assertEqual(sum(p.team == HUMAN for p in room.players.values()), size - mothers - ordinary)
                for p in room.players.values():
                    self.assertEqual((p.infects, p.score, p.bonus, p.level), (0, 0, 0, 1))
                    if p.team == ZOMBIE:
                        hp = self.cfg.zombies[p.zclass]["hp"]
                        if p.mother:
                            scale_count = size if size in (6, 8) else size - mothers
                            hp = hp * self.cfg.mother["hpMul"] + scale_count * self.cfg.mother["hpPerHuman"]
                        self.assertEqual((p.hp, p.max_hp), (hp, hp))
                    events = p.conn.infections
                    self.assertTrue(all(e["by"] == 0 and isinstance(e["mother"], bool) for e in events))
                    self.assertCountEqual([(e["victim"], e["mother"]) for e in events], infected.items())

    def test_bots_count_towards_opening_roster(self):
        for size, humans in [(6, 4), (8, 5)]:
            with self.subTest(size=size):
                room = self.start(1, fill=size)
                self.assertEqual(len(room.players), size)
                self.assertEqual(sum(p.mother for p in room.players.values()), 1)
                self.assertEqual(sum(p.team == HUMAN for p in room.players.values()), humans)

    def test_room_limits_and_opening_across_rounds(self):
        room = Room(self.cfg.maps["warehouse"], self.cfg, count(1).__next__, bot_fill=0,
                    code="ABC123", capacity=12, rounds=3)
        players = [Player(room.next_id(), "队友", Connection(), self.cfg) for _ in range(8)]
        for p in players:
            room.join(p)
        host = players[0]
        room.handle(host, "roomSettings", {"capacity": 6, "fill": 6})
        self.assertEqual((room.capacity, room.bot_fill), (12, 0))
        room.handle(host, "roomSettings", {"initialZombies": 1})
        room.on_start(host, {})
        for n in (1, 2):
            room.tick(room.state_ends, 1/30)
            self.assertEqual((room.state, room.round_no), (PLAYING, n))
            self.assertEqual(sum(p.team == ZOMBIE for p in players), 1)
            self.assertEqual(sum(p.mother for p in players), 1)
            self.assertEqual(room._mother_hp_count, 8)
            room._end_round("human")
            room.tick(room.state_ends, 1/30)
        self.assertEqual(room.state, "waiting")
        room.handle(host, "roomSettings", {"fill": 12, "initialZombies": 4})
        self.assertEqual(room.room_info()["openingZombies"], 4)
        room.on_start(host, {})
        room.tick(room.state_ends, 1/30)
        self.assertEqual(sum(p.team == ZOMBIE for p in room.players.values()), 4)
        self.assertEqual(sum(p.mother for p in room.players.values()), 2)
        self.assertEqual(room._mother_hp_count, 8)

    def rifle_respawn(self, room, shooter, victim):
        room._damage_zombie(victim, shooter, victim.hp, False, 0, 0, "rifle")
        self.assertFalse(victim.alive)
        self.assertFalse(victim.eliminated)
        room.tick(room.now + room.rules["zombieRespawn"], .03)
        self.assertTrue(victim.alive)
        self.assertEqual(victim.hp, victim.max_hp)

    def test_mother_keeps_hp_and_level_as_infection_spreads(self):
        for size in (6, 8):
            with self.subTest(size=size):
                room = self.start(size)
                mother = next(p for p in room.players.values() if p.mother)
                ordinary = next(p for p in room.players.values() if p.team == ZOMBIE and not p.mother)
                shooter, first, second, *_ = [p for p in room.players.values() if p.team == HUMAN]
                initial = mother.max_hp
                self.assertGreater(initial, self.cfg.zombies[mother.zclass]["hp"])
                self.rifle_respawn(room, shooter, mother)
                self.assertTrue(mother.mother)
                self.assertEqual(mother.max_hp, initial)
                room.infect(first, mother)
                grown = mother.max_hp
                self.assertGreater(grown, initial)
                room.infect(second, ordinary)
                for _ in range(2):
                    self.rifle_respawn(room, shooter, mother)
                    self.assertTrue(mother.mother)
                    self.assertEqual((mother.level, mother.max_hp), (2, grown))
                self.rifle_respawn(room, shooter, ordinary)
                self.assertFalse(ordinary.mother)
                self.assertEqual(ordinary.level, 2)
                with patch.dict(room.rules["zombieLevels"], keepOnRespawn=False):
                    self.rifle_respawn(room, shooter, mother)
                    self.assertTrue(mother.mother)
                    self.assertEqual((mother.level, mother.max_hp), (1, initial))

    def test_replacing_a_dead_mother_preserves_respawn_hp(self):
        room = self.start(6)
        room.bot_fill = 6
        mother = next(p for p in room.players.values() if p.mother)
        shooter, victim, *_ = [p for p in room.players.values() if p.team == HUMAN]
        room.infect(victim, mother)
        expected_hp = mother.max_hp
        room._damage_zombie(mother, shooter, mother.hp, False, 0, 0, "rifle")
        room.leave(mother)  # 先由人机接替死亡席位。
        guest = Player(room.next_id(), "新队员", Connection(), self.cfg)
        guest.zclass = "hunter"
        room.join(guest)
        self.assertFalse(guest.alive)
        room.tick(guest.respawn_at, .03)
        self.assertTrue(guest.alive and guest.mother)
        self.assertEqual((guest.hp, guest.max_hp), (expected_hp, expected_hp))

    def test_knife_finishes_mother_for_the_rest_of_the_round(self):
        room = self.start(6)
        mother = next(p for p in room.players.values() if p.mother)
        shooter = next(p for p in room.players.values() if p.team == HUMAN)
        room._damage_zombie(mother, shooter, mother.hp, False, 0, 0, "knife", heavy=True)
        room.tick(room.now + room.rules["zombieRespawn"] + 1, .03)
        self.assertTrue(mother.eliminated)
        self.assertFalse(mother.alive)
        self.assertEqual(room.state, PLAYING)  # 还有普通感染体。
        room._start_prep()
        self.assertFalse(mother.eliminated or mother.mother)
        self.assertEqual((mother.team, mother.hp), (HUMAN, self.cfg.rules["human"]["hp"]))


if __name__ == "__main__":
    unittest.main()
