"""搭地图用的小工具：用"墙、楼梯、集装箱"这样的积木拼出盒子列表，最后导出成 JSON。

地图为什么用代码生成而不是手写 JSON：一张图有几百个盒子，手写坐标很容易对不齐；
用函数拼的话，"带门洞的墙""十六级台阶"都是一行。

坐标：x 向东，y 向上，z 向南（北边是 -z），单位米。
"""
from __future__ import annotations

import math

SOLID, DECOR, CLIP = 0, 1, 2

# 朝向 → (dx, dz)
DIRS = {"+x": (1, 0), "-x": (-1, 0), "+z": (0, 1), "-z": (0, -1)}


class MapBuilder:
    def __init__(self, map_id: str, name: str, desc: str,
                 bounds_min: tuple[float, float, float], bounds_max: tuple[float, float, float], env: dict):
        self.id = map_id
        self.name = name
        self.desc = desc
        self.bounds = {"min": list(bounds_min), "max": list(bounds_max)}
        self.env = env
        self.mats: list[str] = []
        self.tints: list[str] = [""]  # 0 号表示不染色
        self.boxes: list[list] = []
        self.lights: list[dict] = []
        self.human_spawns: list[list[float]] = []
        self.zombie_spawns: list[list[float]] = []
        self.holds: list[list[float]] = []

    # ---------- 基础 ----------

    def box(self, x0, y0, z0, x1, y1, z1, mat: str, tint: str | None = None, flag: int = SOLID) -> None:
        x0, x1 = min(x0, x1), max(x0, x1)
        y0, y1 = min(y0, y1), max(y0, y1)
        z0, z1 = min(z0, z1), max(z0, z1)
        if x1 - x0 < 1e-6 or y1 - y0 < 1e-6 or z1 - z0 < 1e-6:
            return
        if mat not in self.mats:
            self.mats.append(mat)
        tint_i = 0
        if tint:
            if tint not in self.tints:
                self.tints.append(tint)
            tint_i = self.tints.index(tint)
        self.boxes.append([round(v, 3) for v in (x0, y0, z0, x1, y1, z1)] + [self.mats.index(mat), flag, tint_i])

    def decor(self, x0, y0, z0, x1, y1, z1, mat: str, tint: str | None = None) -> None:
        self.box(x0, y0, z0, x1, y1, z1, mat, tint, DECOR)

    def clip(self, x0, y0, z0, x1, y1, z1) -> None:
        self.box(x0, y0, z0, x1, y1, z1, "concrete", None, CLIP)

    def floor(self, x0, z0, x1, z1, mat: str, y: float = 0.0, thick: float = 1.0, tint: str | None = None) -> None:
        self.box(x0, y - thick, z0, x1, y, z1, mat, tint)

    # ---------- 墙（可以开门洞、窗洞） ----------

    def wall_x(self, x0, x1, z0, z1, y0, y1, mat: str, gaps=(), tint: str | None = None) -> None:
        """沿 z 方向延伸的墙，x0..x1 是厚度。gaps: [(za, zb, 洞底, 洞顶), ...]"""
        cur = z0
        for za, zb, gy0, gy1 in sorted(gaps):
            self.box(x0, y0, cur, x1, y1, za, mat, tint)
            self.box(x0, y0, za, x1, gy0, zb, mat, tint)   # 窗台
            self.box(x0, gy1, za, x1, y1, zb, mat, tint)   # 门楣
            cur = zb
        self.box(x0, y0, cur, x1, y1, z1, mat, tint)

    def wall_z(self, z0, z1, x0, x1, y0, y1, mat: str, gaps=(), tint: str | None = None) -> None:
        """沿 x 方向延伸的墙，z0..z1 是厚度。gaps: [(xa, xb, 洞底, 洞顶), ...]"""
        cur = x0
        for xa, xb, gy0, gy1 in sorted(gaps):
            self.box(cur, y0, z0, xa, y1, z1, mat, tint)
            self.box(xa, y0, z0, xb, gy0, z1, mat, tint)
            self.box(xa, gy1, z0, xb, y1, z1, mat, tint)
            cur = xb
        self.box(cur, y0, z0, x1, y1, z1, mat, tint)

    def room_shell(self, x0, z0, x1, z1, y0, y1, mat: str, thick: float = 0.4, tint: str | None = None,
                   north=(), south=(), west=(), east=(), skip: str = "") -> None:
        """四面墙围成的房间（墙在范围以内）。north/south/west/east 是各面墙上的洞，skip 里写不要的那几面（"ns" 等）。"""
        if "n" not in skip:
            self.wall_z(z0, z0 + thick, x0, x1, y0, y1, mat, north, tint)
        if "s" not in skip:
            self.wall_z(z1 - thick, z1, x0, x1, y0, y1, mat, south, tint)
        if "w" not in skip:
            self.wall_x(x0, x0 + thick, z0 + thick, z1 - thick, y0, y1, mat, west, tint)
        if "e" not in skip:
            self.wall_x(x1 - thick, x1, z0 + thick, z1 - thick, y0, y1, mat, east, tint)

    # ---------- 楼梯 ----------

    def stairs(self, x: float, z: float, direction: str, width: float, y0: float, y1: float, mat: str,
               depth: float = 0.45, tint: str | None = None, solid_base: float | None = None) -> tuple[float, float]:
        """从 (x, z) 开始、朝 direction 往上走的楼梯。

        (x, z) 是第一级台阶起点那条边的"左下角"：沿前进方向看，楼梯占据前方 length 米、
        垂直于前进方向的 width 米（往 +x 或 +z 那一侧展开）。
        每级台阶都从 solid_base（默认 y0）实心垫到台阶面，这样楼梯底下不会有奇怪的空隙。
        返回楼梯顶端那条边的坐标 (x, z)。
        """
        rise = y1 - y0
        n = max(1, int(math.ceil(rise / 0.25)))
        step_h = rise / n
        dx, dz = DIRS[direction]
        base = y0 if solid_base is None else solid_base
        for i in range(n):
            top = y0 + (i + 1) * step_h
            a, b = i * depth, (i + 1) * depth
            if dx:
                self.box(x + dx * a, base, z, x + dx * b, top, z + width, mat, tint)
            else:
                self.box(x, base, z + dz * a, x + width, top, z + dz * b, mat, tint)
        return (x + dx * n * depth, z + dz * n * depth)

    # ---------- 常用物件 ----------

    def crate(self, x: float, z: float, size: float = 0.9, y: float = 0.0, height: float | None = None,
              mat: str = "wood", tint: str | None = None) -> None:
        """以 (x, z) 为西北角的箱子。"""
        self.box(x, y, z, x + size, y + (height if height is not None else size), z + size, mat, tint)

    def container(self, x: float, z: float, axis: str, y: float = 0.0, tint: str = "#a8432f",
                  length: float = 6.0) -> tuple[float, float, float, float, float]:
        """集装箱：长 6、宽 2.4、高 2.6。(x, z) 是西北角，axis 是长边方向（"x" 或 "z"）。返回 (x0, z0, x1, z1, 顶面高度)。"""
        w, h = 2.4, 2.6
        x1 = x + (length if axis == "x" else w)
        z1 = z + (w if axis == "x" else length)
        self.box(x, y, z, x1, y + h, z1, "container", tint)
        return (x, z, x1, z1, y + h)

    def parapet_x(self, x: float, z0: float, z1: float, y: float, mat: str = "metal", height: float = 1.1,
                  tint: str | None = "#7b838c") -> None:
        """沿 z 方向的护栏（一块 1.1 米高的薄板，人跳不过去，但站着能越过它开枪）。"""
        self.box(x - 0.05, y, z0, x + 0.05, y + height, z1, mat, tint)

    def parapet_z(self, z: float, x0: float, x1: float, y: float, mat: str = "metal", height: float = 1.1,
                  tint: str | None = "#7b838c") -> None:
        self.box(x0, y, z - 0.05, x1, y + height, z + 0.05, mat, tint)

    def pillar(self, x: float, z: float, y0: float, y1: float, size: float = 0.6, mat: str = "concrete",
               tint: str | None = None) -> None:
        self.box(x - size / 2, y0, z - size / 2, x + size / 2, y1, z + size / 2, mat, tint)

    def light(self, x: float, y: float, z: float, color: str = "#ffe9c4", intensity: float = 1.0,
              dist: float = 22.0, fixture: bool = True) -> None:
        self.lights.append({"pos": [x, y, z], "color": color, "intensity": intensity, "dist": dist,
                            "fixture": fixture})

    def spawn_h(self, x: float, z: float, y: float = 0.0, yaw: float = 0.0) -> None:
        self.human_spawns.append([x, y, z, yaw])

    def spawn_z(self, x: float, z: float, y: float = 0.0, yaw: float = 0.0) -> None:
        self.zombie_spawns.append([x, y, z, yaw])

    def hold(self, x: float, y: float, z: float) -> None:
        """机器人人类会去蹲守的点位。"""
        self.holds.append([x, y, z])

    # ---------- 导出 ----------

    def export(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "desc": self.desc,
            "bounds": self.bounds,
            "env": self.env,
            "mats": self.mats,
            "tints": self.tints,
            "boxes": self.boxes,
            "lights": self.lights,
            "spawns": {"human": self.human_spawns, "zombie": self.zombie_spawns},
            "holds": self.holds,
        }
