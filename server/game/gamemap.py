"""地图：读 shared/maps/*.json，提供射线检测和范围查询。

地图的全部几何就是一堆轴对齐的盒子，地板也是盒子。客户端拿同一份 JSON 去画画面、做碰撞，
服务端拿它判断子弹有没有被墙挡住、给机器人生成寻路网格。

盒子在 JSON 里是一行数组：[x0, y0, z0, x1, y1, z1, 材质序号, 标志, 染色序号]
标志：0 = 实体（看得见也挡人），1 = 纯装饰（看得见但不挡），2 = 空气墙（看不见但挡人）
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from .geometry import ray_aabb

FLAG_SOLID = 0
FLAG_DECOR = 1
FLAG_CLIP = 2

Box = tuple[float, float, float, float, float, float]


class GameMap:
    CELL = 4.0  # 空间网格的格子边长（米）

    def __init__(self, data: dict):
        self.data = data
        self.id: str = data["id"]
        self.name: str = data["name"]
        # 只保留会挡东西的盒子
        self.boxes: list[Box] = [tuple(b[:6]) for b in data["boxes"] if b[7] != FLAG_DECOR]
        # 子弹只被"看得见的实体"挡住，空气墙不挡子弹
        self.bullet_boxes: list[bool] = [b[7] == FLAG_SOLID for b in data["boxes"] if b[7] != FLAG_DECOR]
        bmin, bmax = data["bounds"]["min"], data["bounds"]["max"]
        self.min = (float(bmin[0]), float(bmin[1]), float(bmin[2]))
        self.max = (float(bmax[0]), float(bmax[1]), float(bmax[2]))
        self.spawns_human: list[list[float]] = data["spawns"]["human"]
        self.spawns_zombie: list[list[float]] = data["spawns"]["zombie"]
        self.holds: list[list[float]] = data.get("holds", [])
        self._build_grid()
        self._nav = None
        self.navigation = {}

    def configure_navigation(self, player: dict) -> None:
        """导航缓存只依赖可通行尺寸和跳跃配置，规则版本变化时按需重算。"""
        keys = ("radius", "height", "crouchHeight", "stepHeight", "gravity", "jumpSpeed", "speed")
        profile = {k: float(player[k]) for k in keys}
        if profile != self.navigation:
            self.navigation = profile
            self._nav = None

    @classmethod
    def load(cls, path: Path) -> "GameMap":
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f))

    # ---------- 空间网格 ----------
    # 把俯视图切成 4 米见方的格子，每个格子记下"哪些盒子压到了我"。
    # 之后不管是射线还是范围查询，都只需要看路过的那几个格子，不用把几百个盒子全试一遍。

    def _build_grid(self) -> None:
        cs = self.CELL
        self._gx0 = self.min[0]
        self._gz0 = self.min[2]
        self._nx = max(1, int(math.ceil((self.max[0] - self.min[0]) / cs)))
        self._nz = max(1, int(math.ceil((self.max[2] - self.min[2]) / cs)))
        self._grid: dict[tuple[int, int], list[int]] = {}
        for i, b in enumerate(self.boxes):
            ix0, iz0 = self._cell(b[0], b[2])
            ix1, iz1 = self._cell(b[3], b[5])
            for ix in range(ix0, ix1 + 1):
                for iz in range(iz0, iz1 + 1):
                    self._grid.setdefault((ix, iz), []).append(i)

    def _cell(self, x: float, z: float) -> tuple[int, int]:
        ix = int((x - self._gx0) // self.CELL)
        iz = int((z - self._gz0) // self.CELL)
        return (min(max(ix, 0), self._nx - 1), min(max(iz, 0), self._nz - 1))

    def query(self, x0: float, z0: float, x1: float, z1: float) -> list[int]:
        """返回俯视图上可能和矩形 [x0,x1]×[z0,z1] 相交的盒子下标（可能有多余的，调用方自己再精确判断）。"""
        ix0, iz0 = self._cell(x0, z0)
        ix1, iz1 = self._cell(x1, z1)
        if ix0 == ix1 and iz0 == iz1:
            return self._grid.get((ix0, iz0), [])
        seen: set[int] = set()
        for ix in range(ix0, ix1 + 1):
            for iz in range(iz0, iz1 + 1):
                seen.update(self._grid.get((ix, iz), ()))
        return list(seen)

    def box_free(self, x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> bool:
        """这块空间里是不是没有任何实体盒子。"""
        boxes = self.boxes
        for i in self.query(x0, z0, x1, z1):
            b = boxes[i]
            if b[0] < x1 and b[3] > x0 and b[1] < y1 and b[4] > y0 and b[2] < z1 and b[5] > z0:
                return False
        return True

    # ---------- 射线 ----------

    def raycast(self, o: tuple[float, float, float], d: tuple[float, float, float],
                max_dist: float, bullets: bool = True) -> float:
        """从 o 沿单位方向 d 射出去，返回撞到第一个盒子的距离；没撞到返回 max_dist。

        用的是 2D DDA：射线在俯视图上一格一格往前走，每进一格就测试这一格里的盒子。
        只要已经找到的最近交点比"当前格子的入口"还近，后面的格子就不用看了。
        """
        ox, oy, oz = o
        dx, dy, dz = d
        cs = self.CELL
        ix, iz = self._cell(ox, oz)
        step_x = 1 if dx > 0 else -1
        step_z = 1 if dz > 0 else -1
        if abs(dx) > 1e-9:
            next_x = self._gx0 + (ix + (1 if dx > 0 else 0)) * cs
            t_max_x = (next_x - ox) / dx
            t_delta_x = cs / abs(dx)
        else:
            t_max_x = t_delta_x = 1e30
        if abs(dz) > 1e-9:
            next_z = self._gz0 + (iz + (1 if dz > 0 else 0)) * cs
            t_max_z = (next_z - oz) / dz
            t_delta_z = cs / abs(dz)
        else:
            t_max_z = t_delta_z = 1e30

        best = max_dist
        boxes = self.boxes
        solid = self.bullet_boxes
        grid = self._grid
        seen: set[int] = set()
        t_enter = 0.0
        while t_enter <= best:
            for i in grid.get((ix, iz), ()):
                if i in seen:
                    continue
                seen.add(i)
                if bullets and not solid[i]:
                    continue
                b = boxes[i]
                t = ray_aabb(ox, oy, oz, dx, dy, dz, b[0], b[1], b[2], b[3], b[4], b[5])
                if t is not None and t < best:
                    best = t
            if t_max_x < t_max_z:
                t_enter = t_max_x
                t_max_x += t_delta_x
                ix += step_x
                if ix < 0 or ix >= self._nx:
                    break
            else:
                t_enter = t_max_z
                t_max_z += t_delta_z
                iz += step_z
                if iz < 0 or iz >= self._nz:
                    break
        return best

    def line_of_sight(self, a: tuple[float, float, float], b: tuple[float, float, float]) -> bool:
        dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        length = math.sqrt(dx * dx + dy * dy + dz * dz)
        if length < 1e-6:
            return True
        d = (dx / length, dy / length, dz / length)
        return self.raycast(a, d, length) >= length - 1e-4

    def ground_below(self, x: float, y: float, z: float, r: float = 0.0) -> float | None:
        """(x, z) 处、高度 y 以下最近的地面高度；脚下是空的返回 None。"""
        best = None
        boxes = self.boxes
        for i in self.query(x - r, z - r, x + r, z + r):
            b = boxes[i]
            over = (b[0] < x+r and b[3] > x-r and b[2] < z+r and b[5] > z-r) if r else (
                b[0] <= x <= b[3] and b[2] <= z <= b[5])
            if over and b[4] <= y + 0.001:
                if best is None or b[4] > best:
                    best = b[4]
        return best

    # ---------- 寻路网格（第一次用到时才生成，要花一两秒） ----------

    @property
    def nav(self):
        if self._nav is None:
            from .navgrid import NavGrid
            self._nav = NavGrid(self)
        return self._nav
