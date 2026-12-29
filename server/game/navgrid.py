"""机器人的寻路网格，从地图的盒子自动生成。

做法（简化版的"分层高度场"）：
1. 把俯视图切成 0.5 米的小格。每一格的中心点往下看，凡是能站住脚的盒子顶面都算一个"节点"。
   同一格可以有好几层节点（比如地面一层、头顶的走廊一层）。
2. 相邻的节点之间连边：走路、跳上、下落，或跳过两段平台之间的断口。
3. 寻路就是在这张图上跑 A*。

这样地图只要改了盒子，机器人自动就认识新路，不用手工摆路点。
"""
from __future__ import annotations

import heapq
import math
from typing import TYPE_CHECKING, Iterator

if TYPE_CHECKING:
    from .gamemap import Box, GameMap

CELL = 0.5          # 小格边长
RADIUS = 0.35       # 机器人的半径：离墙太近的格子不算能走
HEIGHT = 1.8        # 站立高度
CROUCH = 1.2        # 蹲下高度
STEP = 0.5          # 不用跳就能迈上去的高度（楼梯）
JUMP = 1.06         # 无角色配置的离线地图检查使用默认高度
MAX_DROP = 12.0     # 再高就不往下跳了

WALK, JUMP_UP, DROP, JUMP_GAP = 0, 1, 2, 3
JUMPS = (JUMP_UP, JUMP_GAP)

Waypoint = tuple[float, float, float, int, bool]  # x, y, z, 到达这一点的方式, 是否要蹲着


class NavGrid:
    def __init__(self, gmap: "GameMap"):
        self.map = gmap
        cfg = gmap.navigation
        self.radius = cfg.get("radius", RADIUS)
        self.height = cfg.get("height", HEIGHT)
        self.crouch_height = cfg.get("crouchHeight", CROUCH)
        self.step_height = cfg.get("stepHeight", STEP)
        self.jump_height = JUMP
        self.gap_cells = 5
        if cfg:
            # 客户端固定积分每步先减速度，再更新位置。
            jump, g = cfg["jumpSpeed"], cfg["gravity"]
            steps = math.floor(120 * jump / g)
            self.jump_height = steps * (jump - g * (steps + 1) / 240) / 120
            # 给起跳和落地留出余量，最多探查前方 3 米，避免极端配置拖慢建图。
            air = max(0, 2 * jump / g - 1 / 120)
            self.gap_cells = min(6, int(cfg["speed"] * air * 0.8 / CELL))
        self.x0 = gmap.min[0]
        self.z0 = gmap.min[2]
        self.nx = int(math.ceil((gmap.max[0] - gmap.min[0]) / CELL))
        self.nz = int(math.ceil((gmap.max[2] - gmap.min[2]) / CELL))
        self.xs: list[float] = []
        self.ys: list[float] = []
        self.zs: list[float] = []
        self.crouch: list[bool] = []
        self.cols: dict[tuple[int, int], list[int]] = {}
        self.adj: list[list[tuple[int, float, int]]] = []
        self._build_edges(self._build_nodes())
        # 追击目标可能在空气墙、不可达屋顶等隔离层附近，不能反复对这些节点做全图搜索。
        root = self.nearest_node(*gmap.spawns_human[0][:3]) if gmap.spawns_human else -1
        self.playable = self.reachable_from(root) if root >= 0 else set()

    # ---------- 生成节点 ----------

    def _build_nodes(self) -> list[Box]:
        gmap = self.map
        boxes = gmap.boxes
        supports = []
        r = self.radius
        for ix in range(self.nx):
            cx = self.x0 + (ix + 0.5) * CELL
            for iz in range(self.nz):
                cz = self.z0 + (iz + 0.5) * CELL
                # 与客户端一样，以整个脚底的开区间判断支撑。不能拿较低的中心点穿入台阶。
                under = [boxes[i] for i in gmap.query(cx-r, cz-r, cx+r, cz+r)
                         if boxes[i][0] < cx+r and boxes[i][3] > cx-r
                         and boxes[i][2] < cz+r and boxes[i][5] > cz-r]
                if not under:
                    continue
                for h in sorted({b[4] for b in under}):
                    # 顶面上方紧挨着别的盒子（比如被上一级台阶盖住），那这里其实站不了
                    if any(b[1] <= h + 1e-6 and b[4] > h + 1e-6 for b in under):
                        continue
                    if gmap.box_free(cx - r, h + 0.002, cz - r, cx + r, h + self.height, cz + r):
                        need_crouch = False
                    elif gmap.box_free(cx - r, h + 0.002, cz - r, cx + r, h + self.crouch_height, cz + r):
                        need_crouch = True
                    else:
                        continue
                    self.cols.setdefault((ix, iz), []).append(len(self.xs))
                    self.xs.append(cx)
                    self.ys.append(h)
                    self.zs.append(cz)
                    self.crouch.append(need_crouch)
                    supports.append(next(b for b in under if b[4] == h))
        self.adj = [[] for _ in self.xs]
        return supports

    # ---------- 连边 ----------

    def _level_node(self, ix: int, iz: int, h: float) -> int:
        """(ix, iz) 这一格里，和高度 h 相差不超过一步的节点；没有返回 -1。"""
        best = -1
        best_d = self.step_height + 1e-6
        for n in self.cols.get((ix, iz), ()):
            d = abs(self.ys[n] - h)
            if d <= best_d:
                best, best_d = n, d
        return best

    def _build_edges(self, supports: list[Box]) -> None:
        gmap = self.map
        ys = self.ys
        r = self.radius
        diag = CELL * math.sqrt(2.0)

        def connected(a: int, b: int) -> bool:
            # 两个相邻格心各自能站住，脚底仍可能在中间失去支撑（窄断桥、并排楼梯）。
            left, right = supports[a], supports[b]
            return left is right or (left[3]+2*r > right[0] and right[3]+2*r > left[0]
                                     and left[5]+2*r > right[2] and right[5]+2*r > left[2])

        for (ix, iz), nodes in self.cols.items():
            for a in nodes:
                ha = ys[a]
                top_a = ha + (self.crouch_height if self.crouch[a] else self.height)
                # 四个正方向：走 / 跳上 / 跳下
                straight: dict[tuple[int, int], int] = {}
                for sx, sz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    b = self._level_node(ix + sx, iz + sz, ha)
                    if b >= 0 and connected(a, b):
                        straight[(sx, sz)] = b
                        self.adj[a].append((b, CELL + abs(ys[b] - ha) * 0.5, WALK))
                        continue
                    if self.crouch[a]:
                        continue  # 蹲着的地方（通风管）不能起跳
                    # 断桥、哨台和车顶。整个跳跃通道都要容得下站立的人和跳跃弧顶。
                    for step in range(1 if b >= 0 else 2, self.gap_cells + 1):
                        b = self._level_node(ix + sx * step, iz + sz * step, ha)
                        if b < 0:
                            continue
                        if not self.crouch[b] and ys[b] - ha <= self.jump_height:
                            ax, az, bx, bz = self.xs[a], self.zs[a], self.xs[b], self.zs[b]
                            if gmap.box_free(min(ax, bx)-r, max(ha, ys[b])+0.002, min(az, bz)-r,
                                             max(ax, bx)+r, top_a+self.jump_height, max(az, bz)+r):
                                self.adj[a].append((b, step * CELL + 1.5, JUMP_GAP))
                        break
                    # 走不过去，就往前看 1~3 格，找能跳上去或跳下去的落脚点。
                    # 要看 3 格是因为紧贴箱子侧面的那一圈格子离箱子太近，本身不算能走。
                    jumped = dropped = False
                    for step in (1, 2, 3):
                        jx, jz = ix + sx * step, iz + sz * step
                        for b in self.cols.get((jx, jz), ()):
                            hb = ys[b]
                            dh = hb - ha
                            ax, az = self.xs[a], self.zs[a]
                            bx, bz = self.xs[b], self.zs[b]
                            lo_x, hi_x = min(ax, bx) - r, max(ax, bx) + r
                            lo_z, hi_z = min(az, bz) - r, max(az, bz) + r
                            if self.step_height < dh <= self.jump_height and not jumped and not self.crouch[b]:
                                # 先原地跳到 hb 的高度（头顶要有空间），再平移过去
                                if gmap.box_free(ax - r, top_a, az - r, ax + r, hb + self.height, az + r) and \
                                        gmap.box_free(lo_x, hb + 0.05, lo_z, hi_x, hb + self.height, hi_z):
                                    self.adj[a].append((b, step * CELL + 1.5, JUMP_UP))
                                    jumped = True
                            elif -MAX_DROP <= dh < -self.step_height and not dropped:
                                # 先在原高度平移到落点正上方，再掉下去
                                if gmap.box_free(lo_x, ha + 0.05, lo_z, hi_x, ha + self.height, hi_z) and \
                                        gmap.box_free(bx - r, hb + self.step_height, bz - r, bx + r, ha + 0.05, bz + r):
                                    self.adj[a].append((b, step * CELL + 0.5 - dh * 0.1, DROP))
                                    dropped = True
                        if jumped and dropped:
                            break
                # 四个斜方向：只有两条直边都能走时才允许斜着走，避免擦着墙角穿过去
                for sx, sz in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                    if (sx, 0) in straight and (0, sz) in straight:
                        b = self._level_node(ix + sx, iz + sz, ha)
                        if (b >= 0 and connected(a, b) and abs(ys[straight[(sx, 0)]] - ha) < 0.3
                                and abs(ys[straight[(0, sz)]] - ha) < 0.3):
                            self.adj[a].append((b, diag + abs(ys[b] - ha) * 0.5, WALK))

    # ---------- 查询 ----------

    def cell_of(self, x: float, z: float) -> tuple[int, int]:
        return (int((x - self.x0) // CELL), int((z - self.z0) // CELL))

    def nearest_node(self, x: float, y: float, z: float, playable: bool = False) -> int:
        """离 (x, y, z) 最近的节点。人可能在空中或贴着墙，所以在周围几格里找，优先脚下的。"""
        ix, iz = self.cell_of(x, z)
        best = -1
        best_cost = 1e9
        for ring in range(0, 5):
            for jx in range(ix - ring, ix + ring + 1):
                for jz in range(iz - ring, iz + ring + 1):
                    if max(abs(jx - ix), abs(jz - iz)) != ring:
                        continue
                    for n in self.cols.get((jx, jz), ()):
                        if playable and n not in self.playable:
                            continue
                        dy = y - self.ys[n]
                        # 在节点上方（跳起来 / 往下掉）比在节点下方合理得多
                        vertical = dy * 0.5 if dy >= -0.3 else -dy * 4.0
                        cost = math.hypot(self.xs[n] - x, self.zs[n] - z) + vertical
                        if cost < best_cost:
                            best, best_cost = n, cost
            if best >= 0 and ring >= 1:
                break
        return best

    def pos(self, n: int) -> tuple[float, float, float]:
        return (self.xs[n], self.ys[n], self.zs[n])

    # ---------- A* ----------

    def find_path(self, start: int, goal: int, max_expand: int = 6000, avoid: set[int] | None = None) -> list[int] | None:
        """单次查询，超出预算时返回当前最接近目标的路径。"""
        return next(self.search(start, goal, max_expand, avoid, partial=True)) or None

    def search(self, start: int, goal: int, budget: int, avoid: set[int] | None = None,
               *, partial: bool = False) -> Iterator[list[int] | None]:
        """分帧 A*。每用完一份预算产出 None，保留待搜索节点。无路可走时产出空列表。"""
        if start < 0 or goal < 0:
            yield []
            return
        if start == goal:
            yield [start]
            return
        xs, ys, zs, adj = self.xs, self.ys, self.zs, self.adj
        gx, gy, gz = xs[goal], ys[goal], zs[goal]

        def h(n: int) -> float:
            return math.sqrt((xs[n] - gx) ** 2 + (ys[n] - gy) ** 2 + (zs[n] - gz) ** 2)

        g_cost = {start: 0.0}
        parent: dict[int, int] = {}
        open_heap = [(h(start), start)]
        closed: set[int] = set()
        closest, closest_h = start, h(start)
        expanded = 0
        while open_heap:
            _, cur = heapq.heappop(open_heap)
            if cur in closed:
                continue
            if cur == goal:
                closest = goal
                break
            if expanded >= budget:
                if partial:
                    break
                yield None
                expanded = 0
            closed.add(cur)
            expanded += 1
            g_cur = g_cost[cur]
            for nxt, cost, _kind in adj[cur]:
                if nxt in closed:
                    continue
                g_new = g_cur + cost + (8.0 if avoid and nxt in avoid else 0.0)
                if g_new < g_cost.get(nxt, 1e18):
                    g_cost[nxt] = g_new
                    parent[nxt] = cur
                    hn = h(nxt)
                    if hn < closest_h:
                        closest, closest_h = nxt, hn
                    heapq.heappush(open_heap, (g_new + hn, nxt))
        if closest != goal and (not partial or closest == start):
            yield []
            return
        path = [closest]
        while path[-1] != start:
            path.append(parent[path[-1]])
        path.reverse()
        yield path

    def edge_kind(self, a: int, b: int) -> int:
        for n, _c, kind in self.adj[a]:
            if n == b:
                return kind
        return WALK

    def _walk_line(self, a: int, b: int) -> bool:
        """a 到 b 能不能走直线：沿线每隔 0.18 米取一个点，每个点所在的格子都得有同一层的节点。"""
        ax, ay, az = self.pos(a)
        bx, by, bz = self.pos(b)
        length = math.hypot(bx - ax, bz - az)
        steps = max(1, math.ceil(length / 0.18))
        for i in range(1, steps):
            t = i / steps
            x, z = ax + (bx - ax) * t, az + (bz - az) * t
            y = ay + (by - ay) * t
            ix, iz = self.cell_of(x, z)
            ok = False
            for n in self.cols.get((ix, iz), ()):
                if abs(self.ys[n] - y) <= 0.3 and not self.crouch[n]:
                    ok = True
                    break
            support = self.map.ground_below(x, y+0.01, z, self.radius)
            if not ok or support is None or abs(support-y) > 0.025:
                return False
            if not self.map.box_free(x-self.radius, y+0.002, z-self.radius,
                                                  x+self.radius, y+self.height, z+self.radius):
                return False
        return True

    def waypoints(self, path: list[int], simplify: bool = True) -> list[Waypoint]:
        """把节点序列变成机器人实际要走的路点，顺便把格子路径的锯齿拉直。"""
        if not path:
            return []
        kinds = [WALK] + [self.edge_kind(path[i], path[i + 1]) for i in range(len(path) - 1)]
        out: list[Waypoint] = []
        i = 0
        n = len(path)
        while i < n - 1:
            j = i + 1
            if simplify and kinds[j] == WALK and not self.crouch[path[i]]:
                # 往前最多看 12 个节点，找最远的、能直线走到的那个
                far = min(n - 1, i + 12)
                k = far
                while k > i + 1:
                    if all(kinds[m] == WALK for m in range(i + 1, k + 1)) and \
                            abs(self.ys[path[k]] - self.ys[path[i]]) < 0.3 and self._walk_line(path[i], path[k]):
                        break
                    k -= 1
                j = k
            node = path[j]
            out.append((self.xs[node], self.ys[node], self.zs[node], kinds[j], self.crouch[node]))
            i = j
        return out

    def reachable_from(self, start: int) -> set[int]:
        """从 start 出发能到的所有节点（验证地图时用）。"""
        seen = {start}
        stack = [start]
        while stack:
            cur = stack.pop()
            for nxt, _c, _k in self.adj[cur]:
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return seen
