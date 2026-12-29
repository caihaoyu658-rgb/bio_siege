"""房间：一局游戏的全部规则都在这里。

一个房间对应一张地图。服务器每秒调用 30 次 tick()，每次做三件事：
  1. 推进回合状态机：等人 → 准备（倒计时）→ 进行中 → 结算 → 准备 ……
  2. 更新每个玩家：机器人思考、换弹计时、丧尸回血和重生
  3. 每秒 20 次把所有人的位置打包广播出去（"快照"）

谁说了算：客户端预测移动，服务端检查速度和人物碰撞，
但开枪打没打中、扣多少血、谁被感染、回合谁赢，全部由服务端判定——
客户端只是把"我朝这个方向开了一枪"告诉服务端。
"""
from __future__ import annotations

import json
import math
import random
from typing import Callable

from .bots import BotBrain
from .combat import Combat
from .match import Match
from .config import Config, room_sizes, valid_protection
from .entity import HUMAN, ZOMBIE, Player
from .gamemap import GameMap
from .geometry import normalize, ray_cylinder_y, ray_sphere

WAITING, PREP, PLAYING, ENDED = "waiting", "prep", "playing", "ended"

BOT_NAMES = ["老猫", "阿杰", "小北", "铁柱", "夜枭", "山鬼", "阿飞", "大壮", "七月", "白鸽",
             "石头", "孤狼", "南风", "阿凯", "豆包", "十三"]


def _dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _vec3(v) -> tuple[float, float, float] | None:
    """把客户端发来的东西检查成三个有限的数；不是就返回 None。永远不要相信客户端发来的数据格式。"""
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        return None
    try:
        x, y, z = float(v[0]), float(v[1]), float(v[2])
    except (TypeError, ValueError, OverflowError):
        return None
    if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
        return None
    return (x, y, z)


class Room(Match, Combat):
    def __init__(self, gmap: GameMap, cfg: Config, next_id: Callable[[], int], bot_fill: int | None = None,
                 *, mode: str = "infection", difficulty: str = "normal", code: str = "",
                 rounds: int | None = None, capacity: int | None = None, training: bool = False):
        self.map = gmap
        self.key = gmap.id
        self.cfg = cfg
        self.rules = cfg.rules
        self.mode = mode
        self.coop = mode == "coop"
        self.capacity = capacity or self.rules["maxPlayers"]
        self.initial_zombies = 0  # 含母体，0 表示沿用默认开局阵容
        self.training = training
        self.rounds = (rounds or self.rules["match"]["default"]) if mode == "infection" else 1
        self.hero_used = 0
        self.reset_match()
        self.difficulty = difficulty
        self.level = {"easy": -1, "normal": 0, "hard": 1}[difficulty]
        self.code = code
        self.host = 0
        self.wave = 0
        self.waves = self.rules["coop"]["waves"] if self.coop else 0
        self.next_id = next_id
        self.bot_fill = cfg.rules["botFill"] if bot_fill is None else bot_fill
        # 未手动编辑时沿用原先的自动补位人数。手动编辑后按座号保存各自的难度。
        self._seat_bots: dict[int, str] | None = None
        if self.coop:
            self.bot_fill = self.rules["coop"]["minDefenders"]
        self.players: dict[int, Player] = {}
        self._joining: Player | None = None
        self.state = WAITING
        self.state_ends = 0.0
        self.round_no = 0
        self.winner = ""
        self.now = 0.0
        self.survivor_id = 0          # "最后的幸存者"的 id，0 表示还没出现
        self.start_count = 0         # 母体出现时锁定人数，中途进退房不改变英雄名额
        self.cleared = False
        self.active_holds: list[list[float]] = []   # 这一局机器人人类去守哪几个点
        self.path_budget = 0          # 这一帧还允许做几次寻路（寻路慢，要限流）
        self._snap_acc = 0.0
        self._me_acc = 0.0
        self._last_mothers: set[int] = set()
        self._mother_hp_count = 0
        self._handlers = {
            "m": self.on_move, "fire": self.on_fire, "reload": self.on_reload, "sw": self.on_switch,
            "atk": self.on_attack, "abl": self.on_ability, "zc": self.on_zclass, "start": self.on_start,
            "kit": self.on_kit, "mark": self.on_mark, "hero": self.on_hero, "cancel": self.on_cancel,
            "roomSettings": self.on_room_settings, "switchTeam": self.on_switch_team,
            "botSeat": self.on_bot_seat,
        }

    # =================================================================
    # 发消息
    # =================================================================

    def send(self, p: Player, msg: dict) -> None:
        if p.conn is not None:
            p.conn.send(_dumps(msg))

    def broadcast(self, msg: dict, exclude: Player | None = None) -> None:
        text = _dumps(msg)   # 只编码一次，发给所有人
        for p in self.players.values():
            if p.conn is not None and p is not exclude and p is not self._joining:
                p.conn.send(text)

    def broadcast_info(self, players) -> None:
        self.broadcast({"t": "pi", "players": [p.info() for p in players]})

    @property
    def hero_limit(self) -> int:
        if self.mode != "infection":
            return 0
        return self.hero_tier["slots"]

    def round_msg(self) -> dict:
        return {"t": "round", "state": self.state, "ends": round(self.state_ends, 2), "n": self.round_no,
                "wave": self.wave, "waves": self.waves,
                "heroLimit": self.hero_limit, "heroTrigger": self.hero_tier["trigger"], "cleared": self.cleared, "heroHP": self.hero_tier["hp"],
                "rounds": self.rounds, "wins": dict(self.wins), "finished": self.finished,
                "winner": self.winner, "survivor": self.survivor_id}

    def allowed_sizes(self) -> list[int]:
        if self.coop:
            return [self.capacity]
        return [n for n in room_sizes(self.mode) if n <= self.rules["maxPlayers"]]

    def _opening(self, total: int) -> tuple[int, int]:
        """准备房预览和每小局正式分配都用这组规则，返回母体数与普通感染体数。"""
        if self.mode != "infection" or total < 2:
            return 0, 0
        regulars = {6: 1, 8: 2}.get(total, 0)
        mothers = 1 if regulars or total <= max(2, self.rules["motherPerPlayers"]) else 2
        infected = min(self.initial_zombies or mothers + regulars, total - 1)
        mothers = min(mothers, infected)
        return mothers, infected - mothers

    def room_info(self) -> dict:
        info = {"code": self.code, "host": self.host, "mode": self.mode, "difficulty": self.difficulty,
                "fill": self.bot_fill, "capacity": self.capacity, "rounds": self.rounds,
                "training": self.training, "version": getattr(self.cfg, "version", 0)}
        if self.code:
            total = max(self.real_count(), self.bot_fill)
            info.update(sizes=self.allowed_sizes(), initialZombies=self.initial_zombies,
                        openingZombies=sum(self._opening(total)), seats=self._layout())
        return info

    def _layout(self) -> list[int | str | None]:
        """席位只存玩家编号、难度或空值，开局后才创建实际人机。"""
        seats: list[int | str | None] = [None] * self.capacity
        for p in self.players.values():
            if not p.is_bot and p.seat:
                seats[p.seat - 1] = p.id
        if self._seat_bots is not None:
            for n, level in self._seat_bots.items():
                if seats[n - 1] is None:
                    seats[n - 1] = level
        else:
            need = max(0, self.bot_fill - self.real_count())
            for i in range(self.capacity):
                if need and seats[i] is None:
                    seats[i] = self.difficulty
                    need -= 1
        return seats

    def _free_seat(self) -> int:
        occupied = {p.seat for p in self.players.values() if not p.is_bot}
        free = [n for n in range(1, self.capacity + 1) if n not in occupied]
        return next((n for n in free if not self._seat_bots or n not in self._seat_bots), free[0])

    def _sync_fill(self) -> None:
        # 手动布局下，真人先坐空位。全满时真人接替的席位仍保留原难度，离开即可恢复。
        if self._seat_bots is not None:
            self.bot_fill = sum(s is not None for s in self._layout()) if self._seat_bots else 0

    def resize_seats(self, capacity: int, fill: int | None = None) -> None:
        """缩容只重排越界真人。补满和数量调整尽量保留已有座号与难度。"""
        full = self.bot_fill == self.capacity
        self.capacity = capacity
        if self._seat_bots is not None:
            self._seat_bots = {n: d for n, d in self._seat_bots.items() if n <= capacity}
        for p in self.players.values():
            if not p.is_bot and p.seat > capacity:
                p.seat = self._free_seat()
        if fill is None and full and capacity > self.bot_fill:
            fill = capacity
        if self._seat_bots is None or fill == 0:
            self._seat_bots = None
            self.bot_fill = min(self.bot_fill, capacity) if fill is None else fill
            return
        if fill is not None:
            seats = self._layout()
            current = [n for n, s in enumerate(seats, 1) if isinstance(s, str)]
            empty = [n for n, s in enumerate(seats, 1) if s is None]
            chosen = (current + empty)[:max(0, fill - self.real_count())]
            self._seat_bots = {n: self._seat_bots.get(n, self.difficulty) for n in chosen}
        self._sync_fill()

    def on_bot_seat(self, p: Player, data: dict) -> None:
        def reject(text):
            self.send(p, {"t": "notice", "text": text})

        if not self.code or self.state != WAITING or p.id != self.host:
            return reject("仅房主可在准备房设置人机")
        n = data.get("seat")
        level = data.get("difficulty")
        if (type(n) is not int or not 1 <= n <= self.capacity or "difficulty" not in data
                or level not in (None, "easy", "normal", "hard")):
            return reject("请选择有效的席位和难度")
        seats = self._layout()
        previous = seats[n - 1]
        if isinstance(previous, int):
            return reject("该位置已有玩家")
        if data.get("previous", previous) != previous:
            return reject("该席位已变化，请重新选择")
        if previous != level:
            if self._seat_bots is None:
                self._seat_bots = {i: s for i, s in enumerate(seats, 1) if isinstance(s, str)}
            if level is None:
                del self._seat_bots[n]
            else:
                self._seat_bots[n] = level
            self._sync_fill()
        self.broadcast({"t": "room", **self.room_info()})

    def welcome(self, p: Player) -> dict:
        return {
            "ownedHeroes": sorted(p.owned_heroes), "ownedZombies": sorted(p.owned_zombies),
            "preferredClass": p.next_zclass or p.zclass, "heroSources": self.hero_sources(),
            "stance": {"pitch": p.pitch, "ground": p.ground, "crouch": p.crouch},
            "t": "welcome", "id": p.id, "time": round(self.now, 3), "map": self.map.data,
            "rules": self.rules, "weapons": self.cfg.weapons_raw, "zombies": self.cfg.zombies_raw,
            "players": [q.info() for q in self.players.values()],
            "round": self.round_msg(), "room": self.room_info(), "loadout": p.loadout, "queued": p.room_loadout,
            **p.protection_choice(),
            "spawn": [p.id, p.x, p.y, p.z, p.yaw, p.spawn_seq],
        }

    # =================================================================
    # 进出房间
    # =================================================================

    def real_count(self) -> int:
        return sum(1 for p in self.players.values() if not p.is_bot)

    def reconnect(self, p):
        self.send(p, self.welcome(p))
        self.send(p, p.me(self.now))
        if p.player_id in self.reports:
            self.send(p, self.reports[p.player_id])

    def on_cancel(self, p, data):
        if p.pending and p.pending[0] != 'hook':
            p.pending = None

    def _replacement(self, p: Player):
        if self.coop:
            return max((q for q in self.players.values() if q.is_bot and q.team == HUMAN),
                       key=lambda q: q.replacing_uid == p.player_id, default=None)
        if self.mode != "infection" or len(self.players) < min(self.bot_fill or self.capacity, self.capacity):
            return None
        # 优先接回自己的临时替身。其次选择待重生或安全的普通感染体。
        bots = [q for q in self.players.values() if q.is_bot]
        return max(bots, key=lambda q: (
            q.replacing_uid == p.player_id, not q.eliminated, q.team == ZOMBIE,
            not q.hero and not q.mother, not q.alive or self.now-q.last_hurt > 2,
            not q.pending and not q.motion), default=None)

    def _take_seat(self, p, old):
        p.take_seat(old, self.now)
        if old.id in self._last_mothers:
            self._last_mothers.remove(old.id)
            self._last_mothers.add(p.id)
        if old.id == self.survivor_id:
            self.survivor_id = 0

    def join(self, p: Player, replace: Player | None = None) -> None:
        now = self.now
        if self.code and not self.host:
            self.host = p.id
        if replace is None and self.state == PLAYING:
            replace = self._replacement(p)
        if self.code:
            p.seat = replace.seat if replace is not None else self._free_seat()
            if replace is None and self.state in (PREP, ENDED):
                replace = next((q for q in self.players.values() if q.is_bot and q.seat == p.seat), None)
        if replace is not None:
            self._remove_bot(replace)
        self.players[p.id] = p
        self._sync_fill()
        p.joined_play = now
        if self.state == PLAYING and replace is not None:
            self._take_seat(p, replace)
        elif self.state == PLAYING and self.mode == "infection":
            p.become_zombie(now, mother=False)
            self._place(p, self._pick_zombie_spawn(p))
        else:
            self._spawn_defender(p)
        self.resume_score(p)
        # 先向新加入者发送完整快照，补位时的增量事件只发给已有客户端。
        self._joining = p
        try:
            if self.coop and self.state == PLAYING:
                self._sync_coop()
            if self.state == PREP or (self.state == WAITING and not self.code):
                self._sync_bots()
        finally:
            self._joining = None
        self.send(p, self.welcome(p))
        self.broadcast_info([p])
        self.send(p, p.me(now))
        if self.code and self.state == WAITING:
            self.broadcast({"t": "room", **self.room_info()}, exclude=p)
        if self.state == PLAYING and self.mode == "infection":
            self._check_win()

    def leave(self, p: Player) -> None:
        if self.players.pop(p.id, None) is None:
            return
        self._sync_fill()
        self.broadcast({"t": "left", "id": p.id})
        if self.real_count() == 0:
            # 没有真人了：清场，等下一个人进来再从头开始
            self.players.clear()
            self.state = WAITING
            self.reset_match()
            self.host = self.wave = self.survivor_id = self.start_count = 0
            self.cleared = False
            self.winner = ""
            self.state_ends = 0.0
            return
        self.record_departure(p)
        transfer = self.host == p.id
        if transfer:
            self.host = next(q.id for q in self.players.values() if not q.is_bot)
        if transfer or (self.code and self.state == WAITING):
            self.broadcast({"t": "room", **self.room_info()})
        if self.state == PREP:
            self._sync_bots()
        if self.state == PLAYING:
            seats = sum(not self.coop or q.team == HUMAN for q in self.players.values())
            if seats < min(self.bot_fill, self.capacity):
                self._add_bot(replace=p)
            self._check_win()
            if self.coop and self.state == PLAYING:
                self._sync_coop()

    def on_room_settings(self, p: Player, data: dict) -> None:
        def reject(text):
            self.send(p, {"t": "notice", "text": text})

        if not self.code or self.state != WAITING or self.host != p.id:
            return reject("仅房主可在准备房修改设置")
        fields = data.keys() - {"t"}
        if not fields or fields - {"capacity", "fill", "initialZombies"}:
            return reject("房间设置无效")
        capacity = data.get("capacity", self.capacity)
        if type(capacity) is not int or capacity not in self.allowed_sizes():
            return reject("请选择开放的房间人数")
        if capacity < self.real_count():
            return reject("房间人数不能小于当前真人数")

        # 调整人数档时，满编仍补满，部分补位不超出新上限。全部校验后一次生效。
        fill = data.get("fill")
        if "fill" in fields and (type(fill) is not int or not 0 <= fill <= capacity):
            return reject("人机补位人数超出房间上限")
        zombies = data.get("initialZombies", min(self.initial_zombies, capacity - 1))
        if "initialZombies" in fields and self.mode != "infection":
            return reject("仅经典感染可以设置开局感染者")
        if type(zombies) is not int or not 0 <= zombies < capacity:
            return reject("开局至少要保留一名人类")
        if capacity != self.capacity or fill is not None:
            self.resize_seats(capacity, fill)
        self.initial_zombies = zombies
        self.broadcast({"t": "room", **self.room_info()})

    def on_switch_team(self, p: Player, data: dict) -> None:
        if not self.code or self.state != WAITING or self.mode not in ("tdm", "defuse"):
            self.send(p, {"t": "notice", "text": "仅枪战和爆破准备房可以换队"})
            return
        side = data.get("side")
        if side not in ("blue", "red"):
            self.send(p, {"t": "notice", "text": "请选择红队或蓝队"})
            return
        if side != p.side:
            p.side = side
            self.broadcast_info([p])

    def on_start(self, p: Player, data: dict) -> None:
        def reject(text):
            self.send(p, {"t": "notice", "text": text, "startRejected": True})

        if not self.code or self.state != WAITING or self.host != p.id:
            return reject("请等待房主在准备房开始作战")
        real = self.real_count()
        if not self.coop and max(real, self.bot_fill) < 2:
            return reject("至少需要两人，请添加人机或邀请好友")
        if self.mode in ("tdm", "defuse") and self.bot_fill <= real:
            if len({q.side for q in self.players.values() if not q.is_bot}) < 2:
                return reject("红蓝两队都需要队员，请换队或添加人机")
        self._start_prep()

    def _place(self, p: Player, spawn: list[float]) -> None:
        p.teleport(spawn[0], spawn[1], spawn[2], spawn[3] if len(spawn) > 3 else 0.0, self.now)
        if p.brain is not None:
            p.brain.reset()

    def _remove_bot(self, bot: Player) -> None:
        self.record_departure(bot)
        del self.players[bot.id]
        self.broadcast({"t": "left", "id": bot.id})

    def _add_bot(self, enemy: bool = False, mother: bool = False, replace: Player | None = None) -> None:
        used = {p.name for p in self.players.values()}
        name = next((n for n in BOT_NAMES if n not in used), f"机器人{len(used) + 1}")
        bot = Player(self.next_id(), name, None, self.cfg)
        if self.code and not enemy:
            used_seats = {q.seat for q in self.players.values()}
            if replace is not None:
                bot.seat = replace.seat
            else:
                bot.seat = next(n for n, s in enumerate(self._layout(), 1)
                                if isinstance(s, str) and n not in used_seats)
            bot.bot_difficulty = (self._seat_bots or {}).get(bot.seat, self.difficulty)
        bot.brain = BotBrain(bot)
        # 轮换已开放的普通外观，不改战斗参数和策略随机序列。
        catalog = self.cfg.economy
        models = [k for k in catalog["starter"] if catalog["items"][k]["kind"] == "human"]
        if models:
            bot.human_id = models[bot.id % len(models)]
        classes = [zc for zc in self.cfg.zombie_order if zc in self.rules["bots"]["classes"]]
        bot.zclass = random.choice(classes or self.cfg.zombie_order)
        bot.loadout = [random.choice([w for w in items if w in self.rules["bots"]["weapons"]] or items[:1]) for items in self.cfg.slots]
        bot.weapon = bot.loadout[0]
        if replace is not None:
            bot.replacing_uid = replace.player_id
            self._take_seat(bot, replace)
        elif enemy:
            self._spawn_enemy(bot, mother)
        else:
            self._spawn_defender(bot)
        self.players[bot.id] = bot
        self.broadcast_info([bot])
        self._broadcast_spawns([bot])

    def _sync_bots(self) -> None:
        """回合间补足人数，合作模式先移除上一回合的敌人。"""
        if self.coop:
            for q in list(self.players.values()):
                if q.is_bot and q.team == ZOMBIE:
                    self._remove_bot(q)
        real = self.real_count()
        want = min(max(0, self.bot_fill - real), self.capacity - real)
        bots = [p for p in self.players.values() if p.is_bot]
        while len(bots) > want:
            self._remove_bot(bots.pop())
        for _ in range(want - len(bots)):
            self._add_bot()

    # ---------- 合作守卫 ----------

    def _spawn_defender(self, p: Player) -> None:
        # 守卫同一波内重生保留已消耗状态。中途新加入者按本波发放。
        if not (self.coop and self.state == PLAYING and not p.alive):
            p.equip_protection(self.mode)
        p.become_human()
        spawns = self._vacant_spawns(p, self.map.spawns_human)
        if self.coop and self.state == PLAYING:
            enemies = [q for q in self.players.values() if q.team == ZOMBIE and q.alive]
            safe = [s for s in spawns if all(math.hypot(q.x - s[0], q.z - s[2]) > 9 for q in enemies)]
            spawns = safe or spawns
            p.shield_until = self.now + self.rules["coop"]["spawnShield"]
        allies = [q for q in self.players.values() if q is not p and q.alive and q.team == HUMAN]
        free = [s for s in spawns if all(math.hypot(s[0]-q.x, s[2]-q.z) > 1.5 for q in allies)]
        self._place(p, random.choice(free or spawns))

    def _spawn_enemy(self, p: Player, mother: bool = False) -> None:
        # 母体身份跟随席位。沿用开局加血人数，幸存者减少、玩家离开都不降低上限。
        if self.mode == "infection":
            mother = p.mother or mother
            hp_count = self._mother_hp_count
        else:
            hp_count = sum(q.team == HUMAN and q.alive for q in self.players.values())
        p.become_zombie(self.now, mother, humans_alive=hp_count)
        if self.coop:
            # 合作模式的敌人轮番涌入，血量低于感染模式。
            hp_scale = self.rules["coop"]["hpScale"][self.difficulty]
            p.hp = p.max_hp = max(1, round(p.max_hp * hp_scale))
        self._place(p, self._pick_zombie_spawn(p))

    def _sync_coop(self, new_wave: bool = False) -> None:
        """每波按守卫人数调节敌人上限，真人中途加入时接替友军机器人的位置。"""
        guards = max(self.bot_fill, self.real_count())
        enemies = min(self.rules["maxPlayers"] - guards, math.ceil(guards * (1 + (self.wave - 1) / 3)))
        for team, desired in ((HUMAN, guards - self.real_count()), (ZOMBIE, enemies)):
            bots = [q for q in self.players.values() if q.is_bot and q.team == team]
            # 人数减少时，先撤走阵亡的普通敌人。
            bots.sort(key=lambda q: (q.mother, q.alive))
            for q in bots[:max(0, len(bots) - desired)]:
                self._remove_bot(q)
            for i in range(len(bots), desired):
                boss = new_wave and self.wave == self.waves and i == desired - 1
                self._add_bot(enemy=team == ZOMBIE, mother=boss)

    def _start_wave(self) -> None:
        self.wave += 1
        for q in self.players.values():
            if q.team == HUMAN:
                q.equip_protection(self.mode)
            if q.team == HUMAN and q.alive:
                self.apply_kit(q)
                q.hp = q.max_hp
                q.refill_ammo()
        self._sync_coop(new_wave=True)
        self.broadcast(self.round_msg())

    def _hurt_defender(self, victim: Player, attacker: Player) -> None:
        if self.now < victim.shield_until:
            return
        damage = self.rules["coop"]["damage"] + (10 if attacker.mother else 0)
        victim.hp = max(0, victim.hp - damage)
        victim.me_dirty = True
        # 同一瞬间被多只感染者追上仍有逃脱机会。
        victim.shield_until = self.now + 0.5
        self.send(victim, {"t": "hurt", "by": attacker.id, "dmg": damage, "kb": [0, 0], "slow": 0})
        if victim.hp <= 0:
            victim.alive = False
            victim.reload_end = 0.0
            victim.respawn_at = self.now + self.rules["zombieRespawn"]
            self.broadcast({"t": "down", "victim": victim.id, "by": attacker.id})
            self.broadcast_info([victim])
            self._check_win()

    # =================================================================
    # 回合状态机
    # =================================================================

    def _hold_for_reconnect(self, elapsed: float) -> None:
        # 所有真人暂时掉线时，暂停对局进度和冷却，避免人机独自打完比赛。
        self.state_ends += elapsed
        self.play_started += elapsed
        for p in self.players.values():
            p.joined_play += elapsed
            p.last_move += elapsed
            p.last_hurt += elapsed
            p.motion = p.pending = None
            for attr in ("ability_until", "ability_ready", "attack_ready", "respawn_at", "shield_until",
                         "hero_decide_at", "reload_end", "next_fire", "slow_until", "mark_ready"):
                deadline = getattr(p, attr)
                if deadline:
                    setattr(p, attr, deadline + elapsed)

    def tick(self, now: float, dt: float) -> None:
        elapsed = max(0, now - self.now)
        self.now = now
        if self.real_count() == 0:
            return
        if self.state in (PREP, PLAYING) and all(p.is_bot or getattr(p.conn, "dead", False)
                                                 for p in self.players.values()):
            self._hold_for_reconnect(elapsed)
            return
        self.path_budget = 2

        if self.state == WAITING:
            if not self.code and (self.coop or len(self.players) >= 2):
                self._start_prep()
        elif self.state == PREP:
            if now >= self.state_ends:
                if self.coop or len(self.players) >= 2:
                    self._start_playing()
                else:
                    self.round_no = max(0, self.round_no - 1)
                    if not self.round_no:
                        self.reset_match()
                    self._return_to_lobby()
        elif self.state == PLAYING:
            if now >= self.state_ends:
                self._time_up()
            elif self.coop and self.wave < self.waves:
                wave_time = self.rules["roundTime"] / self.waves
                if now >= self.state_ends - wave_time * (self.waves - self.wave):
                    self._start_wave()
        elif self.state == ENDED:
            if now >= self.state_ends:
                if self.finished and self.code:
                    self._return_to_lobby()
                else:
                    self._start_prep()

        for p in list(self.players.values()):
            self.advance_action(p, now, dt)
            self._update_player(p, now, dt)

        self._snap_acc += dt
        if self._snap_acc >= 1.0 / self.rules["snapshotRate"]:
            self._snap_acc %= 1.0 / self.rules["snapshotRate"]
            self._send_snapshot(now)
        self._me_acc += dt
        periodic = self._me_acc >= 0.5
        if periodic:
            self._me_acc = 0.0
        for p in self.players.values():
            if p.conn is not None and (p.me_dirty or periodic):
                p.me_dirty = False
                status = p.me(now)
                if p.eliminated and self.state == PLAYING:
                    status["teammates"] = {q.id: q.display_hp() for q in self.players.values()
                                           if q.alive and q.team == p.team and q.side == p.side}
                self.send(p, status)

    def _return_to_lobby(self) -> None:
        self.state, self.state_ends = WAITING, 0
        if self.code:
            # 准备房只保留真人，下一场按新的补位目标创建人机。
            for bot in list(self.players.values()):
                if bot.is_bot:
                    self._remove_bot(bot)
            self.broadcast({"t": "room", **self.room_info()})
        self.broadcast(self.round_msg())

    def _start_prep(self) -> None:
        for p in self.players.values():
            if p.next_zclass:
                p.zclass, p.next_zclass = p.next_zclass, None
            p.replacing_uid = None
        self.begin_match()
        self.hero_used = 0
        now = self.now
        self.round_no += 1
        self.state = PREP
        self.state_ends = now + self.rules["prepTime"]
        self.winner = ""
        self.survivor_id = 0
        self.start_count = 0
        self.cleared = False
        self.wave = 0
        self._sync_bots()
        # 每局随机挑两三个防守点让机器人抱团，火力集中才守得住；也让每一局的打法不一样
        holds = self.map.holds
        groups = max(1, min(len(holds), len(self.players) // 3))
        self.active_holds = random.sample(holds, groups) if holds else []
        for p in self.players.values():
            if p.brain is not None:
                p.brain.hold = None
        spawns = list(self.map.spawns_human)
        random.shuffle(spawns)
        for i, p in enumerate(self.players.values()):
            p.bonus = 0
            if p.is_bot:
                if p.zclass not in self.rules["bots"]["classes"]:
                    p.zclass = random.choice(self.rules["bots"]["classes"])
                p.loadout = [random.choice([w for w in items if w in self.rules["bots"]["weapons"]] or items[:1]) for items in self.cfg.slots]
            self.apply_kit(p)
            p.equip_protection(self.mode)
            p.become_human()
            self._place(p, spawns[i % len(spawns)])
        self.broadcast_info(self.players.values())
        self._broadcast_spawns(self.players.values())
        self.broadcast(self.round_msg())

    def _start_playing(self) -> None:
        now = self.now
        self.state = PLAYING
        self.begin_play()
        self.start_count = len(self.players)
        self.state_ends = now + self.rules["roundTime"]
        if self.coop:
            self._start_wave()
            return
        everyone = list(self.players.values())
        count, regulars = self._opening(self.start_count)
        # 尽量别让同一个人连着两局当母体
        fresh = [p for p in everyone if p.id not in self._last_mothers]
        pool = fresh if len(fresh) >= count else everyone
        mothers = random.sample(pool, count)
        self._last_mothers = {p.id for p in mothers}
        initial = mothers + random.sample([p for p in everyone if p.id not in self._last_mothers], regulars)
        # 6/8 人局按开局总人数给母体加血，其他档仍按初始人类数计算。
        self._mother_hp_count = self.start_count if self.start_count in (6, 8) else self.start_count - len(initial)
        for p in initial:
            p.become_zombie(now, mother=p.id in self._last_mothers, humans_alive=self._mother_hp_count)
            if p.brain is not None:
                p.brain.reset()
            self.broadcast({"t": "infect", "victim": p.id, "by": 0, "mother": p.mother})
        self.broadcast_info(initial)
        self.broadcast(self.round_msg())
        self._check_win()

    def _time_up(self) -> None:
        self._end_round("human")

    def _end_round(self, winner: str) -> None:
        if self.state != PLAYING:
            return
        self.state = ENDED
        self.state_ends = self.now + self.rules["endTime"]
        self.winner = winner
        for p in self.players.values():
            p.can_transform = False
            p.shield = p.ability_until = p.blink_count = 0
            p.me_dirty = True
            p.pending = p.motion = None
            if self.mode in ("infection", "coop"):
                if p.team == HUMAN and p.alive and self.rules['scoring'][self.mode]['survive']:
                    self.award(p, 'survive')
                if (winner == "human") == (p.team == HUMAN) and self.rules['scoring'][self.mode]['win']:
                    self.award(p, 'win')
        self.settle(winner)
        self.broadcast_info(self.players.values())
        self.broadcast(self.round_msg())

    def _check_win(self) -> None:
        if self.state != PLAYING:
            return
        humans = [p for p in self.players.values() if p.team == HUMAN and p.alive]
        if self.coop:
            if not any(not p.is_bot for p in humans):
                self._end_round("zombie")
            return
        # 普通击杀的感染体即使还在等重生，也有翻盘机会。
        zombies = [p for p in self.players.values() if p.team == ZOMBIE and not p.eliminated]
        if not humans:
            self._end_round("zombie")
            return
        if not zombies:
            self.cleared = any(q.eliminated for q in self.players.values())
            self._end_round("human")
            return
        eligible = len(humans) <= self.hero_tier["trigger"] and self.hero_used < self.hero_limit
        changed = []
        for p in humans:
            can_choose = eligible and not p.hero
            if p.can_transform != can_choose:
                p.can_transform = can_choose
                p.hero_decide_at = self.now + random.uniform(.65, 1.6)
                changed.append(p)
        if changed:
            self.broadcast_info(changed)
        survivor = humans[0].id if len(humans) == 1 and self.rules["heroes"]["infinite"] else 0
        if self.survivor_id != survivor:
            self.survivor_id = survivor
            self.broadcast(self.round_msg())

    def _update_player(self, p: Player, now: float, dt: float) -> None:
        # 先结算到期的换弹，避免人机看到空弹匣又重新开始换弹或切走武器。
        if p.reload_end and now >= p.reload_end:
            p.reload_end = 0.0
            ammo = p.ammo.get(p.reload_weapon)
            if ammo:
                need = self.cfg.weapons[p.reload_weapon]["mag"] - ammo[0]
                take = need if p.id == self.survivor_id else min(need, ammo[1])
                ammo[0] += take
                if p.id != self.survivor_id:      # 最后的幸存者备弹无限
                    ammo[1] -= take
            p.me_dirty = True
        if p.brain is not None and not p.motion:
            p.brain.update(self, now, dt)
        if p.team != ZOMBIE:
            if self.coop and self.state == PLAYING and not p.alive and now >= p.respawn_at:
                self._spawn_defender(p)
                self.broadcast_info([p])
                self._broadcast_spawns([p])
            return
        if p.alive:
            # 一段时间没挨打就慢慢回血
            regen = self.rules["zombieRegen"]
            if p.hp < p.max_hp and now - p.last_hurt > regen["delay"]:
                before = int(p.hp)
                p.hp = min(p.max_hp, p.hp + regen["perSecond"] * dt)
                if int(p.hp) // 50 != before // 50:
                    p.me_dirty = True
        elif not p.eliminated and self.state == PLAYING and now >= p.respawn_at:
            self._spawn_enemy(p)
            self.broadcast_info([p])
            self._broadcast_spawns([p])

    def _vacant_spawns(self, p: Player, spawns: list[list[float]]) -> list[list[float]]:
        """重生、中途加入时避开两队的活人。感染体出生点可能比参与人数少。"""
        free = [s for s in spawns if self._body_free(p, *s[:3])]
        if free:
            return free
        r = self.rules["player"]["radius"]
        height = self.rules["player"]["height"]
        for sx, sy, sz, *rest in spawns:
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                x, z = sx + dx, sz + dz
                if (self._body_free(p, x, sy, z) and self.map.ground_below(x, sy, z) == sy
                        and self.map.box_free(x-r, sy+0.002, z-r, x+r, sy+height, z+r)):
                    free.append([x, sy, z, *rest])
        return free or [s for s in self.map.spawns_human if self._body_free(p, *s[:3])] or spawns

    def _pick_zombie_spawn(self, p: Player) -> list[float]:
        """挑一个附近没有人类的丧尸出生点，免得刚重生就贴在别人脸上。"""
        humans = [p for p in self.players.values() if p.team == HUMAN and p.alive]
        spawns = self._vacant_spawns(p, self.map.spawns_zombie)
        safe = [s for s in spawns
                if all(math.hypot(h.x - s[0], h.z - s[2]) > 9.0 for h in humans)]
        near = [q for q in self.players.values() if q is not p and q.team == ZOMBIE and q.alive]
        spread = [s for s in safe if all(math.hypot(z.x - s[0], z.z - s[2]) > 2.5 for z in near)]
        return random.choice(spread or safe or spawns)

    def _broadcast_spawns(self, players) -> None:
        self.broadcast({"t": "spawn", "list": [
            [p.id, round(p.x, 2), round(p.y, 2), round(p.z, 2), round(p.yaw, 3), p.spawn_seq] for p in players]})

    def _send_snapshot(self, now: float) -> None:
        rows = []
        for p in self.players.values():
            rows.append([p.id, round(p.x, 3), round(p.y, 3), round(p.z, 3),
                         round(p.yaw, 3), round(p.pitch, 3), p.flags(now)])
        self.broadcast({"t": "s", "time": round(now, 3), "p": rows})

    # =================================================================
    # 处理客户端消息
    # =================================================================

    def on_kit(self, p, data):
        ids = data.get("loadout")
        if not isinstance(ids, list) or len(ids) != 3 or any(
                not isinstance(w, str) or w not in p.allowed_loadout or w not in self.cfg.slots[i]
                for i,w in enumerate(ids)):
            self.send(p, {"t":"kit", "text":"装备未解锁或槽位错误"})
            return
        choice = p.protection_choice()
        bio_suit, armor = data.get("bioSuit", choice["bioSuit"]), data.get("armor", choice["armor"])
        if not valid_protection(bio_suit, armor):
            self.send(p, {"t": "kit", "text": "请选择有效的防化服或护甲"})
            return
        p.room_loadout = ids[:]
        p.room_protection = {"bioSuit": bio_suit, "armor": armor}
        if self.state in (WAITING, PREP):
            self.apply_kit(p)
            p.equip_protection(self.mode)
            when = "已换装"
        else:
            when = {"coop":"下一波生效","tdm":"下次复活或下一局生效"}.get(self.mode,"下一小局生效")
        self.send(p, {"t":"kit", "text":when, "loadout":ids, **p.room_protection})

    def apply_kit(self,p):
        ids = p.room_loadout
        if not ids or p.is_bot:
            return
        if any(w not in p.allowed_loadout or w not in self.cfg.slots[i] for i,w in enumerate(ids)):
            p.room_loadout = None
            return
        if ids == p.loadout:
            return
        p.loadout = ids[:]
        p.weapon = ids[0]
        p.pending = None
        p.next_fire = 0
        p.refill_ammo()
        self.send(p, {"t":"gear","loadout":ids,"skins":p.skins,"zc":p.zclass,
                      "heroSources":self.hero_sources(),"ownedHeroes":sorted(p.owned_heroes),
                      "ownedZombies":sorted(p.owned_zombies)})
        self.broadcast_info([p])

    def handle(self, p: Player, kind: str, data: dict) -> None:
        handler = self._handlers.get(kind)
        if handler is not None:
            handler(p, data)

    def _body_free(self, p: Player, x: float, y: float, z: float) -> bool:
        """按站姿检查生成人物或起身所需空间。碰撞尺寸不受角色外观缩放影响。"""
        body = self.rules["player"]
        d = 2 * body["radius"]
        for q in self.players.values():
            if q is p or not q.alive or abs(q.x - x) >= d or abs(q.z - z) >= d:
                continue
            top = q.y + (body["crouchHeight"] if q.crouch else body["height"])
            if (y < top - 0.001 and y + body["height"] > q.y + 0.001
                    and (x - q.x)**2 + (z - q.z)**2 < d*d - 1e-8):
                return False
        return True

    def can_stand(self, p: Player) -> bool:
        return self._body_free(p, p.x, p.y, p.z)

    def clip_move(self, p: Player, x: float, y: float, z: float, crouch: bool) -> tuple[float, float, float]:
        """把两个人的半径相加，沿整段位移找第一次接触，飞扑和击退也不能穿人。"""
        body = self.rules["player"]
        h = body["crouchHeight"] if crouch else body["height"]
        d = 2 * body["radius"]
        dx, dy, dz = x - p.x, y - p.y, z - p.z
        a = dx*dx + dz*dz
        if a == 0 and dy == 0:
            return x, y, z
        left, right = min(x, p.x) - d, max(x, p.x) + d
        back, front = min(z, p.z) - d, max(z, p.z) + d
        stop = 1.0
        for q in self.players.values():
            if q is p or not q.alive or not left < q.x < right or not back < q.z < front:
                continue
            low = q.y - h
            high = q.y + (body["crouchHeight"] if q.crouch else body["height"])
            if min(p.y, y) >= high - 0.001 or max(p.y, y) <= low + 0.001:
                continue
            ox, oz = p.x - q.x, p.z - q.z
            # 从头顶落下，或起跳顶到别人的脚。沿顶面走出支撑范围后允许自然下落。
            if p.y >= high - 0.001 or p.y <= low + 0.001:
                edge = high if dy < 0 else low
                t = max(0.0, (edge - p.y) / dy)
                if t < stop and (ox + dx*t)**2 + (oz + dz*t)**2 < d*d - 1e-8:
                    if t == 0 and (ox + dx)**2 + (oz + dz)**2 >= d*d:
                        continue
                    stop = t
                # 若擦着顶面进入高度区间，之后还可能从侧面相撞。
            b = ox*dx + oz*dz
            if b >= -1e-10:  # 相切时能滑动，出生重叠时能退开
                continue
            disc = b*b - a*(ox*ox + oz*oz - d*d)
            if disc <= 0:
                continue
            t = max(0.0, (-b - math.sqrt(disc)) / a)
            # 侧面和端面在边缘相接，不能给侧面留出能斜穿的高度缝隙。
            if t >= stop or not low - 1e-9 <= p.y + dy*t <= high + 1e-9:
                continue
            # 客户端沿圆周滑动，两个上报点间的短弦可能切入很浅，终点仍须在外面。
            if (ox+dx)**2 + (oz+dz)**2 >= d*d and disc < a * (d*d - (d-0.02)**2):
                continue
            stop = t
        if stop == 1.0:
            return x, y, z
        return p.x + dx*stop, p.y + dy*stop, p.z + dz*stop

    def on_move(self, p: Player, data: dict) -> None:
        """客户端报告自己的位置。

        客户端先预测，服务端按实际位置复核人物碰撞，同时查有没有走得太快。
        用的是"里程额度"：额度随时间按最大速度增长，每条移动消息按走过的距离扣额度，
        额度不够说明超速了，把人拉回上一个合法位置。相比"距离 ÷ 两条消息的间隔"，
        这种算法不怕网络抖动把几条消息挤在一起送到。
        """
        now = self.now
        if not p.alive or p.motion or data.get("q") != p.spawn_seq:
            return
        pos = _vec3(data.get("p"))
        rot = data.get("r")
        if pos is None or not isinstance(rot, list) or len(rot) != 2:
            return
        try:
            yaw, pitch = float(rot[0]), float(rot[1])
            flags = int(data.get("f", 0))
        except (TypeError, ValueError, OverflowError):
            return
        if not (math.isfinite(yaw) and math.isfinite(pitch)):
            return

        dt = min(0.5, max(0.0, now - p.last_move))
        p.last_move = now
        speed = p.speed(now) * 1.3
        if p.ability_active(now, "leap"):
            speed += 16.0
        if now - p.last_hurt < 0.9:
            speed += 12.0            # 被子弹击退时会被推着走
        p.move_budget = min(p.move_budget + speed * dt, speed * 0.6 + 1.0)
        moved = math.hypot(pos[0] - p.x, pos[2] - p.z)
        if moved > p.move_budget + 0.5:
            p.spawn_seq += 1
            p.move_budget = 0.0
            p.move_input = (0.0, 0.0)
            self.send(p, {"t": "tp", "p": [p.x, p.y, p.z], "q": p.spawn_seq})
            return
        p.move_budget = max(0.0, p.move_budget - moved)

        lo, hi = self.map.min, self.map.max
        x = min(max(pos[0], lo[0]), hi[0])
        y = min(max(pos[1], lo[1]), hi[1] + 20.0)
        z = min(max(pos[2], lo[2]), hi[2])
        crouch = bool(flags & 2) or (p.crouch and not self.can_stand(p))
        nx, ny, nz = self.clip_move(p, x, y, z, crouch)
        if (nx, ny, nz) != (x, y, z):
            # 贴着别人跳起 / 下落时，水平方向被挡也要保留合法的垂直位移。
            if ny != y and (nx, nz) != (x, z):
                nx, ny, nz = self.clip_move(p, nx, y, nz, crouch)
            # 上台阶等动作在一条消息内完成，截断后的中间位置也必须能站下。
            body = self.rules["player"]
            r = body["radius"]
            h = body["crouchHeight"] if crouch else body["height"]
            if not self.map.box_free(nx-r, ny+0.002, nz-r, nx+r, ny+h, nz+r):
                nx, ny, nz = p.x, p.y, p.z
        if self.state == PLAYING and (abs(nx-p.x)+abs(nz-p.z) > .02 or abs(yaw-p.yaw) > .04):
            p.participated = True
        if p.hero_id == "falcon":
            # 新客户端明确报告按键方向，松键时不沿余速瞬移。旧客户端按实际位移推断。
            move = data.get("move", [nx-p.x, nz-p.z])
            if (isinstance(move, list) and len(move) == 2
                    and all(type(v) in (float, int) and -1.5 <= v <= 1.5 for v in move)):
                p.move_input = (move[0], move[1])
            else:
                p.move_input = (0.0, 0.0)
        p.x, p.y, p.z = nx, ny, nz
        p.yaw = yaw
        p.pitch = max(-1.56, min(1.56, pitch))
        p.ground = bool(flags & 1) or ny > y + 0.001
        p.crouch = crouch
        p.history.append((now, p.x, p.y, p.z, p.crouch))
        if math.dist((nx, ny, nz), (x, y, z)) > 0.002 or crouch != bool(flags & 2):
            # 序号使碰撞前仍在传输的位置失效。客户端保留视角及未被挡住的速度。
            p.spawn_seq += 1
            self.send(p, {"t": "tp", "p": [nx, ny, nz], "q": p.spawn_seq, "f": p.flags(now)})

    def on_switch(self, p: Player, data: dict) -> None:
        w = data.get("w")
        if p.hero or p.team != HUMAN or not p.alive or w not in p.loadout or w == p.weapon:
            return
        p.weapon = w
        p.pending = None
        p.reload_end = 0.0           # 换枪会打断换弹
        p.next_fire = max(p.next_fire, self.now + 0.25)
        p.me_dirty = True
        self.broadcast_info([p])

    def on_mark(self, p: Player, data: dict) -> None:
        if not p.alive or self.state not in (PREP, PLAYING) or self.now < p.mark_ready:
            return
        pos = _vec3(data.get("p"))
        if pos is None:
            return
        p.mark_ready = self.now + 2.0
        point = [round(min(max(v, a), b), 2) for v, a, b in zip(pos, self.map.min, self.map.max)]
        teammates = [q for q in self.players.values() if q.team == p.team and q.side == p.side]
        for q in teammates:
            self.send(q, {"t": "mark", "id": p.id, "p": point})
        if p.team == HUMAN:
            bots = [q for q in teammates if q.is_bot and q.alive and q.brain is not None]
            if bots:
                helper = min(bots, key=lambda q: math.dist((q.x, q.y, q.z), point))
                helper.brain.rally(self, point)

    def on_reload(self, p: Player, data: dict) -> None:
        self.start_reload(p)

    def start_reload(self, p: Player) -> bool:
        now = self.now
        if p.hero or p.team != HUMAN or not p.alive or now < p.reload_end:
            return False
        wcfg = self.cfg.weapons[p.weapon]
        if wcfg["slot"] == "melee":
            return False
        mag, reserve = p.ammo[p.weapon]
        if mag >= wcfg["mag"] or (reserve <= 0 and p.id != self.survivor_id):
            return False
        p.reload_end = now + wcfg["reload"]
        p.reload_weapon = p.weapon
        p.me_dirty = True
        return True

    def on_zclass(self, p: Player, data: dict) -> None:
        c = data.get("c")
        if not isinstance(c, str) or c not in self.cfg.zombies or c not in p.owned_zombies:
            return
        if p.team == HUMAN:
            p.zclass = c
            self.broadcast_info([p])
        else:
            # 只修改下一局的偏好。当前职业和技能冷却保留，包括断线重连。
            p.next_zclass = c

    def on_ability(self, p: Player, data: dict) -> None:
        direction = _vec3(data.get("d"))
        self.use_ability(p, normalize(direction) if direction else None)

    # =================================================================
    # 开枪
    # =================================================================

    def on_fire(self, p: Player, data: dict) -> None:
        if data.get("w", p.weapon) != p.weapon or (p.hero and data.get("w") != p.loadout[2]):
            return
        origin = _vec3(data.get("o"))
        dirs_raw = data.get("d")
        if origin is None or not isinstance(dirs_raw, list):
            return
        dirs = []
        for d in dirs_raw[:16]:
            v = _vec3(d)
            if v is not None:
                dirs.append(normalize(v))
        try:
            render_time = float(data.get("rt", self.now))
        except (TypeError, ValueError, OverflowError):
            render_time = self.now
        if dirs:
            if self.cfg.weapons[p.weapon]['slot'] == "melee":
                self.start_knife(p, data.get("heavy") is True, dirs[0])
            else:
                self.shoot(p, origin, dirs, render_time)

    def _targets_enemy(self, p: Player, target: Player) -> bool:
        return target.team == ZOMBIE

    def _apply_hit(self, target: Player, shooter: Player, damage: float, head: bool,
                   kx: float, kz: float, wid: str) -> None:
        self._damage_zombie(target, shooter, damage, head, kx, kz, wid)

    def shoot(self, p: Player, origin: tuple[float, float, float],
              dirs: list[tuple[float, float, float]], render_time: float) -> bool:
        """一次开火（霰弹枪一次有好几颗弹丸）。真人和机器人都走这里。"""
        now = self.now
        if p.hero or p.team != HUMAN or not p.alive or now < p.reload_end or p.weapon not in p.loadout:
            return False
        wid = p.weapon
        w = self.cfg.weapons[wid]
        if w["slot"] == "melee":
            return bool(dirs) and self.start_knife(p, False, normalize(dirs[0]))
        # 射速检查：允许消息提前 0.2 秒到（网络抖动），但长期平均不能超过枪的射速
        tolerance = 0.2
        if now + tolerance < p.next_fire:
            return False
        ammo = p.ammo[wid]
        if ammo[0] <= 0:
            p.me_dirty = True
            return False
        p.next_fire = max(p.next_fire, now - tolerance) + 60.0 / w["rpm"]
        ammo[0] -= 1
        p.me_dirty = True

        # 枪口位置以服务端记录的为准，客户端报的只在差不多的情况下才采用
        eye = p.eye()
        if math.dist(origin, eye) > 2.5 or not self.map.line_of_sight(eye, origin):
            origin = eye
        dirs = [normalize(d) for d in dirs[: w["pellets"]]]
        # 延迟补偿：把靶子倒带回开枪者当时看到的时刻，最多倒 lagCompMax 秒
        rewind = min(now, max(now - self.rules["lagCompMax"], render_time))

        burst = self.rules["dragonBurst"] if wid == "tianlong" and self.mode in ("infection","coop") else None
        targets = []
        if self.state == PLAYING:
            p.participated = True
            hb = self.rules["hitbox"]
            for z in self.players.values():
                if z.alive and self._targets_enemy(p, z):
                    zx, zy, zz, zcrouch = z.pos_at(rewind)
                    s = z.scale()
                    drop = hb["crouchDrop"] * s if zcrouch else 0.0
                    targets.append((z, zx, zy, zz, hb["bodyRadius"] * s, hb["bodyTop"] * s - drop,
                                    hb["headRadius"] * s, hb["headY"] * s - drop))

        # 同一次射击的全部弹丸用同一倍率。近战击杀也计层，但近战伤害不吃加成。
        base_damage = self.rules["tdm"]["damage"].get(wid, w["damage"]) if p.side else w["damage"]
        # 生化固定加成只读当前装备，不写入个人击杀层数，也不占用其上限。
        fixed_bonus = w["bioBonus"] if self.mode == "infection" else 0
        dmg_mul = 1 + (0 if p.side else (p.bonus + fixed_bonus) / 100)
        ends = []
        hits: dict[int, list] = {}      # 目标 id → [目标, 伤害, 是否爆头, 击退x, 击退z]
        for d in dirs:
            wall = self.map.raycast(origin, d, w["range"])
            best_t = wall
            best = None
            best_head = False
            for z, zx, zy, zz, body_r, body_top, head_r, head_y in targets:
                t_head = ray_sphere(origin, d, (zx, zy + head_y, zz), head_r)
                t_body = ray_cylinder_y(origin, d, zx, zz, body_r, zy, zy + body_top)
                if burst and t_head is None and t_body is None and burst["extraWidth"]:
                    width = burst["extraWidth"]
                    if self.map.line_of_sight(origin, (zx,zy+body_top*.65,zz)):
                        t_body = ray_cylinder_y(origin,d,zx,zz,body_r+width,zy,zy+head_y+head_r+width)
                is_head = t_head is not None and (t_body is None or t_head < t_body)
                t = t_head if is_head else t_body
                if t is not None and t < best_t:
                    best_t, best, best_head = t, z, is_head
            ends.append([round(origin[0] + d[0] * best_t, 2), round(origin[1] + d[1] * best_t, 2),
                         round(origin[2] + d[2] * best_t, 2)])
            if burst and best_t < w["range"] and burst["burstRadius"] and burst["burstDamage"]:
                center = tuple(a+b*max(0,best_t-.04) for a,b in zip(origin,d))
                for q,x,y,z,_,top,_,_ in targets:
                    if q is best:
                        continue
                    chest = (x,y+top*.7,z)
                    radius = burst["burstRadius"]
                    distance = math.dist(center,chest)
                    if distance < radius and self.map.line_of_sight(center,chest):
                        rec = hits.setdefault(q.id,[q,0.,False,0.,0.])
                        rec[1] += burst["burstDamage"]*(1-distance/radius)
            if best is None:
                continue
            # 距离衰减：falloffStart 以内满伤害，到 falloffEnd 线性降到 falloffMin
            if best_t <= w["falloffStart"]:
                fall = 1.0
            elif best_t >= w["falloffEnd"]:
                fall = w["falloffMin"]
            else:
                k = (best_t - w["falloffStart"]) / (w["falloffEnd"] - w["falloffStart"])
                fall = 1.0 + (w["falloffMin"] - 1.0) * k
            dmg = base_damage * fall * dmg_mul * (w["headMul"] if best_head else 1.0)
            h_len = math.hypot(d[0], d[2]) or 1.0
            rec = hits.setdefault(best.id, [best, 0.0, False, 0.0, 0.0])
            rec[1] += dmg
            rec[2] = rec[2] or best_head
            rec[3] += d[0] / h_len * w["knockback"] * fall
            rec[4] += d[2] / h_len * w["knockback"] * fall

        self.broadcast({"t": "shot", "id": p.id, "w": wid,
                        "o": [round(origin[0], 2), round(origin[1], 2), round(origin[2], 2)], "e": ends},
                       exclude=None if wid == "tianlong" else p)
        for z, dmg, head, kx, kz in hits.values():
            self._apply_hit(z, p, dmg, head, kx, kz, wid)
        return True

    def _damage_zombie(self, z: Player, shooter: Player, dmg: float, head: bool,
                       kx: float, kz: float, wid: str, heavy=False) -> None:
        if self.state != PLAYING or not z.alive:
            return
        now = self.now
        zc = z.zcfg()
        if z.ability_active(now, "ironhide") or z.ability_active(now, "brute"):
            dmg *= zc["ability"]["damageMul"]
            kx *= zc["ability"]["knockbackMul"]
            kz *= zc["ability"]["knockbackMul"]
        if z.ability_active(now, "cloak"):
            z.ability_until = now       # 挨打就现形
        dmg = min(dmg, z.hp)
        z.hp -= dmg
        z.last_hurt = now
        z.me_dirty = True
        # 击退：按丧尸的抗性缩放；腾空时更容易被打飞（跳起来扑人的丧尸会被轰回去）
        resist = zc["kbResist"] * (1.5 if not z.ground else 1.0)
        kx, kz = kx * resist, kz * resist
        k_len = math.hypot(kx, kz)
        if k_len > 9.0:
            kx, kz = kx / k_len * 9.0, kz / k_len * 9.0
        slow = self.cfg.weapons[wid]["slow"]
        z.slow_until = max(z.slow_until, now + slow)

        gained = self.award_damage(shooter, dmg)

        killed = z.hp <= 0
        blade = self.cfg.weapons[wid]["slot"] == "melee"
        finish = blade and (self.rules["knife"]["finish"] == "any" or heavy)
        eliminated = killed and (shooter.hero or finish) and self.mode == "infection"
        self.send(shooter, {"t": "hit", "target": z.id, "dmg": round(dmg), "head": head, "kill": killed,
                            "eliminated": eliminated,
                            "p": [round(z.x, 2), round(z.y + 1.5 * z.scale(), 2), round(z.z, 2)]})
        if killed:
            z.hp = 0
            z.alive = False
            z.ability_until = 0
            z.pending = z.motion = None
            z.deaths += 1
            z.eliminated = eliminated
            z.respawn_at = 0.0 if z.eliminated else now + self.rules["zombieRespawn"]
            bonus = self.rules["bulletBonus"]
            shooter.bonus = min(bonus["cap"], shooter.bonus + bonus["perKill"])
            shooter.kills += 1
            self.award(shooter, "kill")
            if z.eliminated:
                self.award(shooter, "elimination")
            self.broadcast({"t": "kill", "victim": z.id, "by": shooter.id, "w": wid, "head": head,
                            "eliminated": z.eliminated})
            self.broadcast_info([z, shooter])
            if z.eliminated:
                self._check_win()
        else:
            if z.brain is not None:
                z.brain.on_knockback(math.hypot(kx, kz), now, kx, kz)
            self.send(z, {"t": "hurt", "by": shooter.id, "dmg": round(dmg),
                          "kb": [round(kx, 2), round(kz, 2)], "slow": slow})
            if gained:
                self.broadcast_info([shooter])

    # =================================================================
    # 丧尸抓人
    # =================================================================

    def on_attack(self, p: Player, data: dict) -> None:
        d = _vec3(data.get("d"))
        if (d is None or p.team != ZOMBIE or not p.alive or p.pending or self.state != PLAYING
                or self.now < p.attack_ready - .04):
            return
        atk = self.cfg.attack
        start = max(self.now, p.attack_ready)
        hit = start + atk['windup']
        p.pending = ("claw", hit, hit+atk['active'], normalize(d))
        p.attack_ready = start + atk["cooldown"] * p.zcfg()["cooldownMul"]
        p.participated = True
        if p.ability_active(self.now, "cloak"):
            p.ability_until = self.now
        self.broadcast({"t":"atk", "id":p.id}, exclude=p)

    def zombie_attack(self, p: Player, d: tuple[float, float, float], announce: bool = True, resolving=False) -> bool:
        """丧尸挥爪。打中的判定：距离够近、大致在面前、中间没有墙。返回有没有抓到人。

        announce=False 给机器人用：它们在前摇开始时就已经广播过挥爪动作了。
        """
        now = self.now
        if p.team != ZOMBIE or not p.alive or (not resolving and now < p.attack_ready - 0.05):
            return False
        atk = self.cfg.attack
        if not resolving:
            p.attack_ready = now + atk["cooldown"] * p.zcfg()["cooldownMul"]
        if p.ability_active(now, "cloak"):
            p.ability_until = now       # 出手就现形
        if announce:
            self.broadcast({"t": "atk", "id": p.id}, exclude=p)
        if self.state != PLAYING:
            return False
        reach = atk["range"] * p.scale() + 0.35       # 多给一点，抵消双方位置的网络误差
        h_len = math.hypot(d[0], d[2])
        fx, fz = (d[0] / h_len, d[2] / h_len) if h_len > 1e-6 else (-math.sin(p.yaw), -math.cos(p.yaw))
        eye = p.eye()
        victim = None
        victim_dist = 1e9
        for h in self.players.values():
            if h.team != HUMAN or not h.alive:
                continue
            dx, dz = h.x - p.x, h.z - p.z
            dist = math.hypot(dx, dz)
            if dist > reach or abs(h.y - p.y) > atk["heightTolerance"]:
                continue
            # 给贴身目标半径留出容差，仍不能抓到背后的人。
            if dx * fx + dz * fz < max(0, dist * atk["arcCos"] - .18):
                continue
            if not self.map.line_of_sight(eye, h.chest()):
                continue
            if dist < victim_dist:
                victim, victim_dist = h, dist
        if victim is None:
            return False
        p.participated = True
        if self.coop and now < victim.shield_until:
            return False
        if victim.bio_ready and not victim.hero:
            # 抵挡也算本次挥爪已经命中，结束有效帧，避免同一爪紧接着造成感染。
            victim.bio_ready = False
            victim.me_dirty = True
            if self.coop:
                victim.shield_until = now + 0.5
            block = {"t": "bioBlock", "victim": victim.id, "by": p.id}
            self.send(victim, block)
            self.send(p, block)
            return True
        if self.coop:
            self._hurt_defender(victim, p)
        elif victim.hero:
            self._hurt_hero(victim, p)
        else:
            self.infect(victim, p)
        return True

    def infect(self, victim: Player, attacker: Player) -> None:
        if (self.mode != "infection" or victim.team != HUMAN or not victim.alive or victim.hero or attacker.team != ZOMBIE
                or not attacker.alive or self.state != PLAYING):
            return
        victim.become_zombie(self.now, mother=False)
        if victim.brain is not None:
            victim.brain.reset()
        attacker.infects += 1
        self.award(attacker, "infect")
        self.gain_infection(attacker)
        # 仅真实感染触发。开局母体、重生和中途补位均不经过此处。
        changed = [victim, attacker]
        bonus = self.rules["bulletBonus"]
        if bonus["perInfection"]:
            for p in self.players.values():
                if p.team == HUMAN and p.alive and p.bonus < bonus["cap"]:
                    p.bonus = min(bonus["cap"], p.bonus + bonus["perInfection"])
                    changed.append(p)
        self.broadcast({"t": "infect", "victim": victim.id, "by": attacker.id})
        self.broadcast_info(changed)
        self._check_win()
