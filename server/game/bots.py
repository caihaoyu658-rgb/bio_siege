"""机器人 AI。人不够时用它们凑数，一个人也能开一局。

机器人沿寻路网格算出的路点移动，起跳和下落使用预设的弧线。
每段移动都检查人物碰撞，走路受阻时尝试从旁边绕过。

- 感染者优先追赶落单、脆弱的目标，并分流避免过度扎堆。
- 人类抱团防守、响应标记、协助真人，弹匣耗尽时切换备用装备。
"""
from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING, Iterator

from .entity import HUMAN, ZOMBIE, Player
from .navgrid import DROP, JUMP_GAP, JUMP_UP, JUMPS, WALK, Waypoint

if TYPE_CHECKING:
    from .room import Room


def _turn(cur: float, want: float, max_step: float) -> float:
    """把角度 cur 朝 want 转，最多转 max_step 弧度（走最短的那一侧）。"""
    diff = (want - cur + math.pi) % (2 * math.pi) - math.pi
    if abs(diff) <= max_step:
        return want
    return cur + math.copysign(max_step, diff)


class BotBrain:
    # ---- 机器人的强度旋钮（用 tools/balance.py 批量模拟调出来的）----
    KB_STUN = 0.035          # 每点击退力造成多少秒硬直
    KB_PUSH = 1.0            # 服务器给出的击退速度，按客户端地面衰减积分
    CLAW_DELAY = 0.06        # 接近目标后的额外判断时间；实际挥爪动作与真人共用

    def __init__(self, player: Player):
        self.p = player
        self.skill = random.uniform(0.88, 1.12)  # 个性，实际反应和误差来自难度表
        self.flank = random.choice((-1, 1))
        self.blocked_time = 0.0
        self.reroutes = self.jump_fails = self.skill_uses = 0
        self.first_contact = None
        self.last_block = None
        self.blocked_cells = {}
        self.max_stalls = self.shared_hints = self.assists = self.cover_moves = 0
        self.bias = random.uniform(0.0, 6.0)        # 选目标时的个人偏好，让一群丧尸别全追同一个人
        self.hold: tuple[float, float, float] | None = None
        self.reset()

    def reset(self) -> None:
        """被传送（出生、重生、变成丧尸）之后，之前的路和目标都作废。"""
        self.path: list[Waypoint] = []
        self.route_search: Iterator[list[int] | None] | None = None
        self.route_start = -1
        self.path_i = 0
        self.seg: tuple | None = None       # 正在走的这一段：(x0, y0, z0, 路点, 这一段的等效长度)
        self.seg_s = 0.0
        self.detour_until = 0.0
        self.goal: tuple[float, float, float] | None = None
        self.target_id = 0
        self.next_think = 0.0
        self.next_repath = self.next_search = 0.0
        self.stalls = 0
        self.next_scan = 0.0
        self.next_flee = 0.0
        self.near_enemy_id = 0
        self.near_enemy_until = self.keep_knife_until = 0.0
        self.acquired_at = 0.0
        self.close_since = None
        self.close_target = 0
        self.failed_landing = None
        self.fail_time = self.avoid_jump_until = 0.0
        self.failed_nodes: set[int] = set()
        self.last_claw = -100.0
        self.claw_target = 0
        self.stun_until = 0.0
        self.push_x = self.push_z = 0.0
        self.windup_until = 0.0
        self.need_path = True
        self.rally_until = 0.0
        self.memory: tuple[float, float, float] | None = None
        self.forget_at = self.seen_at = self.retry_at = self.next_skill = 0.0
        self.progress_at = 0.0
        self.progress = (self.p.x, self.p.y, self.p.z)
        self.look_until = self.next_share = self.next_rescue = self.next_escape = 0.0
        self.avoid: set[int] = set()
        self.failed_hold = None
        self.continue_path = False
        self.anchor = False

    def rally(self, room: "Room", point: list[float]) -> None:
        """收到队伍标记的友军前往附近可落脚的节点，短暂驻守。"""
        nav = room.map.nav
        node = nav.nearest_node(*point)
        if node >= 0:
            self.hold = nav.pos(node)
            self.need_path = True
            self.rally_until = room.now + 10.0

    # ---------- 入口 ----------

    def update(self, room: "Room", now: float, dt: float) -> None:
        p = self.p
        if not p.alive or room.state not in ("prep", "playing"):
            return
        if p.side and room.state != "playing":
            return
        if room.mode == "defuse" and room.actor == p.id:
            # 安放和拆除期间原地停留，不能被下方的防卡死逻辑挪走。
            self.progress_at = now + 1
            p.history.append((now, p.x, p.y, p.z, p.crouch))
            return
        self.tuning = room.rules["bots"][p.bot_difficulty or room.difficulty]
        if now >= self.progress_at:
            stationary = math.dist(self.progress, (p.x, p.y, p.z)) < 0.32
            if (stationary and self.route_search is None and (self.path_i < len(self.path) or self.anchor)
                    and p.ground and now > self.stun_until):
                self.stalls += 1
                self.max_stalls = max(self.max_stalls, self.stalls)
                self.last_block = (round(p.x, 1), round(p.y, 1), round(p.z, 1))
                cell = tuple(round(v) for v in self.last_block)
                self.blocked_cells[cell] = self.blocked_cells.get(cell, 0) + 1
                self.blocked_time += 1
                self.reroutes += 1
                if self.path_i < len(self.path) and self.path[self.path_i][3] in JUMPS:
                    self.jump_fails += 1
                self.flank *= -1
                self.failed_hold = self.hold
                failure = self.path[self.path_i] if self.path_i < len(self.path) else (p.x, p.y, p.z)
                nav = room.map.nav
                ix, iz = nav.cell_of(failure[0], failure[2])
                self.avoid = {n for x in range(ix-1, ix+2) for z in range(iz-1, iz+2)
                              for n in nav.cols.get((x, z), ()) if abs(nav.ys[n]-failure[1]) < 1.2}
                self.goal = self.hold = self.seg = None
                self.path.clear()
                self.need_path = True
                self.next_repath = self.next_think = 0.0
                self.retry_at = now + 1.8
                if self.stalls >= 2:
                    self._unblock(room, now)
            else:
                self.stalls = 0
            self.progress = (p.x, p.y, p.z)
            self.progress_at = now + 1
        if p.team == ZOMBIE:
            self._apply_push(room, dt)
            if self.route_search is not None and room.path_budget > 0:
                room.path_budget -= 1
                self._advance_search(room)
            self._zombie(room, now, dt)
        else:
            self._human(room, now, dt)
        p.history.append((now, p.x, p.y, p.z, p.crouch))

    def on_knockback(self, strength: float, now: float, kx: float = 0, kz: float = 0) -> None:
        """保留来力方向。贴身或已走到终点时仍受击退，避免原路线无剩余进度时忽略冲量。"""
        self.push_x += kx*self.KB_PUSH
        self.push_z += kz*self.KB_PUSH
        self.stun_until = max(self.stun_until, now + min(0.3, self.KB_STUN * strength))
        if self.windup_until and strength < 2.7:
            return  # 挥爪期间只被强击退打断，避免轻武器连发导致永久无法攻击。
        if self.windup_until:
            self.windup_until = 0.0
            if self.p.pending and self.p.pending[0] == "claw":
                self.p.pending = None
            self.p.attack_ready = max(self.p.attack_ready, now + 0.45)

    # ---------- 沿路点移动 ----------

    def _apply_push(self, room: "Room", dt: float) -> None:
        speed = math.hypot(self.push_x, self.push_z)
        if not speed:
            return
        p = self.p
        cfg = room.rules["player"]
        r, h = cfg["radius"], cfg["crouchHeight" if p.crouch else "height"]
        # 以小步扫过实际位移，受阻时不能穿墙、跨过队友或在空中重寻路。
        vmax = min(speed, 14.0)
        steps = max(1, math.ceil(vmax*dt/0.16))
        step = vmax*dt/(speed*steps)
        displaced = False
        for _ in range(steps):
            x, z = p.x+self.push_x*step, p.z+self.push_z*step
            if not room.map.box_free(x-r, p.y+0.002, z-r, x+r, p.y+h, z+r):
                vmax = 0
                break
            dest = room.clip_move(p, x, p.y, z, p.crouch)
            if dest != (p.x, p.y, p.z):
                p.x, p.y, p.z = dest
                displaced = True
            if dest != (x, p.y, z):
                vmax = 0
                break
        if displaced:
            if not p.ground:
                self._abort_jump(room)
            else:
                self.seg = None
                self.detour_until = 0
                # 轻微击退后仍在起点格内，保留已展开的搜索。走路段会逐步检查地面和墙体。
                if self.route_search is not None:
                    if room.map.nav.nearest_node(p.x, p.y, p.z, playable=True) != self.route_start:
                        self.route_search = self.goal = None
                elif self.path_i >= len(self.path) or self.path[self.path_i][3] != WALK:
                    # 起跳与下落必须从对应边缘出发，不能沿用位移前的落点。
                    self.path.clear()
                    self.goal = None
        left = max(0, vmax-dt*(22 if p.ground else cfg["accelAir"]))/speed
        self.push_x *= left
        self.push_z *= left

    def _set_goal(self, room: "Room", x: float, y: float, z: float) -> bool:
        """寻路到 (x, y, z)。寻路比较慢，每帧整个房间只允许做几次，轮不到就下一帧再试。"""
        if room.path_budget <= 0 or room.now < self.next_search or self.route_search is not None:
            return False
        if self.seg is not None and self.seg[3][3] != WALK:
            return False            # 正在跳或者正在往下掉，落地了再说
        room.path_budget -= 1
        self.next_search = room.now + 0.24 + self.p.id % 7 * 0.017
        p = self.p
        nav = room.map.nav
        target = nav.nearest_node(x, y, z, playable=True)
        # 避开队友占用的落点，不从寻路获得隔墙敌方坐标。
        occupied = [(a.x, a.y, a.z) for a in room.players.values() if a is not p and a.alive
                    and a.team == p.team and a.side == p.side and abs(a.x-x) < 4 and abs(a.z-z) < 4]
        if p.team == ZOMBIE and target >= 0 and y-nav.ys[target] >= room.cfg.attack["heightTolerance"]:
            # 孤立箱沿下要给起跳留出一个身位，贴得太近会直接撞到对方脚底。
            occupied.append((x, nav.ys[target], z))
        failed = self.failed_nodes if room.now < self.avoid_jump_until else set()
        if target >= 0 and (occupied or failed):
            def free(n):
                return n not in failed and all(abs(nav.ys[n]-ay) > 1.75 or math.hypot(nav.xs[n]-ax, nav.zs[n]-az) > 0.85
                           for ax, ay, az in occupied)
            if not free(target):
                ix, iz = nav.cell_of(x, z)
                choices = (n for i in range(ix-4, ix+5) for j in range(iz-4, iz+5)
                           for n in nav.cols.get((i, j), ()) if n in nav.playable and abs(nav.ys[n]-nav.ys[target]) < 0.3 and free(n))
                target = min(choices, key=lambda n: (math.dist(nav.pos(n), (x, y, z)),
                             math.hypot(nav.xs[n]-p.x, nav.zs[n]-p.z)), default=target)
        penalty = (self.avoid | failed) if room.now < self.retry_at else failed
        start = nav.nearest_node(p.x, p.y, p.z, playable=True)
        self.goal = (x, y, z)
        self.path.clear()
        self.path_i = 0
        self.seg = None
        self.detour_until = 0.0
        self.continue_path = False
        if p.team == ZOMBIE:
            # 最近的节点常在目标正下方。保留搜索进度，直到找到真正通往上层的入口。
            self.route_start = start
            self.route_search = nav.search(start, target, 1200, penalty)
            return self._advance_search(room)
        path = nav.find_path(start, target, max_expand=1200, avoid=penalty)
        if path and path[-1] != target:
            self.goal = nav.pos(path[-1])
            self.continue_path = True
        return self._install_path(room, path)

    def _advance_search(self, room: "Room") -> bool:
        assert self.route_search is not None
        path = next(self.route_search)
        if path is None:
            return True  # 已接受目标，下一帧继续
        self.route_search = None
        return self._install_path(room, path)

    def _install_path(self, room: "Room", path: list[int] | None) -> bool:
        if not path:
            self.hold = self.goal = None
            self.retry_at = room.now + 1.8
            self.next_repath = room.now + 0.5
            return False
        p = self.p
        nav = room.map.nav
        self.path = nav.waypoints(path, simplify=not self.anchor and self.stalls == 0)
        if (self.anchor or room.now < max(self.retry_at, self.avoid_jump_until)
                or (self.path and self.path[0][3] in JUMPS)):
            # 离开格心后，不能用格心出发的视线直接切弯。先回到同层站得住的起点。
            origin = nav.pos(path[0])
            # 一般允许毫米级误差。连续受阻后连极小的轴向偏差也校正，避免在箱角斜切时重复撞墙。
            epsilon = 1e-9 if self.stalls >= 2 else 0.005
            if (2*epsilon < math.dist(origin, (p.x, p.y, p.z)) < 0.78 and abs(origin[1]-p.y) <= nav.step_height
                    and room.clip_move(p, *origin, p.crouch) == origin):
                crouch = nav.crouch[path[0]] or p.crouch
                self.path.insert(0, (*origin, WALK, crouch))
                # 从门框外角斜切格心会碰到内角，沿有净空的轴先走半步。
                if abs(p.x-origin[0]) > epsilon and abs(p.z-origin[2]) > epsilon:
                    for cx, cz in ((origin[0], p.z), (p.x, origin[2])):
                        if self._clear_step(room, cx, p.y, cz, crouch):
                            self.path.insert(0, (cx, p.y, cz, WALK, crouch))
                            break
            self.anchor = False
        return True

    def _clear_step(self, room: "Room", x: float, y: float, z: float, crouch: bool) -> bool:
        """偏离原路径时额外检查墙和脚下的地面，避免绕人时走进墙里或悬空。"""
        cfg = room.rules["player"]
        r = cfg["radius"]
        height = cfg["crouchHeight" if crouch else "height"]
        ground = room.map.ground_below(x, y, z, r)
        return ground is not None and abs(ground - y) < 0.05 and room.map.box_free(
            x - r, y + 0.002, z - r, x + r, y + height, z + r)

    def _sidestep(self, room: "Room", wp: Waypoint, distance: float) -> bool:
        """沿接触面朝目的地绕行。正面对撞时双方都先往自己的右手边让。"""
        p = self.p
        if distance < 1e-5:
            return False
        radius = 2 * room.rules["player"]["radius"]
        for q in room.players.values():
            if q is p or not q.alive or abs(p.y - q.y) >= room.rules["player"]["height"]:
                continue
            dx, dz = q.x - p.x, q.z - p.z
            d = math.hypot(dx, dz)
            if d > radius + 0.01 or d < 1e-6:
                continue
            sx, sz = -dz / d, dx / d
            if sx * (wp[0] - p.x) + sz * (wp[2] - p.z) < -1e-5:
                sx, sz = -sx, -sz
            for length in (distance, -distance):
                x, z = p.x + sx * length, p.z + sz * length
                if not self._clear_step(room, x, p.y, z, p.crouch):
                    continue
                if room.clip_move(p, x, p.y, z, p.crouch) == (x, p.y, z):
                    p.x, p.z = x, z
                    return True
        return False

    def _unblock(self, room: "Room", now: float) -> None:
        """狭路中持续让路失败，先退半步到能站稳且周围宽松的位置，再恢复原目标。"""
        p = self.p
        options = []
        cfg = room.rules["player"]
        r = cfg["radius"]
        h = cfg["crouchHeight"] if p.crouch else cfg["height"]
        neighbors = [q for q in room.players.values() if q is not p and q.alive
                     and abs(q.y-p.y) < h and math.hypot(q.x-p.x, q.z-p.z) < 1.6]
        if not neighbors:
            return
        for i in range(8):
            dx, dz = math.sin(i*math.pi/4), math.cos(i*math.pi/4)
            for length in (0.18, 0.36, 0.54, 0.72):
                x, z = p.x+dx*length, p.z+dz*length
                y = room.map.ground_below(x, p.y+cfg["stepHeight"], z, r)
                if (y is None or abs(y-p.y) > cfg["stepHeight"] or
                        not room.map.box_free(x-r, y+.002, z-r, x+r, y+h, z+r) or
                        room.clip_move(p, x, y, z, p.crouch) != (x, y, z)):
                    break
            else:
                margin = min(math.hypot(q.x-x, q.z-z) for q in neighbors)
                options.append((margin, x, y, z))
        if options:
            _, x, y, z = max(options)
            self.path = [(x, y, z, WALK, p.crouch)]
            self.path_i = 0
            self.detour_until = 0.0
            self.next_search = self.next_repath = now+0.36
            self.continue_path = True

    def _abort_jump(self, room: "Room") -> None:
        """有人中途挡住跳跃时从当前位置垂直落下，落地后重新寻路。"""
        p = self.p
        self.route_search = None
        if self.seg is not None and self.seg[3][3] in JUMPS:
            self.jump_fails += 1
            landing = self.seg[3][:3]
            if self.failed_landing and room.now-self.fail_time < 3 and math.dist(self.failed_landing, landing) < 0.9:
                # 两人同时起跳可能在半空相碰。短时避开失败落点，先后各找一条路。
                nav = room.map.nav
                ix, iz = nav.cell_of(landing[0], landing[2])
                self.failed_nodes = {n for i in range(ix-2, ix+3) for j in range(iz-2, iz+3)
                                     for n in nav.cols.get((i, j), ()) if abs(nav.ys[n]-landing[1]) < 0.45}
                self.avoid_jump_until = room.now+2.7+p.id%3*0.22
                self.next_search = room.now+0.18+p.id%3*0.11
            self.failed_landing = landing
            self.fail_time = room.now
        floor = room.map.ground_below(p.x, p.y, p.z, room.rules["player"]["radius"])
        if floor is None:
            return
        landing = (p.x, floor, p.z, DROP, p.crouch)
        self.path = [landing]
        self.path_i = 0
        self.seg = (p.x, p.y, p.z, landing, max(0.1, (p.y - floor) * 0.35))
        self.detour_until = 0.0
        self.seg_s = 0.0
        self.goal = None
        self.need_path = True

    def _follow(self, room: "Room", now: float, dt: float, speed: float) -> bool:
        """沿当前路径走 dt 秒，返回这一帧有没有在动。"""
        p = self.p
        if now < self.stun_until or p.motion is not None:
            return False
        if self.seg is None and p.y > 0:
            # 被牵引或受阻时，原来的台阶或桥面可能已不在脚下。先下落再允许选路。
            floor = room.map.ground_below(p.x, p.y, p.z, room.rules["player"]["radius"])
            if floor is not None and floor < p.y-0.002:
                self._abort_jump(room)
                p.ground = False
        remaining = speed * dt
        moved = False
        while remaining > 1e-6:
            if self.seg is None:
                if self.path_i >= len(self.path):
                    if self.continue_path:
                        self.continue_path = False
                        self.need_path = True
                    break
                wp = self.path[self.path_i]
                flat = math.hypot(wp[0] - p.x, wp[2] - p.z)
                if wp[3] in JUMPS:
                    # 落点被人占住时先在起跳处等待，避免悬在箱子边缘。
                    if room.clip_move(p, *wp[:3], wp[4]) != wp[:3]:
                        return moved
                    if any(a is not p and a.alive and a.brain and a.brain.seg and a.team == p.team
                           and a.side == p.side and a.brain.seg[3][3] in JUMPS
                           and math.dist(a.brain.seg[3][:3], wp[:3]) < 0.78 for a in room.players.values()):
                        return moved
                    gravity = room.rules["player"]["gravity"]
                    jump = room.rules["player"]["jumpSpeed"]
                    rise = wp[1] - p.y
                    air = (jump + math.sqrt(max(0, jump * jump - 2 * gravity * rise))) / gravity
                    length = max(speed * air, flat)
                elif wp[3] == DROP:
                    # 离开边缘前确认没人挡住横移，不在原地循环开始并取消下落。
                    edge = (wp[0], p.y, wp[2])
                    if room.clip_move(p, *edge, p.crouch) != edge:
                        if not self.detour_until:
                            self.detour_until = now + 0.4
                        if now < self.detour_until:
                            return moved
                        self.seg = self.goal = None
                        self.need_path = True
                        return moved
                    length = flat + 0.35 * max(0.0, p.y - wp[1])
                else:
                    length = math.hypot(flat, wp[1] - p.y)
                self.seg = (p.x, p.y, p.z, wp, max(length, 0.01))
                self.seg_s = 0.0
            x0, y0, z0, wp, length = self.seg
            step = min(remaining, length - self.seg_s)
            remaining -= step
            u = (self.seg_s + step) / length
            kind = wp[3]
            k = u
            if kind in JUMPS:
                # 平跳从边缘直接向前，跳上箱子则要先腾空，避免抄进箱体。
                rise = wp[1] - y0
                gravity = room.rules["player"]["gravity"]
                jump = room.rules["player"]["jumpSpeed"]
                air = (jump + math.sqrt(max(0, jump * jump - 2 * gravity * rise))) / gravity
                y = y0 + rise * u + 0.5 * gravity * air * air * u * (1 - u)
                if kind != JUMP_GAP:
                    k = max(0.0, (u - 0.2) / 0.8)
            elif kind == DROP:
                k = min(1.0, u / 0.5)
                f = max(0.0, (u - 0.5) / 0.5)
                y = y0 + (wp[1] - y0) * f * f                       # 后六成时间加速下落
            else:
                y = y0 + (wp[1] - y0) * u
            if k >= 1 - 1e-8:
                x, z = wp[0], wp[2]
            else:
                x, z = x0 + (wp[0] - x0) * k, z0 + (wp[2] - z0) * k
            crouch = wp[4] or (p.crouch and not room.can_stand(p))
            if kind == WALK:
                cfg = room.rules["player"]
                r = cfg["radius"]
                floor = room.map.ground_below(x, p.y+cfg["stepHeight"], z, r)
                if floor is None or abs(floor-p.y) > cfg["stepHeight"]+0.001:
                    self.seg = self.goal = None
                    self.need_path = self.anchor = True
                    self.path.clear()
                    self.next_repath = now + 0.1
                    return moved
                y = floor
                if not room.map.box_free(x-r, y+0.002, z-r, x+r, y+cfg["height"], z+r):
                    if not room.map.box_free(x-r, y+0.002, z-r, x+r, y+cfg["crouchHeight"], z+r):
                        self.seg = self.goal = None
                        self.need_path = self.anchor = True
                        self.path.clear()
                        self.next_repath = now + 0.1
                        return moved
                    crouch = True
            if kind in JUMPS:
                cfg = room.rules["player"]
                r = cfg["radius"]
                if not room.map.box_free(x-r, y+0.002, z-r, x+r, y+cfg["height"], z+r):
                    # 体积尚未越过障碍，退回上一个水平位置继续上升。
                    x, z = p.x, p.z
                    if u >= 1 - 1e-6 or not room.map.box_free(x-r, y+0.002, z-r, x+r, y+cfg["height"], z+r):
                        self._abort_jump(room)
                        return moved
            # 检查实际位移，包含击退改写进度后沿原路后退的那一段。
            dest = room.clip_move(p, x, y, z, crouch)
            if kind == WALK and (self.detour_until or dest != (x, y, z)) and not self._clear_step(room, *dest, crouch):
                dest = (p.x, p.y, p.z)
            if math.dist(dest, (x, y, z)) > 1e-6:
                advance = math.dist(dest, (p.x, p.y, p.z))
                p.x, p.y, p.z = dest
                p.crouch = crouch
                moved |= advance > 1e-6
                if kind != WALK:
                    # 踩到人头时保持下落段，等下方让开再落地。侧面受阻则就地落下。
                    if kind in JUMPS or room.clip_move(p, p.x, p.y - 0.02, p.z, crouch)[1] < p.y - 0.001:
                        self._abort_jump(room)
                    return moved
                # 未到达的路点不能被消费。下一步从实际位置重新起算。
                self.seg = None
                if not self.detour_until:
                    self.detour_until = now + 0.55
                if self.path_i == len(self.path) - 1 and math.dist(dest, wp[:3]) < 1.0:
                    self.path_i += 1  # 驻守点已被占用，就在旁边停下
                elif now >= self.detour_until:
                    self.goal = None
                    self.need_path = True
                else:
                    moved |= self._sidestep(room, wp, min(0.25, step + remaining - advance))
                return moved
            p.x, p.y, p.z = dest
            p.ground = kind == WALK
            p.crouch = crouch
            self.seg_s += step
            if step > 1e-6:
                moved = True
                if not self.target_id:
                    dx, dz = wp[0] - x0, wp[2] - z0
                    if abs(dx) + abs(dz) > 1e-3:
                        p.yaw = _turn(p.yaw, math.atan2(-dx, -dz), 10.0 * dt)
            if self.seg_s >= length - 1e-6:
                p.ground = True
                self.seg = None
                self.detour_until = 0.0
                self.path_i += 1
        return moved

    # ---------- 感知与追踪 ----------

    def _enemy(self, q: Player, now: float) -> bool:
        return (q.alive and self.p is not q and q.shield_until <= now
                and (q.side != self.p.side if self.p.side else q.team != self.p.team))

    def _visible(self, room: "Room", q: Player, now: float) -> bool:
        p = self.p
        if p.ability_active(now, "brute") or not self._enemy(q, now):
            return False
        dx, dz = q.x - p.x, q.z - p.z
        d = math.hypot(dx, dz)
        if d > 5 and q.ability_active(now, "cloak"):
            return False
        # 贴身威胁可以转头发现；远处只认前方且视线无遮挡的目标。
        if d > 2.4 and (-math.sin(p.yaw)*dx - math.cos(p.yaw)*dz) < d * 0.28:
            return False
        return room.map.line_of_sight(p.eye(), q.chest())

    def _sense(self, room: "Room", now: float) -> Player | None:
        p = self.p
        if now >= self.next_scan:
            self.next_scan = now + self.tuning["reaction"] * random.uniform(0.45, 0.75)
            best, score, hint = None, math.inf, None
            # 只计算己方雷达上可知的队友。敌人必须先通过视锥和遮挡测试才能成为支援目标。
            allies = [a for a in room.players.values() if a is not p and a.alive
                      and a.team == p.team and a.side == p.side]
            vulnerable = [a for a in allies if p.team == HUMAN and
                          (a.reload_end > now or now-a.last_hurt < 1 or a.hp < a.max_hp*0.45 or (not a.is_bot and not p.side))
                          and math.dist(a.chest(), p.chest()) < 15]
            protecting = False
            for q in room.players.values():
                if not self._enemy(q, now):
                    continue
                d = math.hypot(q.x - p.x, q.z - p.z) + abs(q.y - p.y) * 1.5
                if self._visible(room, q, now):
                    # 近处危险能打断当前动作，否则留出反应和一次出手机会，避免多人挤点时反复转头。
                    lock = max(0.7, self.tuning["reaction"]+0.31)
                    priority = 0.42 if now-self.acquired_at < lock else 0.75
                    weight = d * (priority if self.target_id == q.id else 1)
                    if q.brain and q.brain.windup_until:
                        weight *= 0.7
                    help_ally = False
                    if p.team == ZOMBIE:
                        count = sum(1 for ally in allies if ally.brain and ally.brain.target_id == q.id)
                        weight += count * self.tuning["coordination"] * 2
                    elif d > 2.5 and vulnerable:
                        # 优先掩护正在换弹、低血量或刚受伤的队友。贴身威胁仍优先处理。
                        threatened = any(math.dist(a.chest(), q.chest()) < (8 if p.side else 4.5) for a in vulnerable)
                        if threatened and random.random() < self.tuning["coordination"]:
                            weight *= .36 if not p.side else .52
                            help_ally = True
                    if p.team == HUMAN and not p.side and d > 3.5:
                        # 多人遭遇时协同压制一个可见目标。近身时先保护自己。
                        team_fire = sum(1 for a in allies if a.brain and a.brain.target_id == q.id
                                        and math.dist(a.chest(), p.chest()) < 10)
                        weight *= 1 - min(0.42, 0.18*team_fire*self.tuning["coordination"])
                    if weight < score:
                        best, score, protecting = q, weight, help_ally
                elif hint is None:
                    # 声源取一处近似坐标，不直接据此锁定或攻击玩家。
                    recent = len(q.history) > 1 and q.history[-1][0] > now - 0.16
                    moving = recent and math.dist(q.history[-1][1:4], q.history[-2][1:4]) > 0.055
                    if (d < 25 and (q.next_fire > now or q.attack_ready > now)) or (
                            d < 9 and moving and q.ground and not q.crouch):
                        hint = (round(q.x/3)*3, round(q.y), round(q.z/3)*3)
            if best:
                if self.target_id != best.id:
                    # 人类短暂丢失同一近敌的视野后接着反应。仍须通过上面的可见性检查。
                    if p.team != HUMAN or best.id != self.near_enemy_id or now >= self.near_enemy_until:
                        self.acquired_at = now
                    if protecting and now >= self.next_rescue:
                        self.assists += 1
                        self.next_rescue = now + 1.5
                if self.first_contact is None:
                    self.first_contact = now
                self.target_id = best.id
                self.memory = (best.x, best.y, best.z)
                self.seen_at = now
                self.forget_at = now + self.tuning["memory"]
            else:
                self.target_id = 0
                if (hint is None and not p.ability_active(now, "brute") and now >= self.next_share
                        and random.random() < self.tuning["coordination"]):
                    # 仅共享同阵营队员刚才真正看见的位置，不能二次转发。
                    for a in allies:
                        if (a.brain and a.brain.target_id and a.brain.memory and now-a.brain.seen_at < 0.4
                                and math.dist(a.chest(), p.chest()) < 25):
                            hint = tuple(round(v) for v in a.brain.memory)
                            if now > self.seen_at + 0.45 and hint != self.memory:
                                self.shared_hints += 1
                            self.next_share = now + 0.75
                            break
                if hint and now > self.seen_at + 0.45:
                    self.memory = hint
                    self.forget_at = now + self.tuning["memory"] * 0.7
        if now > self.forget_at:
            self.memory = None
        target = room.players.get(self.target_id)
        if target is not None and self._visible(room, target, now):
            return target
        self.target_id = 0
        return None

    def _patrol(self, room: "Room", now: float):
        p = self.p
        if now < self.next_repath or self.route_search is not None:
            return
        done = self.path_i >= len(self.path) and self.seg is None
        if self.memory is not None:
            point = self.memory
            if math.dist(point, (p.x, p.y, p.z)) < 1.3:
                self.memory = None
                self.look_until = now + 0.35
                return
            if not done and self.goal is not None and math.dist(point, self.goal) < 1.25:
                return
        elif done and now >= self.look_until:
            # 优先搜索不同的守点；同一入口拥堵时改变路线。
            goals = [q.brain.goal for q in room.players.values() if q.team == p.team and q.side == p.side
                     and q.alive and q.brain and q.brain.goal is not None]
            def cost(h):
                crowd = sum(1 for goal in goals if math.dist(h, goal) < 3)
                d = math.dist((p.x, p.y, p.z), h)
                return (45 if d < 3 else d) + crowd * self.tuning["coordination"] * 14 + random.random() * 8
            point = min(room.map.holds, key=cost)
        else:
            return
        if now < self.retry_at and (self.memory is None or abs(point[1]-p.y) <= room.map.nav.step_height):
            point = (point[0]+self.flank*2.5, point[1], point[2]-self.flank*2)
        if self._set_goal(room, *point):
            self.next_repath = now + random.uniform(0.45, 0.8)

    # ---------- 丧尸 ----------

    def _zombie(self, room: "Room", now: float, dt: float) -> None:
        p = self.p
        if room.state != "playing":
            return
        if p.pending:
            self._follow(room, now, dt, p.speed(now) * 0.4)
            return
        self.windup_until = 0.0

        tgt = self._sense(room, now)
        if not tgt:
            self.close_since = None
            self._patrol(room, now)
            moving = self._follow(room, now, dt, p.speed(now))
            if not moving:
                p.yaw += self.flank * 2.3 * dt
            elif p.ability_active(now, "brute") and self.memory and math.dist(self.memory, (p.x, p.y, p.z)) < 2.4:
                if now >= p.attack_ready:
                    self._claw(room)
            return

        dx, dz = tgt.x - p.x, tgt.z - p.z
        dist, dy = math.hypot(dx, dz), tgt.y - p.y
        reach = room.cfg.attack["range"] * p.scale() - 0.18
        tolerance = room.cfg.attack["heightTolerance"]
        nav = room.map.nav
        heading = math.atan2(-dx, -dz)
        p.yaw = _turn(p.yaw, heading, 9 * dt)
        p.pitch = _turn(p.pitch, math.atan2(tgt.chest()[1] - p.eye()[1], dist), 6 * dt)
        aligned = math.cos(heading - p.yaw) > 0.91
        # 同一目标已有贴身追兵时，后排卡侧路。错开挥爪时机，避免十几人把彼此堵死。
        intercept = False
        committed = False
        if dist < 9 and not room.coop:
            same = [a for a in room.players.values() if a is not p and a.team == ZOMBIE and a.alive
                    and a.brain and a.brain.target_id == tgt.id and abs(a.y-tgt.y) < 1.9]
            closer = sum(1 for a in same if math.hypot(a.x-tgt.x, a.z-tgt.z) < min(3.2, dist-0.15))
            intercept = closer >= 2
            committed = any(a.brain.claw_target == tgt.id and now-a.brain.last_claw < 0.34 for a in same)
        # 发现目标与确认进入抓取范围是两个判断。横移骗过挥爪、及时后撤均能避开。
        # 能跳起够到的目标允许提前反应，但真正挥爪仍须在高度限制内。
        if dist > reach+0.36 or not -tolerance < dy < tolerance+nav.jump_height or not aligned:
            self.close_since = None
        elif self.close_since is None or self.close_target != tgt.id:
            self.close_since = now
            self.close_target = tgt.id
        action_time = self.tuning["reaction"]/self.skill + self.CLAW_DELAY
        ready = (self.close_since is not None and now-self.close_since >= action_time
                 and now >= max(self.stun_until, p.attack_ready))
        if ready and dist <= reach and abs(dy) < tolerance and not committed and not intercept:
            self._claw(room)
            return
        if aligned and now > self.acquired_at + self.tuning["reaction"]:
            self._zombie_ability(room, now, dist, dy)
        if now >= self.next_repath and self.route_search is None:
            goal = self.goal
            done = self.path_i >= len(self.path)
            changed = goal is None or math.dist(goal, (tgt.x, tgt.y, tgt.z)) > 1.1
            # 优先走到目标所在层。只有沿路走到尽头仍差一点高度，才在箱沿下起跳挥爪。
            if (done and not changed and dist <= reach and tolerance <= dy < tolerance + nav.jump_height
                    and p.ground and not p.crouch and room.map.box_free(
                        p.x-nav.radius, p.y+nav.height, p.z-nav.radius,
                        p.x+nav.radius, p.y+nav.height+nav.jump_height, p.z+nav.radius)):
                if ready:
                    self.path = [(p.x, p.y, p.z, JUMP_UP, False)]
                    self.path_i = 0
            elif changed or (done and (dist > reach or abs(dy) >= tolerance)):
                # 跨层追击时侧移几米可能把目标从窄桥偏到桥底，先对准正确的落脚层。
                if abs(dy) > nav.step_height:
                    side = 0
                elif intercept:
                    side = self.flank*(2.6+p.id%3*0.65)
                else:
                    side = self.flank*min(2.5, dist*0.2) if dist > 6 and random.random() < self.tuning["coordination"] else 0
                if self._set_goal(room, tgt.x + side*math.cos(heading), tgt.y, tgt.z - side*math.sin(heading)):
                    self.next_repath = now + random.uniform(0.26, 0.49)

        speed = p.speed(now)
        if p.ability_active(now, "leap"):
            speed = max(speed, p.zcfg()["ability"]["forward"])
        self._follow(room, now, dt, speed)

    def _claw(self, room: "Room") -> None:
        p = self.p
        self.close_since = None
        room.on_attack(p, {"d": [-math.sin(p.yaw), 0.0, -math.cos(p.yaw)]})
        if p.pending and p.pending[0] == "claw":
            self.windup_until = p.pending[1]
            self.last_claw = room.now
            self.claw_target = self.target_id

    def _zombie_ability(self, room: "Room", now: float, dist: float, dy: float) -> None:
        p = self.p
        if now < max(p.ability_ready, self.next_skill):
            return
        self.next_skill = now + 0.65
        ab = p.zcfg()["ability"]
        aid = ab["id"]
        use = ((aid == "frenzy" and dist < 16)
               or (aid == "leap" and 3.5 < dist < 9 and abs(dy) < 1)
               or (aid == "ironhide" and now - p.last_hurt < 0.5)
               or (aid == "cloak" and dist > 6)
               or (aid == "hook" and ab["minDistance"] < dist < ab["range"])
               or (aid == "brute" and 3 < dist < 10 and now - p.last_hurt < 0.8))
        if use and random.random() < self.tuning["skill"] and room.use_ability(p):
            self.skill_uses += 1

    # ---------- 人类 ----------

    def _pick_hold(self, room: "Room", away_from: Player | None = None) -> None:
        holds = room.map.holds if self.stalls >= 2 else room.active_holds or room.map.holds
        if (room.mode == "infection" and len(room.players) >= 12 and self.stalls < 2
                and len(holds) > max(2, len(room.players)//5)):
            # 双母体局分成两到三组互保，每组选一个可容纳队友的阵地。初始候选仍由房间随机抽取。
            holds = sorted(holds, key=lambda h:-h[1])[:max(2, len(room.players)//5)]
        if not holds:
            self.hold = None
            return
        if away_from is not None:
            # 撤退时兼顾距离、行进方向、地势和友军。不要穿过目标奔向地图另一端。
            p = self.p
            allies = [a for a in room.players.values() if a is not p and a.alive and a.team == HUMAN]
            dx, dz = away_from.x-p.x, away_from.z-p.z
            def value(h):
                distance = math.dist(h, (p.x, p.y, p.z))
                if distance < 3:
                    return -100
                heading = ((h[0]-p.x)*dx+(h[2]-p.z)*dz)/(distance*max(0.1, math.hypot(dx, dz)))
                support = sum(1 for a in allies if math.dist((a.x, a.y, a.z), h) < 5)
                return (2*min(h[1], 4)-distance*0.26-heading*10+
                        self.tuning["coordination"]*min(support, 2)*4-self.bias*0.2*max(0, support-3))
            self.hold = tuple(max(room.map.holds, key=value))
        else:
            # 开局：挑一个人最少的点，免得所有机器人挤在一起
            counts = {i: 0 for i in range(len(holds))}
            for q in room.players.values():
                if q.brain is not None and q is not self.p and q.brain.hold is not None:
                    for i, h in enumerate(holds):
                        if (h[0], h[1], h[2]) == q.brain.hold:
                            counts[i] += 1
            if len(holds) > 1 and room.now < self.retry_at and self.failed_hold:
                for i, h in enumerate(holds):
                    if tuple(h) == self.failed_hold:
                        counts[i] += len(room.players)
            # 真人附近优先组成两到三人小组，避免挤在同一个落脚点。
            leaders = [a for a in room.players.values() if not a.is_bot and a.alive and a.team == HUMAN]
            def quality(k):
                x,y,z = holds[k]
                nearest = min((math.dist((a.x,a.y,a.z),holds[k]) for a in leaders),default=20)
                teamwork = (min(y,5)*1.6 + max(0,18-nearest)*.33 + (2 if counts[k]==1 else 0))
                return teamwork*self.tuning["coordination"] - counts[k]**2*1.4 + random.uniform(0,1.3)
            i = max(counts,key=quality)
            self.hold = (holds[i][0], holds[i][1], holds[i][2])
        self.need_path = True

    def _escape_contact(self, room: "Room", target: Player, now: float) -> None:
        """先脱离面前的抓取，再前往下一处阵地。高台边缘优先保留退路。"""
        p = self.p
        if now < max(self.next_escape, self.next_search) or not p.ground or not room.path_budget:
            return
        self.next_escape = now+0.85
        nav = room.map.nav
        dx, dz = p.x-target.x, p.z-target.z
        angle = math.atan2(dx, dz)
        options = []
        for turn in (0, 0.72, -0.72, 1.25, -1.25):
            yaw = angle+turn*self.flank
            n = nav.nearest_node(p.x+math.sin(yaw)*4.5, p.y, p.z+math.cos(yaw)*4.5, playable=True)
            if n < 0:
                continue
            x, y, z = nav.pos(n)
            dist = math.hypot(x-p.x, z-p.z)
            if (dist < 2 or y > p.y+0.5 or (x-p.x)*dx+(z-p.z)*dz <= 0
                    or not room.map.line_of_sight(p.chest(), (x, y+1, z))):
                continue
            crowd = sum(1 for a in room.players.values() if a is not p and a.alive and a.team == HUMAN
                        and abs(a.y-y) < 1.8 and math.hypot(a.x-x, a.z-z) < 1.4)
            score = math.hypot(x-target.x, z-target.z)-abs(y-p.y)*0.8-crowd
            options.append((score, x, y, z))
        if options:
            _, x, y, z = max(options)
            if self._set_goal(room, x, y, z):
                self.need_path = False
                self.continue_path = True

    def _human(self, room: "Room", now: float, dt: float) -> None:
        p = self.p
        if self.rally_until and now >= self.rally_until:
            self.hold = None
            self.rally_until = 0.0
        # 合作模式的守卫分配给仍活着的真人，在其身边战斗。标记和紧急撤离优先。
        if room.coop and now >= max(self.rally_until, self.next_think, self.next_flee - 4.0):
            self.next_think = now + random.uniform(0.65, 1.05)
            leaders = [q for q in room.players.values() if q is not p and q.team == HUMAN and q.alive and not q.is_bot]
            if leaders:
                leader = leaders[p.id % len(leaders)]
                distance = math.dist(leader.chest(), p.chest())
                if distance > 5 or distance < 1.4 or self.hold is None:
                    # 分守真人两翼。只在队形散开或挤得过近时重排，转动视角不会带着队友打转。
                    guards = [q for q in room.players.values() if q.brain and q.team == HUMAN]
                    flank = 2.6 if guards.index(p) % 2 else -2.6
                    self.hold = (leader.x + flank * math.cos(leader.yaw), leader.y,
                                 leader.z - flank * math.sin(leader.yaw))
                    self.need_path = True
        tgt = self._sense(room, now) if room.state == "playing" else None
        eye = p.eye()
        if tgt:
            distance = math.dist(eye, tgt.chest())
            self.near_enemy_id = tgt.id
            # 休闲档扫描较慢，至少给下一轮扫描一次重新发现目标的机会。
            grace = max(0.5, 2 * self.tuning["reaction"])
            self.near_enemy_until = now + grace if distance < 5 else 0.0
            self._choose_weapon(room, now, distance)
        if (not p.hero and p.weapon == p.loadout[2] and (p.pending or now < self.keep_knife_until)
                and (self.seg is None or self.seg[3][3] == WALK)):
            # 先站稳挥刀，避免拔刀、前摇期间自己跑出命中范围。跳跃和下落仍照常完成。
            self.path.clear()
            self.seg = self.goal = None
            self.continue_path = self.anchor = False
            self.need_path = True
        elif p.hero and not self.rally_until:
            # 持刀后沿可通行路线接近目标。丢失视野时只跟随最后一次感知的位置。
            if not tgt:
                self._patrol(room, now)
            elif math.dist(eye, tgt.chest()) < p.knife_reach("light") * .8:
                if self.seg is None or self.seg[3][3] == WALK:
                    self.path.clear()
                    self.seg = self.goal = None
                    self.continue_path = self.anchor = False
            elif now >= self.next_repath and self._set_goal(room, tgt.x, tgt.y, tgt.z):
                self.next_repath = now + .35
        elif room.mode == "defuse" and (room.planted or not self.rally_until):
            if now >= self.next_repath:
                point = room.bot_destination(p)
                if math.dist(point, (p.x, p.y, p.z)) < .85:
                    self.next_repath = now + .5
                elif self._set_goal(room, *point):
                    self.next_repath = now + 1.1
        elif p.side and not self.rally_until:
            # 枪战时跨层巡逻。被压制先找能遮挡敌方视线的近处落脚点，领先时不盲目追人。
            if not tgt:
                self._patrol(room, now)
            elif now >= self.next_repath:
                dist = math.dist(eye, tgt.chest())
                behind = room.scores[p.side] < room.scores[tgt.side]
                urgent = behind and room.state_ends - now < 35
                retreat = p.reload_end > now or p.hp < p.max_hp * 0.45
                preferred = 6 if urgent else 13 if retreat else 10
                advance = max(-4.0, min(5.0, dist - preferred))
                dx = (tgt.x - p.x) / max(0.1, dist)
                dz = (tgt.z - p.z) / max(0.1, dist)
                spots = []
                for side in (self.flank, -self.flank):
                    for offset in (2.2, 4.5):
                        n = room.map.nav.nearest_node(p.x+dx*advance-dz*side*offset, p.y, p.z+dz*advance+dx*side*offset)
                        if n < 0:
                            continue
                        x, y, z = room.map.nav.pos(n)
                        covered = not room.map.line_of_sight(tgt.eye(), (x, y + 1.3, z))
                        cost = abs(y-p.y) * 3 + offset + (0 if side == self.flank else 1)
                        cost += 6 if covered != retreat else 0
                        # 友军已在使用这个角落时，从另一侧拉开，避免一排人重合在门口。
                        crowd = sum(1 for a in room.players.values() if a is not p and a.alive and a.side == p.side
                                    and abs(a.y-y) < 1.8 and math.hypot(a.x-x, a.z-z) < 2.4)
                        cost += self.tuning["coordination"]*crowd*4
                        spots.append((cost, x, y, z))
                if spots:
                    _, x, y, z = min(spots)
                    if self._set_goal(room, x, y, z):
                        if retreat:
                            self.cover_moves += 1
                        self.next_repath = now + random.uniform(0.8, 1.4)
                        self.flank *= -1
        else:
            if self.hold is None:
                self._pick_hold(room)
            if self.need_path and self.hold is not None:
                jx, jz = 0.0, 0.0
                if not room.coop:
                    # 准备阶段预留彼此的撤离和转身空间。使用不同环位，不能所有人贴到同一根柱子。
                    angle = p.id*2.39996
                    radius = 1.75+(p.id%3)*0.5
                    jx, jz = math.cos(angle)*radius, math.sin(angle)*radius
                    x, y, z = self.hold
                    nav = room.map.nav
                    spot = nav.nearest_node(x+jx, y, z+jz, playable=True)
                    if spot < 0 or abs(nav.ys[spot]-y) > 0.5:
                        jx, jz = jx*0.32, jz*0.32
                if self._set_goal(room, self.hold[0] + jx, self.hold[1], self.hold[2] + jz):
                    self.need_path = False
            if tgt and now >= self.next_flee and len(room.map.holds) > 1:
                dist = math.dist(eye, tgt.chest())
                visible = [q for q in room.players.values() if q.alive and q.team==ZOMBIE
                           and math.dist(q.chest(),eye)<9 and self._visible(room,q,now)]
                pressured = len(visible)>=2 or p.reload_end>now
                limit = 4.2 + self.tuning["coordination"]*(3.6 if pressured else 1.2)
                if dist < limit:
                    guards = sum(1 for a in room.players.values() if a is not p and a.team == HUMAN and a.alive
                                 and a.reload_end <= now and math.dist(a.chest(), eye) < 6.5)
                    # 留下一部分有弹药的队员断后，避免所有人同一帧放弃高台。
                    stay = guards and not pressured and p.reload_end <= now and dist > 2.8 and (
                        (p.id+tgt.id)%4 < self.tuning["coordination"]*2)
                    if stay:
                        self.next_flee = now+0.4
                    else:
                        self.next_flee = now+2.9-self.tuning["coordination"]
                        self.rally_until = 0.0
                        self._pick_hold(room, away_from=tgt)
            if tgt and not p.side and not p.hero and math.dist(eye, tgt.chest()) < 4.5:
                self._escape_contact(room, tgt, now)

        old_x, old_z = p.x, p.z
        moving = self._follow(room, now, dt, p.speed(now))
        if p.hero_id == "falcon":
            p.move_input = (p.x - old_x, p.z - old_z)
            p.last_move = now
        if room.state != "playing":
            self.target_id = 0
            return
        if not tgt:
            if self.memory:
                x, y, z = self.memory
                p.yaw = _turn(p.yaw, math.atan2(p.x-x, p.z-z), 5.5*dt)
            elif not moving:
                p.yaw += self.flank * dt * 1.4
            if p.pending or now < self.near_enemy_until:
                return
            self._choose_weapon(room, now, math.inf)
            w = room.cfg.weapons[p.weapon]
            if p.ammo[p.weapon][0] < w["mag"] * 0.35:
                room.start_reload(p)
            return

        # 按移步后的真实位置计算方向，避免边退边瞄时用上一帧的眼位。
        eye = p.eye()
        w = room.cfg.weapons[p.weapon]
        aim = tgt.eye() if w["slot"] != "melee" and (p.id + tgt.id) % 10 < self.tuning["skill"] * 4 else tgt.chest()
        dx, dy, dz = aim[0] - eye[0], aim[1] - eye[1], aim[2] - eye[2]
        flat = math.hypot(dx, dz)
        if w["slot"] != "melee" and flat > w["range"]:
            return
        want_yaw = math.atan2(-dx, -dz)
        want_pitch = math.atan2(dy, flat)
        p.yaw = _turn(p.yaw, want_yaw, (5.0 + 5.0 * self.skill) * dt)
        p.pitch = _turn(p.pitch, want_pitch, 6.0 * dt)

        if not p.hero and w["slot"] != "melee" and p.ammo[p.weapon][0] <= 0:
            room.start_reload(p)
            return
        reaction = self.tuning["reaction"] / self.skill
        if (p.hero and not p.pending and now >= max(self.next_skill, p.ability_ready)
                and ((p.hero_id in ('overdrive', 'falcon') and flat < 4) or (p.hero_id == 'guardian' and flat < 5)
                     or (p.hero_id == 'dash' and 3 < flat < 6 and abs(tgt.y-p.y) < .8))):
            self.next_skill = now + 0.75
            direction = (dx, 0, dz) if p.hero_id == "dash" else None
            if random.random() < self.tuning["skill"] and room.use_ability(p, direction):
                if p.motion:
                    self.path.clear()
                    self.seg = self.goal = None
                    self.need_path = True
                self.skill_uses += 1
        off = abs((want_yaw - p.yaw + math.pi) % (2 * math.pi) - math.pi)
        if now - self.acquired_at < reaction or off > 0.12 or now < p.next_fire or now < p.reload_end:
            return
        if w["slot"] == "melee":
            # 普通守卫优先快刀，距离不够再蓄力。绯隼用轻击触发瞬移，其他英雄保留接敌重击。
            distance = math.hypot(dx, dy, dz)
            heavy = distance > p.knife_reach("light") or (
                p.hero and p.hero_id != "falcon" and (flat > 1.6 or now - self.acquired_at < 1.6)
                and distance <= p.knife_reach("heavy"))
            if distance <= p.knife_reach("heavy" if heavy else "light"):
                cp = math.cos(p.pitch)
                room.start_knife(p, heavy, (-math.sin(p.yaw)*cp, math.sin(p.pitch), -math.cos(p.yaw)*cp))
            return
        # 实际射击方向 = 当前朝向 + 散布。机器人的散布比枪本身的大，不然就成自瞄了。
        tracking = 1.0
        if not p.side and not moving:
            tracking -= min(0.32, max(0, now-self.acquired_at-reaction)*0.3)
        spread = w["spread"] + self.tuning["error"]*tracking/self.skill + (0.02 if moving else 0.0)
        dirs = []
        for _ in range(w["pellets"]):
            yaw = p.yaw + random.gauss(0.0, spread)
            pitch = p.pitch + random.gauss(0.0, spread)
            cp = math.cos(pitch)
            dirs.append((-math.sin(yaw) * cp, math.sin(pitch), -math.cos(yaw) * cp))
        room.shoot(p, eye, dirs, now)

    def _choose_weapon(self, room: "Room", now: float, distance: float) -> None:
        """近身时优先使用现有弹药，脱离危险再切回主武器、换弹。"""
        p = self.p
        if p.hero or p.pending:
            return
        primary, sidearm, knife = p.loadout
        main_mag, main_res = p.ammo[primary]
        side_mag, side_res = p.ammo[sidearm]
        in_reach = distance <= max(p.knife_reach("light"), p.knife_reach("heavy"))
        if p.reload_end > now:
            # 换弹快结束时等它完成，否则优先使用另一把有子弹的枪。
            if distance >= 5 or p.reload_end - now <= 0.25:
                return
            backup = sidearm if p.weapon == primary else primary
            if p.ammo[backup][0]:
                use = backup
            elif in_reach:
                use = knife
            else:
                return
        elif p.weapon == sidearm and side_mag and distance <= 9:
            return
        elif main_mag or ((main_res or p.id == room.survivor_id) and distance > 9.0):
            use = primary
        elif side_mag:
            use = sidearm
        elif in_reach:
            use = knife
        elif main_res or p.id == room.survivor_id:
            use = primary
        elif side_res:
            use = sidearm
        else:
            use = knife
        # 只在确实要用刀时延长持刀时间，避免一到射程边界就来回切换。
        if use == knife and in_reach:
            self.keep_knife_until = now + 0.5
        elif p.weapon == knife and now < self.keep_knife_until:
            return
        if use != p.weapon:
            room.on_switch(p, {"w": use})
