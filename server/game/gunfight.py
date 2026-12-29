"""红蓝团队枪战。空缺时按配置补位，关闭补位即为纯真人枪战。双方均使用人类角色，side 只用于区分红蓝队。"""
import math
import random

from .config import ARMOR
from .entity import Player
from .room import Room, WAITING, PREP, PLAYING


class GunfightRoom(Room):
    mode = "tdm"
    single_life = False
    round_duration = None

    def __init__(self, gmap, cfg, next_id, bot_fill=0, *, difficulty="normal", code="", **kwargs):
        super().__init__(gmap, cfg, next_id, bot_fill, mode=self.mode, difficulty=difficulty, code=code, **kwargs)
        self.matches_started = 0
        self.limits = self.rules["tdm"]
        self.scores = {"blue": 0, "red": 0}

    def round_msg(self):
        return {**super().round_msg(), "scores": self.scores.copy()}

    def _balance(self):
        return sum(1 if p.side == "blue" else -1 for p in self.players.values())

    def join(self, p: Player):
        # 同阵营接棒，真人数量差优先压到 1，避免所有真人都在一边。
        old = None
        bots = [q for q in self.players.values() if q.is_bot]
        if bots and len(self.players) >= self.bot_fill:
            real_gap = sum(1 if q.side == "blue" else -1 for q in self.players.values() if not q.is_bot)
            preferred = "blue" if real_gap < 0 else "red" if real_gap > 0 else None
            old = max(bots, key=lambda q: (
                bool(p.player_id and q.replacing_uid == p.player_id),
                q.side == preferred, self.single_life and q.alive, not q.alive or self.now-q.last_hurt > 2,
                not q.pending and not q.motion))
            p.side = old.side
        else:
            p.side = self._smaller_side()
        super().join(p, replace=old)

    def _smaller_side(self):
        gap = self._balance()
        if not gap:
            return "red" if self.matches_started % 2 == 0 and self.matches_started else "blue"
        return "blue" if gap < 0 else "red"

    def leave(self, p: Player):
        super().leave(p)
        if self.players and self.bot_fill and self.state == PLAYING:
            self._sync_bots()
        if not self.players:
            self.matches_started = 0
            return
        if self.code and self.state == WAITING:
            return
        if self.code and self.state == PREP and len({q.side for q in self.players.values()}) < 2:
            # 倒计时中有人退出且没有人机替补，退回准备房让玩家自行选队。
            self.reset_match()
            self._return_to_lobby()
            return
        if len(self.players) < 2:
            self.reset_match()
            self.state = WAITING
            self.state_ends = 0
            self.winner = ""
            self._reset_players()
            self.broadcast(self.round_msg())
        elif self.state in (WAITING, PREP) and abs(self._balance()) > 1:
            self._reset_players()

    def _spawn_defender(self, p):
        if not p.side:
            p.side = self._smaller_side()
        self.apply_kit(p)
        p.become_human()
        p.equip_protection(self.mode)
        p.hp = p.max_hp = self.limits["hp"]
        blue = p.side == "blue"
        points = self.map.spawns_human if blue else self.map.spawns_zombie
        home = self.map.data.get("bases", {}).get(p.side) or [s for s in points if (s[2] > 0) == blue]
        free = self._vacant_spawns(p, home or points)
        enemies = [q for q in self.players.values() if q.side != p.side and q.alive]
        safe = [s for s in free if all(math.hypot(q.x-s[0], q.z-s[2]) >= 10 for q in enemies)]
        x, y, z = random.choice(safe or free)[:3]
        self._place(p, [x, y, z, math.atan2(x, z)])
        if self.state == PLAYING:
            p.shield_until = self.now + max(1, self.limits["spawnShield"])

    def _reset_players(self):
        self.scores = {"blue": 0, "red": 0}
        # 人数为奇数时由补位队员承担人数差，每局轮换较大队。
        gap = self._balance()
        if len(self.players) % 2 and abs(gap) == 1 and self.matches_started:
            larger = "blue" if gap > 0 else "red"
            if larger != ("blue" if self.matches_started % 2 else "red"):
                extra = next((q for q in self.players.values() if q.is_bot and q.side == larger), None)
                if extra:
                    extra.side = "red" if larger == "blue" else "blue"
                    gap = -gap
        for p in sorted(reversed(self.players.values()), key=lambda q: not q.is_bot):
            if abs(gap) <= 1:
                break
            if self.code and not p.is_bot:
                # 私房只调动人机，保留好友的选队结果。
                break
            if p.side == ("blue" if gap > 0 else "red"):
                p.side = "red" if gap > 0 else "blue"
                gap += -2 if gap > 0 else 2
        for p in self.players.values():
            p.replacing_uid = None
            p.kills = p.deaths = p.bonus = p.mark_ready = 0
            self._spawn_defender(p)
        self.broadcast_info(self.players.values())
        self._broadcast_spawns(self.players.values())

    def _start_prep(self):
        if not self.real_count() or max(len(self.players), self.bot_fill) < 2:
            return
        self.begin_match()
        self.matches_started += 1
        self.limits = self.rules["tdm"]
        self._sync_bots()
        self.round_no += 1
        self.state = PREP
        self.state_ends = self.now + max(5, min(10, self.limits["prepTime"]))
        self.winner = ""
        self._reset_players()
        self.broadcast(self.round_msg())

    def _start_playing(self):
        self.state = PLAYING
        self.begin_play()
        for p in self.players.values():
            p.shield_until = self.now + max(1, self.limits["spawnShield"])
        self.broadcast_info(self.players.values())
        self.state_ends = self.now + (self.round_duration or self.limits["duration"])
        self.broadcast(self.round_msg())

    def _time_up(self):
        diff = self.scores["blue"] - self.scores["red"]
        self._end_round("blue" if diff > 0 else "red" if diff < 0 else "draw")

    def _check_win(self):
        if self.bot_fill and len(self.players) < self.bot_fill:
            self._sync_bots()
        sides = {p.side for p in self.players.values()}
        if len(self.players) >= 2 and len(sides) == 1:
            self._end_round(sides.pop())

    def _update_player(self, p, now, dt):
        super()._update_player(p, now, dt)
        if self.state == PLAYING and not p.alive and not p.eliminated and now >= p.respawn_at:
            self._spawn_defender(p)
            self.broadcast_info([p])
            self._broadcast_spawns([p])

    def on_move(self, p, data):
        if self.state == PLAYING:
            super().on_move(p, data)

    def shoot(self, p, origin, dirs, render_time):
        if self.state != PLAYING or not super().shoot(p, origin, dirs, render_time):
            return False
        if p.shield_until:
            active = self.now < p.shield_until
            p.shield_until = 0
            if active:
                self.broadcast_info([p])
        return True

    def _targets_enemy(self, p, target):
        return target.side != p.side and self.now >= target.shield_until

    def _apply_hit(self, target, shooter, damage, head, kx, kz, wid):
        if self.state != PLAYING:
            return
        # 枪、爆头和刀伤都先算最终伤害，再按剩余耐久结算减免。
        protection = {}
        if target.armor_points and damage > 0:
            absorbed = min(target.armor_points, damage * ARMOR[target.worn_armor]["reduction"] / 100)
            target.armor_points = round(target.armor_points - absorbed, 6)
            damage -= absorbed
            protection = {"absorbed": round(absorbed), "armorBroken": not target.armor_points}
        target.last_hurt = self.now
        # 与耐久按相同精度结算，避免恰好致命的连续命中留下浮点残值。
        target.hp = max(0, round(target.hp - damage, 6))
        target.me_dirty = True
        killed = target.hp == 0
        self.send(shooter, {"t": "hit", "target": target.id, "dmg": round(damage), "head": head, **protection,
                            "kill": killed, "p": [target.x, target.y + 1.5, target.z]})
        self.send(target, {"t": "hurt", "by": shooter.id, "dmg": round(damage), "kb": [0, 0], "slow": 0,
                           **protection})
        if not killed:
            return
        target.alive = False
        target.pending = target.motion = None
        target.reload_end = 0
        target.deaths += 1
        target.eliminated = self.single_life
        target.respawn_at = 0 if self.single_life else self.now + self.limits["respawn"]
        shooter.kills += 1
        self.award(shooter, 'kill')
        self.scores[shooter.side] += 1
        self.broadcast({"t": "kill", "victim": target.id, "by": shooter.id,
                        "w": wid, "head": head, "eliminated": target.eliminated})
        self.broadcast_info([target, shooter])
        self._after_kill(shooter, target)

    def _after_kill(self, shooter, target):
        if self.scores[shooter.side] >= self.limits["scoreLimit"]:
            self._end_round(shooter.side)
        else:
            self.broadcast(self.round_msg())
