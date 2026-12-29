"""服务端时间驱动的变身、技能、近战动作和受控位移。"""
from __future__ import annotations

import math
import random

from .entity import HUMAN, ZOMBIE
from .geometry import normalize


def facing(p):
    c = math.cos(p.pitch)
    return (-math.sin(p.yaw) * c, math.sin(p.pitch), -math.cos(p.yaw) * c)


class Combat:
    @property
    def hero_tier(self):
        count = self.start_count or len(self.players)
        return self.rules["heroes"]["tiers"][str(max(2, min(16, count)))]

    def transform(self, p, hero_id):
        if (self.mode != "infection" or self.state != "playing" or p.team != HUMAN or not p.alive
                or p.hero or not p.can_transform or self.hero_used >= self.hero_limit
                or not isinstance(hero_id, str) or hero_id not in p.owned_heroes
                or hero_id not in self.rules["heroes"]["classes"]):
            return False
        spec = self.rules["heroes"]["classes"][hero_id]
        p.hero_id, p.hero, p.can_transform = hero_id, True, False
        p.wearing_suit = p.bio_ready = False
        p.hp = p.max_hp = math.floor(self.hero_tier["hp"] * spec["hpMul"] + .5)
        p.pending = None
        p.weapon = p.loadout[2]
        p.reload_weapon = ""
        # 保留上一击的收招时间，不能通过变身连出两次重刀。
        p.reload_end = p.attack_ready = 0
        p.ability_until = p.ability_ready = p.shield = 0
        p.blink_count = 0
        p.move_input = (0.0, 0.0)
        p.me_dirty = p.participated = True
        self.hero_used += 1
        self.broadcast_info([p])
        self._check_win()
        return True

    def on_hero(self, p, data):
        if not self.transform(p, data.get("id")):
            self.send(p, {"t": "notice", "text": "当前无法变身，请检查英雄解锁状态和剩余名额"})

    def _knife_multiplier(self, p, kind="light"):
        if not p.hero:
            return 1
        spec = self.rules["heroes"]["classes"][p.hero_id]
        multiplier = spec["meleeMul"]
        boosted = p.hero_id == "overdrive" or (p.hero_id == "falcon" and kind == "light")
        if boosted and p.ability_until > self.now:
            multiplier *= 1 + spec["ability"]["bonus"] / 100
        return multiplier

    def _hurt_hero(self, victim, attacker):
        if (self.state != "playing" or not victim.hero or not victim.alive
                or not attacker.alive or attacker.team != ZOMBIE):
            return
        damage = self.hero_tier["claw"] * attacker.zcfg()["clawMul"]
        if attacker.mother:
            damage *= self.cfg.attack["motherDamageMul"]
        absorbed = min(victim.shield, damage) if self.now < victim.ability_until else 0
        victim.shield = max(0, victim.shield - absorbed)
        if absorbed:
            if not victim.shield:
                victim.ability_until = 0
            self.broadcast({"t": "shieldHit", "id": victim.id, "broken": not victim.shield})
        actual = min(victim.hp, damage - absorbed)
        victim.hp -= actual
        victim.me_dirty = True
        self.award_damage(attacker, actual, True)
        # 全部由屏障吸收时由 shieldHit 反馈，避免额外触发红屏和受伤音效。
        if actual > 0:
            self.send(victim, {"t": "hurt", "by": attacker.id, "dmg": round(actual), "kb": [0, 0], "slow": 0})
        if victim.hp <= 0:
            victim.alive = False
            victim.eliminated = True
            victim.pending = victim.motion = None
            victim.reload_end = victim.ability_until = victim.shield = victim.blink_count = 0
            victim.deaths += 1
            attacker.kills += 1
            self.award(attacker, "heroKill")
            self.broadcast({"t": "heroDown", "victim": victim.id, "by": attacker.id})
            self.broadcast_info([victim, attacker])
            self._check_win()
        else:
            self.broadcast_info([attacker])

    def gain_infection(self, p):
        cfg = self.rules["zombieLevels"]
        if p.mother and not cfg["allowMother"]:
            return
        p.round_infects += 1
        steps = cfg["steps"]
        while p.level < len(steps) and p.round_infects >= steps[p.level]["infects"]:
            new, old = steps[p.level], steps[p.level-1]
            p.level += 1
            p.max_hp += new["bonus"] - old["bonus"]
            p.hp = min(p.max_hp, p.hp + new["heal"])
            p.me_dirty = True

    def use_ability(self, p, direction=None):
        now = self.now
        if (self.state != "playing" or not p.alive or now < max(p.ability_ready, p.ability_until)
                or (p.team == HUMAN and not p.hero_id)):
            return False
        if p.hero_id:
            aid = p.hero_id
            ab = self.rules["heroes"]["classes"][aid]["ability"]
            if aid == "guardian":
                p.shield = ab["shield"]
            elif aid == "falcon":
                p.blink_count = 0
            elif aid == "dash":
                if p.motion:
                    return False
                dx, _, dz = direction or facing(p)
                self._move_effect(p, p, normalize((dx, 0, dz)), ab["distance"], ab["duration"])
        else:
            ab = p.zcfg()["ability"]
            aid = ab["id"]
            if aid == "hook":
                if p.pending:
                    return False
                start = now + ab["windup"]
                p.pending = ("hook", start, start, direction or facing(p))
                p.attack_ready = max(p.attack_ready, start)
        p.participated = True
        p.ability_until = now + ab["duration"] + ab.get("windup", 0)
        p.ability_ready = now + ab["cooldown"]
        p.me_dirty = True
        self.broadcast({"t": "abl", "id": p.id, "a": aid, "dur": ab["duration"]})
        return True

    def _hook(self, p, direction):
        ab = p.zcfg()["ability"]
        origin = p.eye()
        best = self.map.raycast(origin, direction, ab["range"])
        target = None
        for q in self.players.values():
            if q.team != HUMAN or not q.alive or (q.hero and not ab["heroes"]):
                continue
            chest = q.chest()
            vec = tuple(b-a for a, b in zip(origin, chest))
            forward = sum(a*b for a, b in zip(vec, direction))
            if forward <= 0 or forward > best or math.dist(origin, chest) > ab["range"]:
                continue
            if sum(v*v for v in vec) - forward**2 > ab["aimRadius"]**2:
                continue
            if self.map.line_of_sight(origin, chest):
                target, best = q, forward
        if not target:
            self.send(p, {"t": "notice", "text": "牵引落空"})
            return
        dx, dz = p.x - target.x, p.z - target.z
        length = min(ab["distance"], math.hypot(dx, dz)-ab["minDistance"])
        if length > 0:
            self._move_effect(target, p, normalize((dx, 0, dz)), length, ab["duration"])
            self.broadcast({"t": "chain", "id": p.id, "target": target.id, "dur": ab["duration"]})

    def _move_effect(self, p, source, direction, distance, duration):
        p.motion = (source, direction, distance, distance/max(0.03, duration))
        p.pending = None
        p.move_input = (0.0, 0.0)
        if p.brain:
            p.brain.reset()

    def _advance_motion(self, p, dt):
        source, d, left, speed = p.motion
        if (not source.alive or source.id not in self.players or p.team != HUMAN
                or getattr(p.conn, "dead", False) or getattr(source.conn, "dead", False) or
                (source != p and source.team != ZOMBIE)):
            p.motion = None
            return
        span = min(left, speed*dt)
        if source != p:
            span = min(span, math.hypot(source.x-p.x, source.z-p.z)-source.zcfg()["ability"]["minDistance"])
        clear = self._sweep_motion(p, d, span)
        left -= span
        p.motion = (source, d, left, speed) if clear and left > 0.001 else None
        self._sync_motion(p)

    def _sweep_motion(self, p, d, span):
        """冲刺、拖链和瞬移共用分段碰撞。遇到墙或玩家停在最后一个合法位置。"""
        if span <= 0:
            return False
        cfg = self.rules["player"]
        r = cfg["radius"]
        h = cfg["crouchHeight"] if p.crouch else cfg["height"]
        steps = max(1, math.ceil(span / min(.1, r)))
        for _ in range(steps):
            x, z = p.x + d[0]*span/steps, p.z + d[2]*span/steps
            if (not self.map.min[0]+r <= x <= self.map.max[0]-r
                    or not self.map.min[2]+r <= z <= self.map.max[2]-r
                    or self.clip_move(p, x, p.y, z, p.crouch) != (x, p.y, z)
                    or not self.map.box_free(x-r, p.y+.002, z-r, x+r, p.y+h, z+r)):
                return False
            p.x, p.z = x, z
        return True

    def _sync_motion(self, p, blink=False):
        p.last_move = self.now
        p.history.append((self.now, p.x, p.y, p.z, p.crouch))
        p.spawn_seq += 1
        msg = {"t": "tp", "p": [p.x, p.y, p.z], "q": p.spawn_seq, "f": p.flags(self.now), "motion": True}
        if blink:
            msg["blink"] = True
        self.send(p, msg)

    def _falcon_step(self, p):
        spec = self.rules["heroes"]["classes"]["falcon"]
        ab = spec["ability"]
        every = (ab if p.ability_until > self.now else spec)["blinkEvery"]
        p.me_dirty = True
        p.blink_count = (p.blink_count + 1) % every
        if p.blink_count or self.now - p.last_move > .25:
            return
        dx, dz = p.move_input
        length = math.hypot(dx, dz)
        if length < 1e-6:
            return
        start = [p.x, p.y, p.z]
        self._sweep_motion(p, (dx / length, 0, dz / length), ab["distance"])
        if (p.x, p.z) == (start[0], start[2]):
            return
        if p.brain:
            p.brain.reset()
        # 同一时间记录起点和终点，延迟补偿不会把人放在瞬移途中。
        p.history.append((self.now, *start, p.crouch))
        self._sync_motion(p, blink=True)
        self.broadcast({"t": "blink", "id": p.id, "time": round(self.now, 3),
                        "from": start, "p": [p.x, p.y, p.z]})

    def start_knife(self, p, heavy, d):
        if (self.state != "playing" or not p.alive or p.team != HUMAN or p.pending or p.motion
                or p.weapon not in p.loadout or self.cfg.weapons[p.weapon]["slot"] != "melee"
                or self.now + .04 < p.next_fire):
            return False
        kind = "heavy" if heavy else "light"
        swing = self.rules["knife"][kind]
        hit = max(self.now, p.next_fire) + swing["windup"]
        p.pending = (kind, hit, hit + swing["active"], d)
        p.next_fire = hit + swing["active"] + swing["recovery"]
        if p.shield_until:
            p.shield_until = 0
            self.broadcast_info([p])
        p.participated = True
        self.broadcast({"t": "atk", "id": p.id, "kind": kind}, exclude=p)
        return True

    def _knife_hit(self, p, kind, d):
        swing = self.rules["knife"][kind]
        eye = p.eye()
        target, nearest = None, p.knife_reach(kind)
        for q in self.players.values():
            if not q.alive or not self._targets_enemy(p, q):
                continue
            center = q.chest()
            dist = math.dist(eye, center)
            if dist > nearest or not self.map.line_of_sight(eye, center):
                continue
            forward = sum((b-a)*c for a, b, c in zip(eye, center, d))
            if forward < max(0, dist*swing["arcCos"] - .35):
                continue
            nearest, target = dist, q
        if target is None:
            return False
        kb = swing["knockback"]
        if p.side:
            self._apply_hit(target, p, swing["tdmDamage"], False, 0, 0, p.weapon)
        else:
            # 英雄专武按角色倍率计算，背包里的强化刀只影响普通人。
            weapon = self.cfg.weapons[p.weapon]
            if not p.hero and "heavyDamage" in weapon:
                damage = weapon["heavyDamage" if kind == "heavy" else "damage"]
            else:
                damage = swing["damage"] * self._knife_multiplier(p, kind)
            self._damage_zombie(target, p, damage, False, d[0]*kb, d[2]*kb, p.weapon, heavy=kind == "heavy")
        return True

    def advance_action(self, p, now, dt):
        if p.hero_id == "falcon" and 0 < p.ability_until <= now:
            p.ability_until = p.blink_count = 0
            p.me_dirty = True
        if self.state != "playing" or not p.alive or getattr(p.conn, "dead", False):
            p.pending = p.motion = None
            return
        if p.motion:
            self._advance_motion(p, dt)
            return
        if p.brain and p.can_transform and now >= p.hero_decide_at:
            available = list(sorted(p.owned_heroes & self.rules["heroes"]["classes"].keys()))
            if available:
                self.transform(p, random.choice(available))
        if not p.pending:
            return
        # 机器人由 BotBrain.on_knockback 区分轻微受击与打断，避免连发永久封住爪击。
        kind, hit, end, direction = p.pending
        if now < hit:
            return
        if kind == "hook":
            p.pending = None
            self._hook(p, direction)
            return
        if kind == "claw":
            success = self.zombie_attack(p, direction, announce=False, resolving=True)
        else:
            success = self._knife_hit(p, kind, direction)
        if success or now >= end:
            p.pending = None
            self.send(p, {"t": "swingResult", "hit": success, "kind": kind})
            # 一次轻击可能跨多帧检测，只在最终命中或空挥结束时记一次。
            if kind == "light" and p.hero_id == "falcon" and self.state == "playing":
                self._falcon_step(p)
