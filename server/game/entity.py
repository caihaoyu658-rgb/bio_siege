"""玩家实体。真人和机器人用的是同一个类，区别只是 conn 有没有、brain 有没有。"""
from __future__ import annotations

import math
from collections import Counter, deque
from typing import TYPE_CHECKING

from .config import ARMOR, DEFAULT_PROTECTION

if TYPE_CHECKING:
    from .bots import BotBrain
    from .config import Config

HUMAN, ZOMBIE = 0, 1

# 快照里 flags 的各个位
F_GROUND = 1
F_CROUCH = 2
F_DEAD = 4
F_CLOAK = 8
F_FRENZY = 16
F_IRONHIDE = 32
F_RELOAD = 64
F_SLOW = 128
F_LOW_HP = 256


class Player:
    def __init__(self, pid: int, name: str, conn, cfg: "Config"):
        self.id = pid
        self.name = name
        self.conn = conn                 # 真人的网络连接；机器人是 None
        self.brain: "BotBrain | None" = None
        self.seat = 0  # 私房的座号从 1 开始。公开房和守卫模式的敌军不占准备房席位。
        self.bot_difficulty: str | None = None
        self.cfg = cfg
        self.player_id = f"B{pid:02d}" if conn is None else f"G{pid}"
        self.human_id = 'swat'
        self.skins = {}
        self.styles = {k: v['style'] for k, v in getattr(cfg, 'economy', {}).get('items', {}).items() if 'style' in v}
        self.style = 'fine'
        self.owned_heroes = {'guardian', 'dash', 'falcon'}
        self.owned_zombies = set(cfg.zombie_order)
        self.next_zclass = None
        self.replacing_uid = None
        self.can_transform = False
        self.hero_id = ''
        self.hero_decide_at = 0.0
        self.blink_count = 0
        self.shield = 0.0
        self.hero_dmg_acc = 0.0
        self.contributions = Counter()
        self.initial_score = 0
        self.initial_contributions = Counter()
        self.participated = False
        self.joined_play = 0.0
        self.level = 1
        self.round_infects = 0
        self.pending = None
        self.motion = None

        self.team = HUMAN
        self.side = ""  # 枪战中红蓝双方都使用人类角色
        self.deaths = 0
        self.zclass = cfg.zombie_order[0]   # 玩家选的丧尸类型（被感染后变成它）
        self.mother = False
        self.hero = False
        self.eliminated = False
        self.bonus = 0  # 本回合个人子弹增伤百分比，与跨回合累计击杀数分开
        self.alive = True
        self.hp = 100.0
        self.max_hp = 100.0

        self.x = self.y = self.z = 0.0
        self.yaw = self.pitch = 0.0
        self.ground = True
        self.crouch = False
        # 每次被服务端强制挪位置（出生、重生）就加一。客户端发移动消息时带上自己知道的序号，
        # 序号对不上的消息直接丢掉——那是它还没收到"你被挪走了"之前发的旧位置。
        self.spawn_seq = 0
        self.last_move = 0.0
        self.move_input = (0.0, 0.0)    # 最近的水平移动输入，世界坐标系，独立于瞄准方向
        self.move_budget = 0.0           # 还能走多少米（见 Room.on_move 的速度检查）
        self.dmg_acc = 0.0               # 累计造成的伤害，每满一截换 1 分
        # 最近 1 秒的位置记录，延迟补偿用：(时间, x, y, z, 是否蹲着)
        self.history: deque[tuple[float, float, float, float, bool]] = deque(maxlen=40)

        self.allowed_loadout = set(cfg.weapons)
        self.room_loadout = None
        # 账号偏好、房内预选与本条命的剩余防护相互独立。
        self.bio_suit = DEFAULT_PROTECTION["bioSuit"]
        self.armor = DEFAULT_PROTECTION["armor"]
        self.room_protection = None
        self.wearing_suit = self.bio_ready = False
        self.worn_armor = "none"
        self.armor_points = 0
        self.loadout = cfg.loadout()
        self.weapon = self.loadout[0]
        self.ammo: dict[str, list[int]] = {}
        self.next_fire = 0.0
        self.reload_end = 0.0
        self.reload_weapon = ""

        self.attack_ready = 0.0
        self.ability_ready = 0.0
        self.ability_until = 0.0
        self.slow_until = 0.0
        self.last_hurt = -100.0
        self.respawn_at = 0.0
        self.shield_until = 0.0
        self.mark_ready = 0.0

        self.kills = 0
        self.infects = 0
        self.score = 0
        self.me_dirty = True     # 自己的状态（血量、弹药）变了，下一帧要单独发给他

    # ---------- 状态切换 ----------

    @property
    def is_bot(self) -> bool:
        return self.conn is None

    def zcfg(self) -> dict:
        return self.cfg.zombies[self.zclass]

    def refill_ammo(self) -> None:
        self.ammo = {w: [self.cfg.weapons[w]["mag"], self.cfg.weapons[w]["reserve"]] for w in self.loadout}
        self.reload_end = 0.0
        self.me_dirty = True

    def protection_choice(self) -> dict:
        return self.room_protection or {"bioSuit": self.bio_suit, "armor": self.armor}

    def equip_protection(self, mode: str) -> None:
        choice = self.protection_choice()
        self.wearing_suit = self.bio_ready = mode in ("infection", "coop") and choice["bioSuit"]
        self.worn_armor = choice["armor"] if mode in ("tdm", "defuse") else "none"
        self.armor_points = ARMOR[self.worn_armor]["points"]
        self.me_dirty = True

    def take_seat(self, old: "Player", now: float) -> None:
        """接手场上状态。账号、装备、得分、持有权限与个人增伤仍归各自所有。"""
        self.teleport(old.x, old.y, old.z, old.yaw, now)
        self.weapon = self.loadout[0]
        self.refill_ammo()
        for attr in ("team", "side", "hp", "max_hp", "alive", "mother", "eliminated", "level",
                     "round_infects", "hero", "hero_id", "can_transform", "hero_decide_at",
                     "shield", "shield_until", "ability_ready", "ability_until", "attack_ready",
                     "respawn_at", "next_fire", "slow_until", "last_hurt", "mark_ready",
                     "pitch", "ground", "crouch", "blink_count",
                     "wearing_suit", "bio_ready", "worn_armor", "armor_points"):
            setattr(self, attr, getattr(old, attr))
        if self.team == ZOMBIE:
            # 已变异的席位本局保持职业，避免切换职业刷新技能和母体血量。
            self.next_zclass, self.zclass = self.zclass, old.zclass
        for ours, theirs in zip(self.loadout, old.loadout):
            if old.weapon == theirs:
                self.weapon = ours
            if old.reload_weapon == theirs and old.reload_end > now:
                self.reload_weapon, self.reload_end = ours, old.reload_end
            if theirs not in old.ammo:
                continue
            old_cfg = self.cfg.weapons[theirs]
            for i, key in enumerate(("mag", "reserve")):
                # 不继承对方的装备，按相同槽位剩余弹药比例折算。
                if old_cfg[key]:
                    self.ammo[ours][i] = self.ammo[ours][i] * old.ammo[theirs][i] // old_cfg[key]
        if self.hero:
            self.weapon = self.loadout[2]
            self.reload_end = 0
            self.reload_weapon = ""
        self.me_dirty = True

    def become_human(self) -> None:
        self.team = HUMAN
        self.hero_id = ''
        self.blink_count = 0
        self.can_transform = False
        self.shield = self.attack_ready = 0
        self.pending = self.motion = None
        self.round_infects = 0
        self.level = 1
        self.mother = False
        self.hero = self.eliminated = False
        self.alive = True
        self.max_hp = self.hp = float(self.cfg.rules["human"]["hp"])
        self.ability_until = self.slow_until = 0.0
        self.ability_ready = 0.0
        self.weapon = self.loadout[0]
        self.next_fire = self.respawn_at = 0.0
        self.shield_until = 0.0
        self.last_hurt = -100.0
        self.refill_ammo()

    def become_zombie(self, now: float, mother: bool, humans_alive: int = 0) -> None:
        levels = self.cfg.rules["zombieLevels"]
        if self.team != ZOMBIE or not levels["keepOnRespawn"]:
            self.level = 1
            self.round_infects = 0
        self.pending = self.motion = None
        self.hero_id = ''
        self.blink_count = 0
        self.can_transform = False
        self.shield = 0.0
        self.team = ZOMBIE
        self.wearing_suit = self.bio_ready = False
        self.mother = mother
        self.hero = self.eliminated = False
        self.alive = True
        hp = float(self.zcfg()["hp"])
        if mother:
            m = self.cfg.mother
            hp = hp * m["hpMul"] + m["hpPerHuman"] * humans_alive
        self.max_hp = self.hp = hp + levels['steps'][self.level - 1]['bonus']
        self.ability_until = self.slow_until = 0.0
        self.ability_ready = now + 3.0
        self.attack_ready = now + 0.8    # 刚变身的一瞬间不能马上抓人
        self.reload_end = 0.0
        self.respawn_at = 0.0
        self.last_hurt = -100.0
        self.me_dirty = True

    def teleport(self, x: float, y: float, z: float, yaw: float, now: float) -> None:
        self.x, self.y, self.z, self.yaw = x, y, z, yaw
        self.pitch = 0.0
        self.ground = True
        self.crouch = False
        self.spawn_seq += 1
        self.last_move = now
        self.move_input = (0.0, 0.0)
        self.move_budget = 0.0
        self.history.clear()
        self.history.append((now, x, y, z, False))

    # ---------- 查询 ----------

    def ability_active(self, now: float, ability_id: str) -> bool:
        return (self.team == ZOMBIE and now < self.ability_until
                and self.zcfg()["ability"]["id"] == ability_id)

    def speed(self, now: float) -> float:
        """当前允许的最大水平速度（米/秒）。服务端用它检查移动消息、驱动机器人。"""
        base = self.cfg.rules["player"]["speed"]
        if self.team == HUMAN:
            spec = self.cfg.rules["heroes"]["classes"][self.hero_id] if self.hero else self.cfg.weapons[self.weapon]
            v = base * spec["speedMul"]
            if self.armor_points:
                v *= 1 - ARMOR[self.worn_armor]["speedPenalty"] / 100
        else:
            zc = self.zcfg()
            v = zc["speed"]
            if self.mother:
                v *= self.cfg.mother["speedMul"]
            if self.ability_active(now, 'frenzy') or self.ability_active(now, 'brute'):
                v *= zc["ability"]["speedMul"]
            if now < self.slow_until:
                v *= 0.55
        if self.crouch:
            v *= self.cfg.rules["player"]["crouchSpeedMul"]
        return v

    def knife_reach(self, kind: str) -> float:
        rules = self.cfg.rules
        base = rules["knife"][kind]["range"]
        if not self.hero:
            return base
        spec = rules["heroes"]["classes"][self.hero_id]
        if self.hero_id == "falcon":
            base = self.cfg.attack["range"] * spec["rangeMul"]
        return base + spec["reachBonus"]

    def scale(self) -> float:
        if self.team != ZOMBIE:
            return 1.0
        s = self.zcfg()["scale"]
        return s * self.cfg.mother["scale"] if self.mother else s

    def eye(self) -> tuple[float, float, float]:
        r = self.cfg.rules["player"]
        h = r["crouchEye"] if self.crouch else r["eye"]
        return (self.x, self.y + h * self.scale(), self.z)

    def chest(self) -> tuple[float, float, float]:
        return (self.x, self.y + (0.7 if self.crouch else 1.1) * self.scale(), self.z)

    def pos_at(self, t: float) -> tuple[float, float, float, bool]:
        """t 时刻这个人在哪（在历史记录里线性插值）。延迟补偿的核心。

        开枪的人看到的画面比服务器慢一点（网络延迟 + 客户端为了平滑故意晚 0.1 秒显示别人），
        所以判定时要把靶子"倒带"回开枪者当时看到的位置，不然瞄得再准也会打空。
        """
        hist = self.history
        if not hist or t >= hist[-1][0]:
            return (self.x, self.y, self.z, self.crouch)
        prev = hist[0]
        if t <= prev[0]:
            return (prev[1], prev[2], prev[3], prev[4])
        for cur in hist:
            if cur[0] >= t:
                span = cur[0] - prev[0]
                k = (t - prev[0]) / span if span > 1e-6 else 1.0
                return (prev[1] + (cur[1] - prev[1]) * k,
                        prev[2] + (cur[2] - prev[2]) * k,
                        prev[3] + (cur[3] - prev[3]) * k,
                        cur[4])
            prev = cur
        return (self.x, self.y, self.z, self.crouch)

    def flags(self, now: float) -> int:
        f = 0
        if self.ground:
            f |= F_GROUND
        if self.crouch:
            f |= F_CROUCH
        if not self.alive:
            f |= F_DEAD
        if self.team == ZOMBIE:
            if self.alive and 0 < self.hp <= 500:
                f |= F_LOW_HP
            if now < self.ability_until:
                aid = self.zcfg()["ability"]["id"]
                if aid == "cloak":
                    f |= F_CLOAK
                elif aid == "frenzy":
                    f |= F_FRENZY
                elif aid in ("ironhide", "brute"):
                    f |= F_IRONHIDE
            if now < self.slow_until:
                f |= F_SLOW
        elif now < self.reload_end:
            f |= F_RELOAD
        return f

    def info(self) -> dict:
        """不常变的信息（名字、阵营、分数），变了才广播。"""
        role = self.zclass if self.team == ZOMBIE else (self.hero_id or self.human_id)
        return {
            "playerId": str(self.player_id), "human": self.human_id, "heroId": self.hero_id,
            "skins": self.skins, "style": self.styles.get(role, self.style), "level": self.level,
            "canTransform": self.can_transform,
            "id": self.id, "name": self.name, "team": self.team, "zc": self.zclass,
            "side": self.side, "deaths": self.deaths, "shieldUntil": self.shield_until,
            "mother": self.mother, "w": self.weapon, "alive": self.alive, "bot": self.is_bot,
            "hero": self.hero, "eliminated": self.eliminated, "bonus": self.bonus,
            "kills": self.kills, "infects": self.infects, "score": self.score,
            "maxHp": round(self.max_hp),
        }

    def display_hp(self) -> int:
        return max(1, round(self.hp)) if self.hp > 0 and self.alive else 0

    def me(self, now: float) -> dict:
        """只有本人关心的信息：血量、弹药、技能冷却。"""
        mag, res = self.ammo.get(self.weapon, [0, 0])
        return {
            "t": "me", "hp": self.display_hp(), "maxHp": round(self.max_hp),
            "bioSuit": self.wearing_suit, "bioReady": self.bio_ready,
            "armor": self.worn_armor, "armorPoints": math.ceil(self.armor_points),
            "shield": round(self.shield) if self.ability_until > now else 0,
            "w": self.weapon, "mag": mag, "res": res, "ammo": self.ammo,
            "reload": round(max(0.0, self.reload_end - now), 2),
            "attack": round(max(0.0, (self.attack_ready if self.team == ZOMBIE else self.next_fire) - now), 2),
            "abl": round(max(0.0, self.ability_ready - now), 2),
            "ablOn": round(max(0.0, self.ability_until - now), 2),
            "blinkCount": self.blink_count,
            "respawn": round(max(0.0, self.respawn_at - now), 2) if not self.alive else 0,
        }
