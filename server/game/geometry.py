"""射线和几何体求交。

服务端判定"子弹打没打中"全靠这几个函数：地图是一堆轴对齐的盒子（AABB），
人物的受击范围是"身体圆柱 + 头部球"。坐标系：x 向东，y 向上，z 向南，单位是米。

向量直接用 (x, y, z) 元组，不引入向量类——这些函数每秒要调用几千次，
元组解包比方法调用快得多。
"""
from __future__ import annotations

import math

Vec3 = tuple[float, float, float]

_BIG = 1e30


def normalize(v: Vec3) -> Vec3:
    x, y, z = v
    length = math.sqrt(x * x + y * y + z * z)
    if length < 1e-9:
        return (0.0, 0.0, -1.0)
    return (x / length, y / length, z / length)


def dist(a: Vec3, b: Vec3) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def dist_xz(a: Vec3, b: Vec3) -> float:
    return math.hypot(a[0] - b[0], a[2] - b[2])


def yaw_to_dir(yaw: float) -> tuple[float, float]:
    """朝向角 → 水平方向 (dx, dz)。yaw=0 面向 -z，和客户端相机的约定一致。"""
    return (-math.sin(yaw), -math.cos(yaw))


def ray_aabb(ox: float, oy: float, oz: float,
             dx: float, dy: float, dz: float,
             x0: float, y0: float, z0: float,
             x1: float, y1: float, z1: float) -> float | None:
    """射线和盒子求交（slab 法），返回进入点的距离；起点在盒子里返回 0；没打中返回 None。

    思路：盒子是三对平行平面的交集。分别算出射线穿过每一对平面的 [进入, 离开] 区间，
    三个区间有公共部分才算打中。
    """
    tmin = 0.0
    tmax = _BIG
    if abs(dx) < 1e-12:
        if ox < x0 or ox > x1:
            return None
    else:
        inv = 1.0 / dx
        ta = (x0 - ox) * inv
        tb = (x1 - ox) * inv
        if ta > tb:
            ta, tb = tb, ta
        if ta > tmin:
            tmin = ta
        if tb < tmax:
            tmax = tb
        if tmin > tmax:
            return None
    if abs(dy) < 1e-12:
        if oy < y0 or oy > y1:
            return None
    else:
        inv = 1.0 / dy
        ta = (y0 - oy) * inv
        tb = (y1 - oy) * inv
        if ta > tb:
            ta, tb = tb, ta
        if ta > tmin:
            tmin = ta
        if tb < tmax:
            tmax = tb
        if tmin > tmax:
            return None
    if abs(dz) < 1e-12:
        if oz < z0 or oz > z1:
            return None
    else:
        inv = 1.0 / dz
        ta = (z0 - oz) * inv
        tb = (z1 - oz) * inv
        if ta > tb:
            ta, tb = tb, ta
        if ta > tmin:
            tmin = ta
        if tb < tmax:
            tmax = tb
        if tmin > tmax:
            return None
    return tmin


def ray_sphere(o: Vec3, d: Vec3, c: Vec3, r: float) -> float | None:
    """射线和球求交，d 必须是单位向量。返回最近交点的距离。"""
    mx, my, mz = o[0] - c[0], o[1] - c[1], o[2] - c[2]
    b = mx * d[0] + my * d[1] + mz * d[2]
    c2 = mx * mx + my * my + mz * mz - r * r
    if c2 > 0.0 and b > 0.0:
        return None  # 起点在球外，而且背对着球
    disc = b * b - c2
    if disc < 0.0:
        return None
    t = -b - math.sqrt(disc)
    return t if t > 0.0 else 0.0


def ray_cylinder_y(o: Vec3, d: Vec3, cx: float, cz: float, r: float,
                   y0: float, y1: float) -> float | None:
    """射线和竖直圆柱（轴平行于 y）求交，d 是单位向量。

    先在俯视图里当成"射线和圆"求交，再检查交点的高度在不在 [y0, y1] 之间。
    从正上方或正下方打进圆柱端面的情况也处理了（人站在高处往下打很常见）。
    """
    ox, oy, oz = o
    dx, dy, dz = d
    mx, mz = ox - cx, oz - cz
    a = dx * dx + dz * dz
    best: float | None = None
    if a > 1e-12:
        b = mx * dx + mz * dz
        c = mx * mx + mz * mz - r * r
        disc = b * b - a * c
        if disc >= 0.0:
            t = (-b - math.sqrt(disc)) / a
            if t < 0.0 and c <= 0.0:
                t = 0.0  # 起点已经在圆的范围内
            if t >= 0.0:
                y = oy + dy * t
                if y0 <= y <= y1:
                    best = t
    # 上下端面
    if abs(dy) > 1e-12:
        for cap in (y1, y0):
            t = (cap - oy) / dy
            if t >= 0.0 and (best is None or t < best):
                px, pz = ox + dx * t - cx, oz + dz * t - cz
                if px * px + pz * pz <= r * r:
                    best = t
    return best
