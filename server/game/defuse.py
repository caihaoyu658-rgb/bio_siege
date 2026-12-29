"""赤霞要塞的单局爆破。客户端只上报交互键，距离、进度和胜负全部由房间裁定。"""
import math
import random

from .gunfight import GunfightRoom
from .room import Room, PLAYING


class DefuseRoom(GunfightRoom):
    mode = "defuse"
    map_id = "bastion"
    single_life = True
    round_duration = 120
    plant_time = 3
    fuse = 35
    disarm_time = 5
    disarm_radius = 2.5

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._clear_objective()

    def _clear_objective(self):
        self.planted = self.reason = ""
        self.held = {}
        self._release()

    def _release(self):
        self.actor = 0
        self.working_site = ""
        self.started = 0

    @property
    def sites(self):
        return self.map.data["sites"]

    @property
    def use_duration(self):
        return self.disarm_time if self.planted else self.plant_time

    def round_msg(self):
        bomb = dict(sites=self.sites, site=self.planted, actor=self.actor,
                    started=round(self.started, 3), duration=self.use_duration, reason=self.reason)
        return {**super().round_msg(), "bomb": bomb}

    def _smaller_side(self):
        # 首名玩家先体验进攻，连续对局交替攻守。
        return "red" if not self.players else super()._smaller_side()

    def _return_to_lobby(self):
        # 私房在返回准备房时就交换攻守，随后玩家可以再选队。
        if self.code and self.finished:
            self._swap_sides()
        self.reset_match()
        self.winner = ""
        self._reset_players()
        super()._return_to_lobby()

    def _start_prep(self):
        if max(self.bot_fill, len(self.players)) < 2:
            self._return_to_lobby()
            return
        if self.matches_started and not self.code:
            self._swap_sides()
        super()._start_prep()

    def _swap_sides(self):
        for p in self.players.values():
            p.side = "blue" if p.side == "red" else "red"

    def _reset_players(self):
        self._clear_objective()
        self.attack_site = random.choice(list(self.sites))
        super()._reset_players()

    def _spawn_defender(self, p):
        super()._spawn_defender(p)
        if self.state == PLAYING:
            # 仅无替补席位的中途加入者走到这里，不能借退房重进复活。
            p.alive = False
            p.eliminated = True
            p.hp = p.shield_until = 0

    def _take_seat(self, p, old):
        super()._take_seat(p, old)
        self.held.pop(old.id, None)
        if self.actor == old.id:
            self._release()
            self.broadcast(self.round_msg(), exclude=p)

    def leave(self, p):
        self._stop_use(p)
        if self.state == PLAYING:
            # 红队全退后仍须完成拆除，不能因只剩一人就重置回合。
            Room.leave(self, p)
        else:
            super().leave(p)
        if not self.players:
            self.matches_started = 0
            self._clear_objective()

    def _after_kill(self, shooter, target):
        self.held.pop(target.id, None)
        if self.actor == target.id:
            self._release()
        self._check_win()
        if self.state == PLAYING:
            self.broadcast(self.round_msg())

    def _finish(self, winner, reason):
        self._release()
        self.reason = reason
        self._end_round(winner)

    def _check_win(self):
        if self.state != PLAYING:
            return
        alive = {p.side for p in self.players.values() if p.alive}
        if "blue" not in alive:
            self._finish("red", "eliminated")
        elif "red" not in alive and not self.planted:
            self._finish("blue", "eliminated")

    def on_move(self, p, data):
        super().on_move(p, data)
        if self.state != PLAYING or not p.alive or data.get("q") != p.spawn_seq:
            return
        if data.get("use") is True and p.last_move == self.now:
            self.held[p.id] = self.now
        else:
            self._stop_use(p)

    def on_cancel(self, p, data):
        super().on_cancel(p, data)
        self._stop_use(p)

    def _stop_use(self, p):
        self.held.pop(p.id, None)
        if self.actor == p.id:
            self._release()
            self.broadcast(self.round_msg())

    def _use_site(self, p):
        if not p.alive or p.side != ("blue" if self.planted else "red"):
            return ""
        if p.pending or p.motion or not p.ground or self.now < max(p.next_fire, p.reload_end):
            return ""
        if not p.is_bot and (getattr(p.conn, "dead", False) or self.now - self.held.get(p.id, -1) > .45):
            return ""
        radius = self.disarm_radius if self.planted else self.map.data["siteRadius"]
        for key, (x, y, z) in self.sites.items():
            if self.planted and key != self.planted:
                continue
            if (abs(p.y-y) < .55 and math.hypot(p.x-x, p.z-z) <= radius
                    and self.map.line_of_sight(p.eye(), (x, y+.2, z))):
                return key
        return ""

    def _advance_objective(self):
        if self.actor:
            p = self.players.get(self.actor)
            if not p or self._use_site(p) != self.working_site:
                self._release()
                self.broadcast(self.round_msg())
            elif self.now >= self.started + self.use_duration:
                if self.started + self.use_duration > self.state_ends:
                    return
                if self.planted:
                    self._finish("blue", "defused")
                else:
                    self.planted = self.working_site
                    self.state_ends = self.now + self.fuse
                    self._release()
                    self.broadcast(self.round_msg())
            return
        if self.now >= self.state_ends:
            return
        # 同时到达时优先接受真人操作，队员不能接续前一人的进度。
        for p in sorted(self.players.values(), key=lambda q: q.is_bot):
            if p.brain and p.brain.target_id and self.state_ends - self.now > 7:
                continue
            site = self._use_site(p)
            if site:
                self.actor, self.working_site, self.started = p.id, site, self.now
                p.participated = True
                self.broadcast(self.round_msg())
                break

    def _time_up(self):
        # 若截止时间和操作完成落在同一帧，按服务端记录的精确完成时间裁定。
        self._advance_objective()
        if self.state == PLAYING and self.now >= self.state_ends:
            if self.planted:
                self._finish("red", "exploded")
            else:
                self._finish("blue", "timeout")

    def _hold_for_reconnect(self, elapsed):
        super()._hold_for_reconnect(elapsed)
        self.held.clear()
        self._release()

    def tick(self, now, dt):
        super().tick(now, dt)
        if self.state == PLAYING and any(not p.is_bot and not getattr(p.conn, "dead", False)
                                         for p in self.players.values()):
            self._advance_objective()

    def bot_destination(self, p):
        # 攻方集中进攻一个点，守方分兵。安放后全队回防，掩护方不堵拆除位置。
        if self.planted:
            site = self.planted
        elif p.side == "red":
            site = self.attack_site
        else:
            index = sum(q.is_bot and q.side == "blue" and q.id < p.id for q in self.players.values())
            site = "B" if index % 2 else "A"
        x, y, z = self.sites[site]
        guard = (p.side == "red") == bool(self.planted)
        angle = p.id * 2.4
        radius = 3.6 if guard else 1.3
        return x + math.cos(angle) * radius, y, z + math.sin(angle) * radius
