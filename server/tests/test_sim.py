"""不开网络、不开浏览器，直接在内存里把整局游戏快进跑一遍。

    python -m unittest discover -s server/tests -v

做法：造一个"假连接"（只把收到的消息存起来），把它当成真人放进房间，
然后循环调用 room.tick() 模拟时间流逝。机器人会自己打完整局。
"""
from __future__ import annotations

import json
import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from game.config import Config  # noqa: E402
from game.entity import HUMAN, ZOMBIE, Player  # noqa: E402
from game.geometry import ray_aabb, ray_cylinder_y, ray_sphere  # noqa: E402
from game.room import ENDED, PLAYING, PREP, Room  # noqa: E402

CFG = Config()


class FakeConn:
    def __init__(self) -> None:
        self.msgs: list[dict] = []

    def send(self, text: str) -> None:
        self.msgs.append(json.loads(text))

    def of(self, kind: str) -> list[dict]:
        return [m for m in self.msgs if m["t"] == kind]


def make_room(map_id: str = "warehouse", bots: int = 8) -> tuple[Room, Player, FakeConn]:
    counter = iter(range(1, 10000))
    room = Room(CFG.maps[map_id], CFG, lambda: next(counter), bots)
    conn = FakeConn()
    me = Player(next(counter), "测试员", conn, CFG)
    room.join(me)
    return room, me, conn


def run(room: Room, seconds: float, start: float = 0.0, until=None) -> float:
    dt = 1.0 / 30.0
    t = start
    end = start + seconds
    while t < end:
        t += dt
        room.tick(t, dt)
        if until is not None and until():
            break
    return t


class GeometryTest(unittest.TestCase):
    def test_ray_aabb(self) -> None:
        self.assertAlmostEqual(ray_aabb(0, 0, 0, 1, 0, 0, 2, -1, -1, 3, 1, 1), 2.0)
        self.assertIsNone(ray_aabb(0, 0, 0, -1, 0, 0, 2, -1, -1, 3, 1, 1))
        self.assertIsNone(ray_aabb(0, 5, 0, 1, 0, 0, 2, -1, -1, 3, 1, 1))
        self.assertEqual(ray_aabb(2.5, 0, 0, 1, 0, 0, 2, -1, -1, 3, 1, 1), 0.0)   # 起点在盒子里

    def test_ray_sphere(self) -> None:
        self.assertAlmostEqual(ray_sphere((0, 0, 0), (0, 0, -1), (0, 0, -5), 1.0), 4.0)
        self.assertIsNone(ray_sphere((0, 0, 0), (0, 0, 1), (0, 0, -5), 1.0))
        self.assertIsNone(ray_sphere((0, 2, 0), (0, 0, -1), (0, 0, -5), 1.0))

    def test_ray_cylinder(self) -> None:
        self.assertAlmostEqual(ray_cylinder_y((0, 1, 0), (1, 0, 0), 5, 0, 0.5, 0, 2), 4.5)
        self.assertIsNone(ray_cylinder_y((0, 3, 0), (1, 0, 0), 5, 0, 0.5, 0, 2))        # 从头顶飞过
        self.assertAlmostEqual(ray_cylinder_y((5, 6, 0), (0, -1, 0), 5, 0, 0.5, 0, 2), 4.0)   # 从正上方打下来


class MapTest(unittest.TestCase):
    def test_all_maps_walkable(self) -> None:
        for gmap in CFG.maps.values():
            nav = gmap.nav
            start = nav.nearest_node(*gmap.spawns_zombie[0][:3])
            reach = nav.reachable_from(start)
            for hold in gmap.holds:
                n = nav.nearest_node(*hold)
                self.assertIn(n, reach, f"{gmap.name} 的防守点 {hold} 走不到")
                self.assertLess(abs(nav.ys[n] - hold[1]), 0.3)
            for sp in gmap.spawns_human + gmap.spawns_zombie:
                self.assertTrue(gmap.box_free(sp[0] - 0.35, sp[1] + 0.05, sp[2] - 0.35,
                                              sp[0] + 0.35, sp[1] + 1.8, sp[2] + 0.35), f"出生点 {sp} 卡墙")

    def test_wall_blocks_bullets(self) -> None:
        gmap = CFG.maps["warehouse"]
        # 从仓库中间往东打，最远只能打到东墙（x=24）
        d = gmap.raycast((10.0, 6.0, 5.0), (1.0, 0.0, 0.0), 200.0)
        self.assertAlmostEqual(d, 14.0, places=3)


class RoundTest(unittest.TestCase):
    def setUp(self) -> None:
        random.seed(7)

    def test_bots_fill_and_round_starts(self) -> None:
        room, me, conn = make_room(bots=8)
        run(room, 0.2)
        self.assertEqual(len(room.players), 8)           # 1 个真人 + 7 个机器人
        self.assertEqual(room.state, PREP)
        self.assertTrue(conn.of("welcome"))
        t = run(room, CFG.rules["prepTime"] + 0.5, 0.2)
        self.assertEqual(room.state, PLAYING)
        zombies = [p for p in room.players.values() if p.team == ZOMBIE]
        self.assertEqual(len(zombies), 3)
        self.assertEqual(sum(p.mother for p in zombies), 1)
        mother = next(p for p in zombies if p.mother)
        self.assertGreater(mother.max_hp, CFG.zombies[mother.zclass]["hp"])
        self.assertGreater(t, 0)

    def test_full_rounds_run_without_errors(self) -> None:
        """让机器人自己打三局，中间不能抛异常，每局都要正常结束。"""
        room, me, conn = make_room(bots=10)
        t = 0.0
        winners = []
        for _ in range(3):
            t = run(room, 400, t, until=lambda: room.state == ENDED)
            self.assertEqual(room.state, ENDED)
            winners.append(room.winner)
            t = run(room, 60, t, until=lambda: room.state == PREP)
        self.assertEqual(len(winners), 3)
        self.assertTrue(all(w in ("human", "zombie") for w in winners))
        infections = [m for m in conn.of("infect") if m["by"]]
        shots = conn.of("shot")
        self.assertTrue(shots, "机器人一枪没开")
        self.assertTrue(infections, "三局下来没有任何人被感染，丧尸机器人大概没在追人")

    def test_shooting_damages_and_kills(self) -> None:
        room, me, conn = make_room(bots=2)
        t = run(room, CFG.rules["prepTime"] + 0.5)
        bot = next(p for p in room.players.values() if p.is_bot)
        # 摆好位置：我是人类，机器人是丧尸，站在我正前方 6 米
        if me.team == ZOMBIE:
            me.become_human()
            bot.become_zombie(t, mother=True)
        bot.brain = None
        me.teleport(0.0, 0.0, 12.0, 0.0, t)
        bot.teleport(0.0, 0.0, 6.0, 0.0, t)
        room.state = PLAYING
        room.state_ends = t + 999
        me.loadout = CFG.loadout(["sniper"])
        me.become_human()
        hp0 = bot.hp
        conn.msgs.clear()
        # 瞄胸口
        ok = room.shoot(me, me.eye(), [(0.0, -0.08, -1.0)], t)
        self.assertTrue(ok)
        self.assertLess(bot.hp, hp0)
        hit = conn.of("hit")[0]
        self.assertFalse(hit["head"])
        self.assertEqual(hit["dmg"], CFG.weapons["sniper"]["damage"])
        # 射速限制：马上再开一枪应该被拒绝
        self.assertFalse(room.shoot(me, me.eye(), [(0.0, -0.08, -1.0)], t))
        # 爆头
        t = run(room, 2.0, t)
        hp1 = bot.hp
        head, eye = bot.eye(), me.eye()
        room.shoot(me, eye, [(head[0] - eye[0], head[1] - eye[1], head[2] - eye[2])], t)
        self.assertTrue(conn.of("hit")[-1]["head"])
        self.assertAlmostEqual(hp1 - bot.hp, CFG.weapons["sniper"]["damage"] * CFG.weapons["sniper"]["headMul"], delta=1)
        # 打空弹匣之后不能再开枪
        me.ammo["sniper"][0] = 0
        t = run(room, 2.0, t)
        self.assertFalse(room.shoot(me, me.eye(), [(0.0, 0.0, -1.0)], t))
        # 隔着墙打不到：把丧尸挪到仓库外墙后面
        me.ammo["sniper"][0] = 5
        bot.teleport(0.0, 0.0, 30.0, 0.0, t)
        hp2 = bot.hp
        t = run(room, 2.0, t)
        room.shoot(me, me.eye(), [(0.0, -0.08, 1.0)], t)
        self.assertEqual(bot.hp, hp2)

    def test_infection_and_zombie_win(self) -> None:
        room, me, conn = make_room(bots=2)
        t = run(room, CFG.rules["prepTime"] + 0.5)
        bot = next(p for p in room.players.values() if p.is_bot)
        bot.brain = None
        if me.team != ZOMBIE:
            bot.become_human()
            bot.equip_protection(room.mode)
            me.become_zombie(t, mother=True)
        me.teleport(0.0, 0.0, 10.0, 0.0, t)
        bot.teleport(0.0, 0.0, 8.6, 0.0, t)
        t = run(room, 1.0, t)
        self.assertEqual(room.state, PLAYING)
        self.assertTrue(room.zombie_attack(me, (0.0, 0.0, -1.0)))
        self.assertEqual((bot.team, me.infects, room.state), (HUMAN, 0, PLAYING))
        self.assertFalse(bot.bio_ready)
        room.now = me.attack_ready
        self.assertTrue(room.zombie_attack(me, (0.0, 0.0, -1.0)))
        self.assertEqual(bot.team, ZOMBIE)
        self.assertEqual(room.state, ENDED)
        self.assertEqual(room.winner, "zombie")
        self.assertEqual(me.infects, 1)

    def test_attack_needs_range_and_facing(self) -> None:
        room, me, conn = make_room(bots=2)
        t = run(room, CFG.rules["prepTime"] + 0.5)
        bot = next(p for p in room.players.values() if p.is_bot)
        bot.brain = None
        bot.become_human()
        me.become_zombie(t, mother=False)
        room.state = PLAYING
        room.state_ends = t + 999
        me.teleport(0.0, 0.0, 10.0, 0.0, t)
        bot.teleport(0.0, 0.0, 5.0, 0.0, t)             # 5 米外，够不着
        t = run(room, 1.0, t)
        self.assertFalse(room.zombie_attack(me, (0.0, 0.0, -1.0)))
        bot.teleport(0.0, 0.0, 8.3, 0.0, t)             # 1.7 米，但我背对着他
        t = run(room, 1.0, t)
        self.assertFalse(room.zombie_attack(me, (0.0, 0.0, 1.0)))
        t = run(room, 1.0, t)
        self.assertTrue(room.zombie_attack(me, (0.0, 0.0, -1.0)))

    def test_speed_hack_is_pulled_back(self) -> None:
        room, me, conn = make_room(bots=2)
        t = run(room, 1.0)
        x0, z0 = me.x, me.z
        seq = me.spawn_seq
        room.handle(me, "m", {"p": [x0 + 0.1, 0, z0], "r": [0, 0], "f": 1, "q": seq})
        self.assertAlmostEqual(me.x, x0 + 0.1)
        t = run(room, 0.1, t)
        conn.msgs.clear()
        room.handle(me, "m", {"p": [x0 + 15, 0, z0], "r": [0, 0], "f": 1, "q": seq})    # 0.1 秒走 15 米
        self.assertAlmostEqual(me.x, x0 + 0.1)
        self.assertTrue(conn.of("tp"))
        # 被拉回之后，带着旧序号的消息一律无效
        room.handle(me, "m", {"p": [x0 + 0.2, 0, z0], "r": [0, 0], "f": 1, "q": seq})
        self.assertAlmostEqual(me.x, x0 + 0.1)

    def test_bad_messages_are_ignored(self) -> None:
        room, me, conn = make_room(bots=2)
        run(room, 1.0)
        for bad in ({"p": "x"}, {"p": [1, 2]}, {"p": [float("nan"), 0, 0], "r": [0, 0], "q": me.spawn_seq},
                    {"p": [0, 0, 0], "r": "no", "q": me.spawn_seq}, {}):
            room.handle(me, "m", bad)
        room.handle(me, "fire", {"o": [0, 0, 0], "d": "zzz"})
        room.handle(me, "fire", {"o": None, "d": [[0, 0, 1]]})
        room.handle(me, "sw", {"w": "bazooka"})
        room.handle(me, "zc", {"c": 123})
        room.handle(me, "nope", {})
        self.assertTrue(math.isfinite(me.x))

    def test_last_player_leaving_resets_room(self) -> None:
        room, me, conn = make_room(bots=6)
        run(room, 1.0)
        self.assertEqual(len(room.players), 6)
        room.leave(me)
        self.assertEqual(len(room.players), 0)
        self.assertEqual(room.state, "waiting")

    def test_loadout_is_authoritative_and_melee_is_close_only(self) -> None:
        room, me, conn = make_room(bots=2)
        self.assertEqual(CFG.loadout(["knife", {}, "smg"]), ["rifle", "pistol", "knife"])
        self.assertEqual(set(me.ammo), set(me.loadout))
        room.handle(me, "sw", {"w": "sniper"})
        self.assertEqual(me.weapon, "rifle")
        room.handle(me, "fire", {"w": "sniper", "o": list(me.eye()), "d": [[0, 0, -1]]})
        self.assertEqual(me.ammo["rifle"][0], 30)
        room.handle(me, "sw", {"w": "knife"})
        self.assertEqual(me.weapon, "knife")
        self.assertFalse(room.start_reload(me))
        room.state = PLAYING
        bot = next(p for p in room.players.values() if p.is_bot)
        bot.become_zombie(0, False)
        me.teleport(0, 0, 12, 0, 0)
        bot.teleport(0, 0, 8, 0, 0)
        room.now = 1.0
        room.shoot(me, (0, 1.6, 10), [(0, 0, -1)], 1)
        room.now = 1.21
        room.advance_action(me, room.now, .03)
        self.assertIsNone(me.pending)
        self.assertEqual(bot.hp, bot.max_hp)
        bot.teleport(0, 0, 10, 0, 2)
        room.now = 2.0
        self.assertTrue(room.shoot(me, me.eye(), [(0, 0, -1)], 2))
        self.assertFalse(room.shoot(me, me.eye(), [(0, 0, -1)], 2))
        self.assertEqual(bot.hp, bot.max_hp)
        room.now = 2.1
        room.advance_action(me, room.now, .03)
        self.assertLess(bot.hp, bot.max_hp)
        self.assertEqual(me.ammo["knife"], [1, 0])

    def test_mark_reaches_teammate_and_ai_only(self) -> None:
        room, me, conn = make_room(bots=4)
        enemy = Player(room.next_id(), "敌人", FakeConn(), CFG)
        room.join(enemy)
        run(room, 0.2)
        enemy.become_zombie(room.now, False)
        point = list(room.map.holds[0][:3])
        room.handle(me, "mark", {"p": point})
        room.handle(me, "mark", {"p": [1, 2, 3]})
        self.assertEqual(len(conn.of("mark")), 1)
        self.assertFalse(enemy.conn.of("mark"))
        helpers = [q for q in room.players.values() if q.brain and q.brain.rally_until]
        self.assertEqual(len(helpers), 1)
        bot = helpers[0]
        bot.ammo[bot.weapon][0] = 0
        bot.brain._choose_weapon(room, room.now, 5)
        self.assertEqual(bot.weapon, bot.loadout[1])
        bot.ammo[bot.weapon][0] = 0
        bot.brain._choose_weapon(room, room.now + 1, 2)
        self.assertEqual(bot.weapon, bot.loadout[2])

    def test_mother_respawns_with_earned_health_after_infection_spreads(self) -> None:
        room, me, conn = make_room()
        room._start_prep()
        room._start_playing()
        mother = next(q for q in room.players.values() if q.mother)
        original_hp = mother.max_hp
        mother.alive = False
        room._update_player(mother, room.now, 0.03)
        self.assertTrue(mother.mother)
        self.assertEqual(mother.hp, original_hp)
        healthy = next(q for q in room.players.values() if q.team == HUMAN)
        room.infect(healthy, mother)
        earned_hp = mother.max_hp
        self.assertGreater(earned_hp, original_hp)
        mother.alive = False
        room._update_player(mother, room.now, 0.03)
        self.assertTrue(mother.mother)
        self.assertEqual((mother.hp, mother.max_hp), (earned_hp, earned_hp))

    def test_capacity_replacement_preserves_last_human(self) -> None:
        room, me, conn = make_room(bots=16)
        room.state = PLAYING
        me.become_zombie(1.0, True)
        for _ in range(14):
            joiner = Player(room.next_id(), "队员", FakeConn(), CFG)
            room.join(joiner)
            joiner.become_zombie(1.0, False)
        room._check_win()
        self.assertTrue(room.survivor_id)
        last = Player(room.next_id(), "最后一人", FakeConn(), CFG)
        room.join(last)
        self.assertEqual(last.team, HUMAN)
        self.assertEqual(room.survivor_id, last.id)
        self.assertEqual(len(room.players), 16)
        self.assertEqual(room.state, PLAYING)


class HeroTest(unittest.TestCase):
    def start(self, count: int, cfg: Config = CFG) -> tuple[Room, list[Player], Player]:
        # 使用独立连接，避免机器人的移动和攻击干扰临界人数与伤害判定。
        ids = iter(range(1, 1000))
        room = Room(cfg.maps["warehouse"], cfg, lambda: next(ids), bot_fill=0)
        for i in range(count):
            room.join(Player(room.next_id(), f"玩家{i}", FakeConn(), cfg))
        room._start_prep()
        room._start_playing()
        humans = [p for p in room.players.values() if p.team == HUMAN]
        return room, humans, next(p for p in room.players.values() if p.mother)

    def hit(self, room: Room, player: Player, target: Player, weapon: str = "rifle") -> float:
        """在仓库空地上走一次实际命中流程，返回扣除的血量。"""
        room.on_switch(player, {"w": weapon})
        room.now += 1
        player.teleport(0, 0, 12, 0, room.now)
        target.teleport(0, 0, 10, 0, room.now)
        before = target.hp
        room.handle(player, "fire", {"w": weapon, "o": player.eye(), "d": [(0, -.35, -1)]})
        if weapon == "knife":
            room.now += room.rules["knife"]["light"]["windup"] + .01
            room.advance_action(player, room.now, .03)
        self.assertLess(target.hp, before)
        return before - target.hp

    def test_hero_thresholds_offer_transformation_and_infection_revokes_it(self) -> None:
        for count, slots in [(2, 0), (3, 0), (4, 1), (7, 1), (8, 2), (11, 2), (12, 3), (16, 3)]:
            with self.subTest(count=count):
                room, humans, mother = self.start(count)
                self.assertEqual(room.round_msg()["heroLimit"], slots)
                while humans:
                    expected = {p.id for p in humans} if len(humans) <= slots else set()
                    self.assertEqual({p.id for p in room.players.values() if p.can_transform}, expected)
                    self.assertFalse(any(p.hero for p in room.players.values()))
                    room.infect(humans.pop(), mother)
                self.assertFalse(any(p.hero for p in room.players.values()))
                self.assertEqual((room.state, room.winner), (ENDED, "zombie"))

    def test_hero_threshold_uses_starting_population(self) -> None:
        room, humans, mother = self.start(8)
        room.leave(humans.pop())
        while len(humans) > 2:
            room.infect(humans.pop(), mother)
        for p in humans:
            self.assertTrue(p.can_transform)
            self.assertTrue(room.transform(p, "dash"))
        self.assertTrue(all(p.info()["hero"] for p in humans))
        announced = {p["id"] for msg in mother.conn.of("pi") for p in msg["players"] if p["hero"]}
        self.assertEqual(announced, {p.id for p in humans})
        humans[0].ammo["rifle"][0] = 5
        room._check_win()
        self.assertEqual(humans[0].ammo["rifle"][0], 5, "检查胜负不应改变背包弹药")

    def test_hero_eliminations_wait_for_normal_respawns_and_reset_next_round(self) -> None:
        room, (hero, other, pending), mother = self.start(4)
        room.infect(pending, mother)
        pending.hp = 1
        self.hit(room, hero, pending)
        self.assertFalse(pending.eliminated)
        self.assertFalse(pending.conn.of("kill")[-1]["eliminated"])
        self.assertEqual(hero.bonus, 60)  # 一次队友被感染，一次击杀
        room.infect(other, mother)
        self.assertFalse(hero.hero)
        self.assertTrue(room.transform(hero, "guardian"))
        self.assertTrue(hero.hero)
        self.assertEqual(hero.id, room.survivor_id)
        self.assertAlmostEqual(self.hit(room, hero, mother, "knife"), CFG.rules["knife"]["light"]["damage"] * 1.12)
        self.assertEqual(hero.weapon, "knife")
        self.assertEqual(hero.ammo["rifle"][0], CFG.weapons["rifle"]["mag"] - 1)
        mother.hp = 1
        self.hit(room, hero, mother, "knife")
        self.assertTrue(mother.info()["eliminated"])
        self.assertTrue(mother.conn.of("kill")[-1]["eliminated"])
        self.assertEqual(mother.me(room.now)["respawn"], 0)
        self.assertEqual(hero.info()["bonus"], 120)
        other.hp = 1
        self.hit(room, hero, other, "knife")
        self.assertTrue(other.eliminated)
        # 此时所有感染体都已倒地，但第一名死于普通人之手，仍有重生资格。
        self.assertEqual(room.state, PLAYING)
        room.tick(room.now + room.rules["zombieRespawn"] + 0.1, 0.03)
        self.assertEqual([p.alive for p in (pending, mother, other)], [True, False, False])
        self.assertFalse(room.zombie_attack(mother, (0, 0, 1)))
        pending.hp = 1
        self.hit(room, hero, pending, "knife")
        self.assertEqual((room.state, room.winner), (ENDED, "human"))
        self.assertTrue(hero.conn.of("round")[-1]["cleared"])
        room.tick(room.state_ends, 0.03)
        self.assertEqual(room.state, PREP)
        self.assertFalse(room.round_msg()["cleared"])
        self.assertEqual(hero.kills, 4, "回合增伤清零不应丢失整场累计击杀数")
        for p in room.players.values():
            self.assertTrue(p.alive)
            self.assertFalse(p.hero or p.eliminated)
            self.assertEqual(p.weapon, p.loadout[0])
            self.assertEqual(p.bonus, 0)

    def test_bio_bonus_follows_equipped_weapon_and_stacks_outside_kill_cap(self) -> None:
        cfg = Config()
        cfg.rules["bulletBonus"]["perInfection"] = 0  # 隔离队友感染的额外增伤
        rifle, pistol = cfg.weapons["rifle"], cfg.weapons["pistol"]
        rifle["bioBonus"], pistol["bioBonus"] = 25, 10
        room, (player, other, third), mother = self.start(4, cfg)
        self.assertAlmostEqual(self.hit(room, player, mother), rifle["damage"] * 1.25)
        self.assertAlmostEqual(self.hit(room, player, mother, "pistol"), pistol["damage"] * 1.10)
        self.assertEqual(player.bonus, 0)

        mother.teleport(4, 0, 10, 0, room.now)  # 给下一次试算的目标腾出位置
        room.infect(other, mother)
        other.hp = 1
        self.hit(room, player, other)
        self.assertEqual(player.bonus, 30)
        self.assertAlmostEqual(self.hit(room, player, mother, "pistol"), pistol["damage"] * 1.40)
        room.infect(third, mother)
        self.assertTrue(room.transform(player, "guardian"))
        player.bonus = cfg.rules["bulletBonus"]["cap"]
        hero = cfg.rules["heroes"]["classes"]["guardian"]
        # 变身后即使个人增伤已达上限，短刀也只使用英雄的近战倍率。
        expected = cfg.rules["knife"]["light"]["damage"] * hero["meleeMul"]
        self.assertAlmostEqual(self.hit(room, player, mother, "knife"), expected)
        self.assertEqual(player.weapon, "knife")
        self.assertEqual(player.bonus, cfg.rules["bulletBonus"]["cap"])

    def test_personal_damage_bonus_stacks_additively_and_caps_at_five_times(self) -> None:
        room, (player, teammate, _), mother = self.start(4)
        for kills in range(1, 16):
            mother.hp = 1
            self.hit(room, player, mother)
            self.assertEqual(player.bonus, min(400, kills * 30))
            self.assertEqual(teammate.bonus, 0)
            room.tick(room.now + room.rules["zombieRespawn"] + 0.1, 0.03)
            self.assertTrue(mother.alive)
        self.assertAlmostEqual(self.hit(room, player, mother), CFG.weapons["rifle"]["damage"] * 5)
        self.assertAlmostEqual(self.hit(room, player, mother, "pistol"), CFG.weapons["pistol"]["damage"] * 5)
        self.assertAlmostEqual(self.hit(room, teammate, mother), CFG.weapons["rifle"]["damage"])
        self.assertEqual(player.bonus, 400)


class CoopTest(unittest.TestCase):
    def setUp(self) -> None:
        random.seed(23)
        ids = iter(range(1, 1000))
        cfg = Config()
        self.room = Room(cfg.maps["warehouse"], cfg, lambda: next(ids), mode="coop")
        self.me = self.join()
        self.room.tick(0.1, 0.03)
        self.room.tick(self.room.state_ends, 0.03)
        self.assertEqual(self.room.state, PLAYING)

    def join(self) -> Player:
        p = Player(self.room.next_id(), "队友", FakeConn(), self.room.cfg)
        self.room.join(p)
        return p

    def test_waves_replenish_and_round_resets(self) -> None:
        room, me = self.room, self.me
        self.assertEqual((room.wave, len(room.players)), (1, 6))
        room.handle(me, "sw", {"w": "heavy"})   # 未装备
        room.handle(me, "sw", {"w": "pistol"})
        me.ammo["pistol"][0] = 0
        me.hp = 25
        duration = room.rules["roundTime"] / room.waves
        for wave in (2, 3):
            room.tick(room.now + duration + 0.01, 0.03)
            self.assertEqual(room.wave, wave)
            self.assertEqual(len(room.players), 5 + wave)
            self.assertEqual(me.weapon, "pistol")
            self.assertEqual(me.ammo["pistol"][0], CFG.weapons["pistol"]["mag"])
            self.assertEqual(me.hp, me.max_hp)
        self.assertEqual(sum(q.mother for q in room.players.values()), 1)
        room.tick(room.state_ends, 0.03)
        self.assertEqual(room.winner, "human")
        room.tick(room.state_ends, 0.03)
        self.assertEqual((room.state, room.wave, len(room.players)), (PREP, 0, 3))
        self.assertEqual(me.weapon, me.loadout[0])

    def test_coop_ignores_bio_bonus_but_keeps_personal_bonus(self) -> None:
        room, me = self.room, self.me
        weapon = room.cfg.weapons[me.weapon]
        weapon["bioBonus"] = 80
        me.bonus = 30
        enemy = next(q for q in room.players.values() if q.team == ZOMBIE)
        me.teleport(0, 0, 12, 0, room.now)
        enemy.teleport(0, 0, 10, 0, room.now)
        before = enemy.hp
        self.assertTrue(room.shoot(me, me.eye(), [(0, -0.35, -1)], room.now))
        self.assertAlmostEqual(before - enemy.hp, weapon["damage"] * 1.30)

    def test_bonus_survives_defender_respawn_and_wave_but_not_next_round(self) -> None:
        room, me = self.room, self.me
        self.join()
        enemy = next(q for q in room.players.values() if q.team == ZOMBIE)
        room._damage_zombie(enemy, me, enemy.hp, False, 0, 0, me.weapon)
        self.assertEqual(me.bonus, 30)
        self.assertFalse(enemy.eliminated)
        attacker = next(q for q in room.players.values() if q.team == ZOMBIE and q.alive)
        me.hp = 1
        room._hurt_defender(me, attacker)
        self.assertFalse(me.alive)
        room.tick(me.respawn_at + 0.1, 0.03)
        self.assertTrue(me.alive and enemy.alive)
        self.assertEqual(me.bonus, 30)
        room._start_wave()
        self.assertEqual(me.bonus, 30)
        self.assertEqual(room.round_msg()["heroLimit"], 0)
        self.assertFalse(any(p.hero for p in room.players.values()))
        room._start_prep()
        self.assertEqual(me.bonus, 0)

    def test_defenders_can_respawn_until_all_real_players_fall(self) -> None:
        room, me = self.room, self.me
        ally = self.join()
        self.assertEqual(ally.team, HUMAN)
        self.assertEqual(len(room.players), 6)
        zombie = next(q for q in room.players.values() if q.team == ZOMBIE)
        me.hp = 25
        me.teleport(0, 0, 12, 0, room.now)
        zombie.teleport(0, 0, 10.5, 0, room.now)
        room.now += 1
        self.assertTrue(room.zombie_attack(zombie, (0, 0, 1)))
        self.assertTrue(me.alive)
        self.assertEqual(me.hp, 25)
        room.now = max(zombie.attack_ready, me.shield_until)
        self.assertTrue(room.zombie_attack(zombie, (0, 0, 1)))
        self.assertFalse(me.alive)
        self.assertTrue(me.conn.of("down"))
        self.assertEqual(room.state, PLAYING)
        room.tick(me.respawn_at, 0.03)
        self.assertTrue(me.alive)
        self.assertEqual(me.team, HUMAN)
        room._hurt_defender(me, zombie)
        self.assertEqual(me.hp, me.max_hp)
        room.now += 4
        me.hp = 1
        room._hurt_defender(me, zombie)
        room.leave(ally)
        self.assertEqual(room.winner, "zombie")

    def test_late_join_scaling_stays_under_cap(self) -> None:
        room = self.room
        room._start_wave()
        room._start_wave()
        allies = [self.join() for _ in range(5)]
        self.assertEqual(len(room.players), 16)
        for p in allies:
            self.assertEqual(p.team, HUMAN)
            room.leave(p)
        self.assertEqual(len(room.players), 8)
        self.assertEqual(sum(q.team == HUMAN for q in room.players.values()), 3)

    def test_escort_positions_and_respawn_spacing(self) -> None:
        room, me = self.room, self.me
        me.teleport(0, 0, 12, 0, room.now)
        bots = [q for q in room.players.values() if q.team == HUMAN and q.is_bot]
        for bot in bots:
            bot.teleport(me.x, me.y, me.z, me.yaw, room.now)
            bot.brain.reset()
        room.tick(room.now + 0.04, 0.04)
        self.assertEqual(sorted(q.brain.hold[0] for q in bots), [-2.6, 2.6])
        for bot in bots:
            room._spawn_defender(bot)
            self.assertGreater(math.dist(me.chest(), bot.chest()), 1.5)


if __name__ == "__main__":
    unittest.main()
