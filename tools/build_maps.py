"""生成地图：python tools/build_maps.py [--preview]

每张图是一个函数，用 mapkit 里的积木拼出来，导出到 shared/maps/<id>.json。
导出后会做一遍体检：出生点有没有卡在墙里、机器人能不能从出生点走到每个防守点。
加 --preview 会在 tools/preview/ 下画出俯视图（需要装 Pillow）。
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fantasy_maps import rebuild
from infection_maps import INFECTION_MAPS
from tideport import tideport
from bastion import bastion
from arenas import arena, bases, palettes
from mapkit import MapBuilder  # noqa: E402
from game.gamemap import GameMap  # noqa: E402

# 集装箱的几种颜色
RED, BLUE, YELLOW, GREEN, ORANGE, GREY, TEAL = (
    "#d34234", "#338bd1", "#ffbc34", "#3f997b", "#ee702d", "#b4c0ce", "#15a3a7")


def solstice() -> MapBuilder:
    """海上光能研究站。主桥横跨下沉广场，北廊和主桥之间有三条上行路线。"""
    m = MapBuilder(
        "solstice", "落日天穹",
        "海上研究站。冲上日轮空桥，或从桥下穿过，沿北侧栈道包抄停机坪。东翼有低矮的检修口。",
        (-28, -1, -22), (28, 16, 22),
        env={
            "indoor": False,
            "sky": ["#263f78", "#ffab74"],
            "fog": ["#fcd4bb", 21, 107],
            "hemi": ["#d9ecff", "#9285af", 1.5],
            "sun": {"dir": [0.52, 0.68, -1], "color": "#ffd09c", "intensity": 2.65},
            "exposure": 1.04, "envIntensity": 0.32, "shadows": True,
        },
    )
    dark, white, aqua = "#45617d", "#e4f3ff", "#35bfd2"
    m.floor(-28, -22, 28, 22, "floor", tint="#98b1cd")
    # 防浪护栏后面用空气墙封边，保留海面视野。
    for x0, z0, x1, z1 in ((-28, -22, 28, -21.5), (-28, 21.5, 28, 22),
                           (-28, -21.5, -27.5, 21.5), (27.5, -21.5, 28, 21.5)):
        m.box(x0, 0, z0, x1, 0.78, z1, "metal", dark)
        m.clip(x0, 0.78, z0, x1, 16, z1)

    # 中轴的日轮双塔和空桥，桥中段可直接跳下，塔底可穿行。
    m.box(-13, 3.05, -1.6, 13, 3.5, 1.6, "metal", white)
    for z in (-1.56, 1.56):
        m.parapet_z(z, -2.2, 2.2, 3.5, height=0.6, tint=dark)
    for s in (-1, 1):
        x = 4.2 * s
        m.box(x - 0.65, 0, -0.7, x + 0.65, 3.05, 0.7, "metal", dark)
        m.box(x - 0.65, 3.5, -0.7, x + 0.65, 9.6, 0.7, "metal", dark)
        for z in (-1.56, 1.56):
            m.parapet_z(z, 7*s, 11*s, 3.5, height=0.82, tint=aqua)
        # 两翼都可以沿前方的楼梯上顶层，或者绕向侧边的设备箱抄近路。
        m.box(13*s, 3.05, -6, 24*s, 3.5, 6, "metal", white)
        m.stairs(s*16 - 1.5, 13, "-z", 3, 0, 3.5, "metal", depth=0.5, tint=dark)
        for i in range(4):
            m.crate(s * 24.6 - 0.6, 2.4 - i * 1.2, 1.2, height=(i+1) * 0.875, mat="metal", tint=aqua)
        m.parapet_z(5.94, 19*s, 24*s, 3.5, height=0.84, tint=dark)
        m.parapet_x(13*s, 2.6, 5.94, 3.5, height=0.84, tint=dark)
        m.box(20*s, 3.5, -3.5, 23*s, 4.55, -2, "shutter", white)
        m.box(21*s, 3.5, -2, 23*s, 5.6, -0.5, "shutter", white)
        m.crate(s*14.25 - 0.75, -5, 1.5, y=3.5, height=1.15, mat="metal", tint=ORANGE)
        # 两条侧桥连通后场；内侧开口可以跳下，避免被堵在高处。
        m.box(16.45*s, 3.18, -12, 19.5*s, 3.5, -6, "grate")
        m.parapet_x(19.46*s, -12, -6, 3.5, tint=dark)
        # 侧桥中点的缓冲平台可落到检修台，改从双塔下层撤离。
        m.box(14*s, 3.18, -10.5, 16.45*s, 3.5, -7.5, "grate")
        m.box(12*s, 0, -10.4, 14*s, 1.75, -7.6, "metal", aqua)
        m.box(10.5*s, 0, -10.4, 12*s, 0.87, -8.6, "metal", white)
    # 西翼为敞开式装卸区，东翼实验仓有低矮的侧门。
    for x in (-23.5, -13.5):
        for z in (-5.5, 5.5):
            m.pillar(x, z, 0, 3.05, 0.9, "metal", dark)
    m.container(-22, -1.2, "x", tint=TEAL)
    m.crate(-15.5, 1.4, 1.4, mat="metal", tint=ORANGE)
    m.room_shell(13, -6, 24, 6, 0, 3.05, "panel", tint=white,
                 north=[(14, 16, 0, 2.5)], east=[(-4.9, -2.6, 0, 1.45)],
                 south=[(20, 22.6, 0, 2.5)], west=[(-1.8, 1.8, 0, 2.5)])
    m.box(17.5, 0, -2.8, 19.5, 1.15, 2.8, "metal", aqua)
    m.box(22, 0, 2.5, 23.6, 2.6, 4, "shutter", dark)
    m.light(19, 2.7, 0, "#79f8ff", 0.72, 10)
    m.light(-18.8, 2.65, 3.5, "#ff8844", 0.62, 9)

    # 北廊中部是停机坪，能从正面上楼，或沿廊桥从东西两端接近。
    m.box(-6, 3.08, -20, 6, 3.5, -10, "metal", dark)
    m.stairs(-1.6, -3, "-z", 3.2, 0, 3.5, "metal", depth=0.5, tint=dark)
    m.parapet_z(-19.92, -6, 6, 3.5, height=0.8, tint=white)
    for s in (-1, 1):
        m.box(s*6, 3.08, -14.5, s*21, 3.5, -12, "metal", white)
        m.box(s*5.35, 0, -18.5, s*4.55, 3.08, -11, "panel", white)
        m.parapet_z(-12.1, 9*s, 14*s, 3.5, height=0.85, tint=dark)
        m.pillar(s*18.2, -13.3, 0, 3.08, 1.2, "metal", dark)
        m.stairs(s*9 - 1.25, -21, "+z", 2.5, 0, 3.5, "metal", depth=0.46, tint=dark)
        m.box(20*s, 0, -18.5, 24*s, 2.8, -16, "shutter", dark)
        m.crate(s*19 - 0.8, -18.3, 1.6, height=1.5, mat="metal", tint=ORANGE)

    # 分割一层的视线。花池和设备柜故意错开，留出侧巷与中央通道。
    for x, z in ((-11, 6), (6, 8), (-24, 11), (19, 13), (7, -8.5), (-12, -10.5)):
        m.box(x, 0, z, x + 5, 0.82, z + 1.5, "metal", white)
    for x, z in ((-8.5, 10), (10.5, 4), (-11, -5.8), (7.2, -5.6), (-24, -10), (22, -11)):
        m.box(x, 0, z, x + 2.4, 2.25, z + 2.2, "shutter", dark)
        m.crate(x+0.15, z+2.2, 1.1, height=0.92, mat="metal", tint=ORANGE)
    for s in (-1, 1):
        m.box(18*s, 0, 17, 23*s, 1.35, 18.8, "metal", ORANGE)
        m.box(11*s, 0, 14, 13*s, 1.65, 15.6, "metal", dark)
    for x in range(-9, 10, 2):
        m.spawn_h(x, 16, yaw=round(x*0.037, 3))
        m.spawn_h(x, 19, yaw=round(x*0.037, 3))
    for x, z in ((-24, -20), (-16, -17), (15, -19.5), (24.5, -20),
                 (-2, -18), (2, -18), (-25.8, -5), (26.3, 4), (-16.5, -4), (20, -4)):
        m.spawn_z(x, z, yaw=3.14)
    for x, z in ((0, 0), (-17, 2.5), (19, 2), (-12, -13.2), (0, -15), (11, -13.2)):
        m.hold(x, 3.5, z)
    m.hold(21.5, 0, -3)
    return m


# =====================================================================
# 地图一：寂静仓库
# 一个大厂房。中央是叠起来的集装箱（制高点），北墙有一圈二层走廊，
# 东北角是架空的办公室（两个门 + 一扇朝大厅的窗，经典死守点）。
# =====================================================================
def warehouse() -> MapBuilder:
    m = MapBuilder(
        "warehouse", "寂静仓库",
        "废弃的物流仓库。沿货架天桥从集装箱顶转移到二层办公室，或借货车车顶守住南门。",
        (-25, -1, -19), (25, 10, 19),
        env={
            "indoor": True,
            "sky": ["#2a2f38", "#15171c"],
            "fog": ["#354356", 12, 70],
            "hemi": ["#abcafd", "#805e4d", 1.0],
            "sun": {"dir": [0.35, 1.0, 0.25], "color": "#ffe8c8", "intensity": 0.55},
            "exposure": 1.15,
        },
    )
    top = 9.0
    # 地板、四面外墙（下半砖墙、上半铁皮）、屋顶
    m.floor(-25, -19, 25, 19, "floor")
    for x0, z0, x1, z1 in ((-25, -19, 25, -18), (-25, 18, 25, 19), (-25, -18, -24, 18), (24, -18, 25, 18)):
        m.box(x0, 0, z0, x1, 4.5, z1, "brick")
        m.box(x0, 4.5, z0, x1, top, z1, "corrugated")
    m.decor(-25, top, -19, 25, top + 0.3, 19, "corrugated", "#8a8f96")
    # 屋架（纯装饰）
    for z in (-12, -6, 0, 6, 12):
        m.decor(-24, top - 0.9, z - 0.15, 24, top - 0.5, z + 0.15, "rust", "#6b5f55")
    for x in (-16, -8, 0, 8, 16):
        m.decor(x - 0.12, top - 0.5, -18, x + 0.12, top - 0.2, 18, "rust", "#6b5f55")

    # ---- 西北库房（屋顶是二层平台的一部分）----
    m.wall_x(-14.4, -14, -18, -9, 0, 3.5, "concrete", gaps=[(-13.6, -12.1, 0, 2.2)])
    m.wall_z(-9.4, -9, -24, -14, 0, 3.5, "concrete", gaps=[(-20, -18.5, 0, 2.2)])
    m.box(-24, 3.5, -18, -14, 3.8, -9, "concrete")
    m.crate(-23.6, -17.6, 1.2, tint="#9a8f7a")
    m.crate(-23.6, -16.3, 0.9)
    m.box(-17, 0, -17.6, -14.6, 1.6, -16.8, "metal")           # 货架
    m.parapet_z(-9, -24, -16, 3.8)
    m.parapet_x(-14, -15.5, -9, 3.8)

    # ---- 西楼梯：从大厅上到库房屋顶 ----
    m.stairs(-6.8, -9, "-x", 2.0, 0, 3.8, "concrete")
    m.box(-16, 3.5, -9, -14, 3.8, -7, "concrete")              # 楼梯顶的平台
    m.pillar(-15.6, -7.4, 0, 3.5, 0.4, "metal")
    m.parapet_x(-16, -9, -7, 3.8)
    m.parapet_z(-7, -16, -14, 3.8)

    # ---- 北侧二层走廊 ----
    m.box(-14, 3.5, -18, 14, 3.8, -15.5, "grate")
    m.parapet_z(-15.5, -14, 10, 3.8)
    m.parapet_z(-15.5, 12.2, 14, 3.8)
    for x in (-9, -3, 3, 9):
        m.pillar(x, -15.7, 0, 3.5, 0.3, "metal")

    # ---- 东北角架空办公室 ----
    m.box(14, 3.5, -18, 24, 3.8, -10, "concrete")
    m.pillar(14.4, -10.4, 0, 3.5, 0.6)
    m.pillar(19, -10.4, 0, 3.5, 0.6)
    m.pillar(14.4, -15.2, 0, 3.5, 0.6)
    m.wall_x(14, 14.3, -18, -10, 3.8, 6.6, "panel", gaps=[(-17.6, -16.2, 3.8, 6.0)])
    m.wall_z(-10.3, -10, 14, 24, 3.8, 6.6, "panel",
             gaps=[(15.5, 20.5, 4.8, 6.1), (22.1, 23.6, 3.8, 6.0)])
    m.box(14, 6.6, -18, 24, 6.9, -10, "concrete")
    m.box(17, 3.8, -17.6, 20.5, 4.6, -16.8, "wood")             # 办公桌
    m.crate(22.6, -17.6, 0.9, y=3.8, tint="#9a8f7a")

    # ---- 东楼梯：贴着东墙上到办公室南门 ----
    m.stairs(22, -2.8, "-z", 2.0, 0, 3.8, "concrete")

    # ---- 中央集装箱堆 ----
    m.container(-3, -1.2, "x", tint=RED)
    m.container(-3, 1.2, "x", tint=BLUE)
    m.container(-1.2, -1.2, "z", y=2.6, tint=YELLOW, length=4.8)
    # 西侧箱子台阶：0.9 → 1.8 → 集装箱顶 2.6
    m.crate(-4.9, 1.4, 0.9)
    m.crate(-3.95, 1.4, 0.95, height=1.8)
    # 集装箱顶上再垫两级，上到最顶层 5.2
    m.crate(-2.15, -1.0, 0.9, y=2.6)
    m.crate(-2.15, -0.05, 0.95, y=2.6, height=1.8)
    # 东侧第二条上去的路
    m.crate(3.95, -0.9, 0.9)
    m.crate(3.0, -0.9, 0.95, height=1.8)

    # 第二组跃升点和西区落台。原来中央最高点只有一条上行路。
    m.crate(1.45, 1.45, 1.2, y=2.6, height=0.9)
    m.box(1.3, 2.6, 0, 2.7, 4.4, 1.45, "wood")
    m.box(-6, 2.36, -1.2, -3, 2.6, 1.2, "grate")
    m.box(-8.25, 0, -1.2, -6, 1.75, 1.2, "metal", GREY)
    m.box(-10.3, 0, -1.2, -8.25, 0.87, 1.2, "wood")
    # ---- 货架和散落的箱子 ----
    m.box(3, 0, -12.5, 12, 2.8, -11.5, "metal", "#6f7780")
    m.box(3, 0, -8, 12, 2.8, -7, "metal", "#6f7780")
    # 货架顶的临时天桥，原本只能单向跳下的北廊多出一条通路。
    m.box(1.2, 2.4, -7, 3.45, 2.6, -1.2, "grate")
    m.box(1.3, 0, -8, 3, 2.8, -7, "metal", GREY)
    m.box(10.2, 2.6, -11.5, 12, 2.8, -8, "grate")
    m.box(10.2, 2.8, -12.5, 12, 3.3, -11.5, "wood")
    m.box(10.2, 3.6, -15.5, 12, 3.8, -12.5, "grate")
    m.box(-5.5, 0, -12.6, -1.5, 1.2, -11.2, "wood")             # 一排托盘货
    m.crate(-1.4, -12.4, 0.9)
    for x, z, s in ((-18, 5, 1.8), (-20.2, 8.2, 1.8), (-16.1, 5.0, 0.9), (-13.5, 9.5, 1.2),
                    (-9.5, 3.2, 0.9), (-10.5, 3.2, 0.9), (-10.0, 4.15, 0.9),
                    (7.5, 2.5, 1.2), (8.8, 2.5, 0.9), (9.0, -3.0, 1.8), (18.5, 0.5, 1.2),
                    (-6.5, 10.5, 0.9), (4.5, 10.8, 0.9), (-0.5, 8.6, 0.9), (0.45, 8.6, 0.9)):
        m.crate(x, z, s)
    m.box(-22.5, 0, -2, -21, 1.0, 2.5, "rust")                  # 废油桶堆
    m.box(-22.5, 0, 12, -19, 2.4, 13, "metal", "#6f7780")       # 靠南的矮货架

    # ---- 东南角的货车（车顶是防守点）----
    m.box(13.5, 0.9, 8, 16.1, 3.4, 15, "container", GREY)       # 货厢
    for z in (9, 13.2):
        for x in (13.6, 15.4):
            m.box(x, 0, z, x + 0.6, 0.9, z + 1.0, "rust", "#2a2a2a")   # 轮子
    m.box(13.7, 0.5, 5.6, 15.9, 2.6, 7.9, "metal", "#39506a")   # 车头
    m.box(13.9, 0, 6.0, 14.4, 0.5, 7.0, "rust", "#2a2a2a")
    m.box(15.2, 0, 6.0, 15.7, 0.5, 7.0, "rust", "#2a2a2a")
    m.box(12.15, 0, 5.3, 13.5, 0.88, 6.55, "wood")
    m.box(12.15, 0, 6.55, 13.5, 1.76, 7.9, "wood")
    m.box(13.7, 2.35, 7.9, 15.9, 2.6, 8, "metal", GREY)

    # ---- 承重柱 ----
    for x, z in ((-12, 12), (12, 12 + 4), (-18, -2), (10, 6)):
        m.pillar(x, z, 0, top, 0.7)

    # ---- 灯 ----
    for x, z in ((-13, 5), (0, 9), (13, 2), (-8, -5), (7, -4), (0, 1.2)):
        m.light(x, 7.6, z, "#ffc580" if z > 0 else "#92dcff", 1.0, 26)
    m.light(19, 6.2, -14, "#fff3d6", 0.8, 12)
    m.light(-19, 3.0, -13.5, "#ff5a48", 0.9, 12)
    m.light(19, 3.0, -14, "#7dff9a", 0.5, 11)
    m.light(0, 3.0, -16.8, "#ffd9a0", 0.5, 12, fixture=False)

    # ---- 出生点、防守点 ----
    for x in range(-9, 10, 2):
        m.spawn_h(x, 14.0)
        m.spawn_h(x + 1, 16.2)
    for x, z in ((-22, -15), (-20, -12), (-18, -15.5), (-16, -11.5), (-21.5, -10.8)):
        m.spawn_z(x, z, yaw=3.14)
    for x, z in ((16.5, -15.5), (18.5, -12.5), (21, -16), (20.5, -13.5)):
        m.spawn_z(x, z, yaw=3.14)
    m.hold(18.5, 3.8, -13.5)      # 办公室
    m.hold(0, 5.2, 1.2)           # 集装箱最顶层
    m.hold(-19, 3.8, -13)         # 库房屋顶
    m.hold(1, 3.8, -16.8)         # 走廊中段
    m.hold(14.8, 3.4, 12)         # 货车车顶
    m.hold(-2.2, 2.6, 2.2)         # 集装箱一层
    return m


# =====================================================================
# 地图二：深层实验室
# 室内图。中间是反应堆大厅，四周一圈房间：西边两间实验室（屋顶是二层平台）、
# 东边是带夹层的仓储间、北边是走廊和机房、南边是入口大堂（人类出生点）。
# 二层从西平台 → 大厅北侧的悬廊 → 仓储间的夹层连成一圈。
# 东北角的隔离室有一条只能蹲着过的通风管通进仓储间。
# =====================================================================
def lab() -> MapBuilder:
    m = MapBuilder(
        "lab", "深层实验室",
        "地下研究设施。反应堆平台、二层环廊、仓储夹层可以防守；小心东北隔离室通向仓储间的通风管。",
        (-29, -1, -23), (29, 9, 23),
        env={
            "indoor": True,
            "sky": ["#1b2a33", "#0c1216"],
            "fog": ["#224256", 10, 62],
            "hemi": ["#b9d6e6", "#455768", 0.88],
            "sun": {"dir": [0.2, 1.0, 0.3], "color": "#d8f0ff", "intensity": 0.45},
            "exposure": 1.1,
            "envIntensity": 0.14,
        },
    )
    top = 8.0
    door = 2.3
    steel, dark, hazard, cabinet = "#59636b", "#3d464d", "#8a6d2a", "#8e979e"
    m.floor(-29, -23, 29, 23, "tiles")
    for x0, z0, x1, z1 in ((-29, -23, 29, -22), (-29, 22, 29, 23), (-29, -22, -28, 22), (28, -22, 29, 22)):
        m.box(x0, 0, z0, x1, top, z1, "panel")
    m.decor(-29, top, -23, 29, top + 0.3, 23, "concrete", "#5f6a70")
    for z in (-16, -5, 5, 16):
        m.decor(-28, top - 0.5, z - 0.2, 28, top - 0.15, z + 0.2, "metal", "#4a5258")

    # ---- 反应堆大厅 x, z ∈ [-10, 10] ----
    m.wall_z(-10, -9.6, -10, 10, 0, top, "concrete", gaps=[(-1.2, 1.2, 0, 2.6)])             # 北墙 → 走廊
    m.wall_z(9.6, 10, -10, 10, 0, top, "concrete", gaps=[(-2.5, 2.5, 0, 3.2)])               # 南墙 → 大堂
    m.wall_x(-10, -9.6, -9.6, 9.6, 0, 3.6, "concrete",
             gaps=[(-6, -4.4, 0, door), (4.4, 6, 0, door)])                                   # 西墙 → 两间实验室
    m.wall_x(9.6, 10, -9.6, 9.6, 0, top, "concrete",
             gaps=[(-9.6, -7.6, 3.9, 6.45), (-2, 2, 0, 3.2), (7.6, 9.6, 3.9, 6.45)])
    # 反应堆：中间一根通顶的堆芯，外面一圈 1.2 米高的平台，南北各有台阶
    m.box(-1.4, 0, -1.4, 1.4, top, 1.4, "metal", "#2f8f8a")
    m.box(-4.5, 0, -4.5, 4.5, 1.2, 4.5, "metal", steel)
    m.stairs(-1.5, -6.75, "+z", 3.0, 0, 1.2, "metal", tint=steel)
    m.stairs(-1.5, 6.75, "-z", 3.0, 0, 1.2, "metal", tint=steel)
    m.crate(-5.8, -0.65, 1.3, height=0.6, mat="metal", tint=dark)           # 东西两侧垫一脚也能跳上去
    m.crate(4.5, -0.65, 1.3, height=0.6, mat="metal", tint=dark)
    for x, z in ((-3.9, -3.9), (3.0, -3.9), (-3.9, 3.0), (3.0, 3.0)):
        m.crate(x, z, 0.9, y=1.2, mat="metal", tint=hazard)                # 平台四角的设备箱，当掩体
    for x, z in ((-8.6, -8.6 + 2.6), (8.6, 6.5), (-8.6, 6.5)):
        m.pillar(x, z, 0, top, 0.7)
    # 大厅北侧的二层悬廊：连接西平台和仓储间
    m.box(-10, 3.6, -9.6, 10, 3.9, -7.6, "grate")
    m.parapet_z(-7.6, -9.6, 9.6, 3.9)
    # 南侧回廊复通，留出反应堆上方的视野，衔接东侧楼梯和西平台。
    m.box(-9.6, 3.6, 7.6, 9.6, 3.9, 9.6, "grate")
    m.parapet_z(7.6, -9.6, 9.6, 3.9)
    m.box(9.6, 3.6, 7.6, 15.8, 3.9, 9.6, "grate")
    m.parapet_z(7.6, 10.4, 13.8, 3.9)

    # ---- 西侧：两间实验室，屋顶是二层平台 ----
    m.wall_z(-10, -9.6, -28, -10, 0, 3.6, "panel", gaps=[(-16, -14.4, 0, door)])             # A 室北墙 → 走廊
    m.wall_z(9.6, 10, -28, -10, 0, 3.6, "panel", gaps=[(-22, -20.4, 0, door)])               # B 室南墙 → 大堂
    m.wall_z(-0.2, 0.2, -28, -10, 0, 3.6, "panel",
             gaps=[(-24, -22.4, 0, door), (-18, -14, 1.0, 2.4)])                              # 两室之间：一扇门 + 一个观察窗
    m.box(-28, 3.6, -10, -9.6, 3.9, 10, "concrete")                                           # 屋顶 = 西平台
    m.parapet_x(-9.65, -7.6, 7.6, 3.9)
    m.parapet_z(9.95, -28, -9.6, 3.9)
    m.parapet_z(-9.95, -26.8, -10, 3.9)
    for x, z in ((-26.5, -8.5), (-26.5, -5.5), (-26.5, 3.5), (-26.5, 6.5)):                   # 培养罐
        m.box(x, 0, z, x + 1.2, 2.4, z + 1.2, "metal", "#3fa56a")
    m.box(-21, 0, -6.5, -17, 0.9, -5.3, "metal", cabinet)                                     # 实验台
    m.box(-21, 0, 4.2, -17, 0.9, 5.4, "metal", cabinet)
    m.box(-13.5, 0, 7.6, -11, 1.8, 9.2, "metal", "#6f7780")                                   # 柜子
    m.crate(-13, -9.2, 0.9, mat="metal", tint=hazard)
    m.box(-28, 3.9, 6, -25, 4.8, 9.6, "metal", steel)                                         # 平台上的空调外机，当掩体
    m.crate(-14, -2, 0.9, y=3.9)
    m.crate(-14, -1.05, 0.9, y=3.9)

    # ---- 东侧：仓储间（通高），东墙有夹层 ----
    m.wall_z(-10, -9.6, 10, 28, 0, top, "concrete", gaps=[(21.7, 23.5, 0, 1.45)])                # 北墙，底下是通风管口
    m.wall_z(9.6, 10, 10, 28, 0, top, "concrete", gaps=[(12, 13.6, 0, door)])                 # 南墙 → 大堂
    m.box(23, 3.6, -9.6, 28, 3.9, 9.6, "concrete")                                            # 夹层
    m.box(10, 3.6, -9.6, 23, 3.9, -7.6, "grate")                                              # 夹层和悬廊之间的走道
    m.parapet_z(-7.6, 10.4, 23, 3.9)
    m.parapet_x(23, -7.6, 5.6, 3.9)
    m.stairs(15.8, 7.6, "+x", 2.0, 0, 3.9, "concrete")                                        # 贴南墙上夹层的楼梯
    # 另设一段与一层楼梯平行的二层连桥，避免占据楼梯净空。
    m.box(13.8, 3.6, 5.6, 23, 3.9, 7.6, "grate")
    for z in (-3, 3):
        m.pillar(23.3, z, 0, 3.6, 0.5, "metal", steel)
    # 通风管：只能蹲着过，从隔离室钻进来
    m.box(21.5, 0, -9.6, 21.7, 1.65, -5.5, "metal", steel)
    m.box(23.5, 0, -9.6, 23.7, 1.65, -5.5, "metal", steel)
    m.box(21.7, 1.45, -9.6, 23.5, 1.65, -5.5, "metal", steel)
    m.light(22.6, 1.28, -9.9, "#20f9d9", 0.55, 5, fixture=False)
    # 货架和箱子
    m.box(12.5, 0, -5.5, 13.5, 2.6, 3, "metal", "#6f7780")
    m.box(16.5, 0, -5.5, 17.5, 2.6, 3, "metal", "#6f7780")
    for x, z, s in ((19.5, 1.5, 1.8), (19.5, -0.5, 0.9), (20.45, -0.5, 0.9), (25, 5, 1.2), (11, 5, 0.9), (24.5, -3, 0.9)):
        m.crate(x, z, s)
    m.crate(24.2, -9.2, 0.9, y=3.9)
    m.crate(26.5, 4, 1.2, y=3.9)

    # ---- 北侧：走廊、机房、两个角落的房间 ----
    m.wall_z(-13.9, -13.5, -28, 12, 0, top, "panel",
             gaps=[(-17, -15.4, 0, door), (-9, -7.4, 0, door), (7.4, 9, 0, door)])
    m.wall_x(-12.2, -11.8, -22, -13.9, 0, top, "panel")
    m.wall_x(11.8, 12.2, -22, -10, 0, top, "panel", gaps=[(-12.6, -11, 0, door)])             # 隔离室的门
    m.stairs(-19.6, -13.5, "-x", 2.0, 0, 3.9, "concrete")                                     # 走廊西头上二层的楼梯
    m.box(-28, 3.6, -13.5, -26.8, 3.9, -10, "concrete")
    m.parapet_x(-26.8, -11.5, -10, 3.9)
    for x in (-8, -4, 0, 4, 8):                                                               # 机柜
        m.box(x - 0.45, 0, -20.5, x + 0.45, 2.3, -16, "metal", "#2b3238")
    for x, z in ((-25, -20), (-21, -17), (-16, -20.5)):
        m.crate(x, z, 1.2, mat="metal", tint=hazard)
    for x in (15, 19, 23):                                                                    # 隔离室的笼子
        m.box(x, 0, -21.5, x + 2, 2.2, -19.5, "grate", steel)

    # ---- 南侧：入口大堂（人类出生点）----
    m.box(-4, 0, 13, 4, 1.0, 14, "metal", cabinet)                                            # 安检台
    for x in (-18, -9, 9, 18):
        m.pillar(x, 16, 0, top, 0.8)
    for x, z, s in ((-25, 12, 1.2), (-23.7, 12, 0.9), (24, 19, 1.2), (15.5, 11, 0.9), (-6, 19.5, 0.9), (5.2, 21, 0.9)):
        m.crate(x, z, s)

    # ---- 灯 ----
    for x, z in ((-6, -6), (6, 6)):
        m.light(x, 6.5, z, "#8ff3ff", 1.1, 22)
    for x, z in ((6, -6), (-6, 6)):
        m.light(x, 6.5, z, "#f2fbff", 0.9, 22)
    m.light(-19, 3.1, -5, "#c8ffd8", 0.8, 14)
    m.light(-19, 3.1, 5, "#c8ffd8", 0.8, 14)
    m.light(18, 6.8, 0, "#ffe2b0", 1.0, 24)
    m.light(-10, 6.5, -11.8, "#f2fbff", 0.7, 20)
    m.light(0, 5, -18, "#6fa8ff", 0.9, 18)
    m.light(20, 4, -16, "#ff4a3a", 1.0, 18)
    m.light(-20, 4, -18, "#ff8a4a", 0.7, 16)
    m.light(-12, 6.8, 16, "#f2fbff", 0.9, 26)
    m.light(12, 6.8, 16, "#f2fbff", 0.9, 26)

    # ---- 出生点、防守点 ----
    for x in range(-13, 14, 2):
        m.spawn_h(x, 18.0)
        if abs(x) > 5:
            m.spawn_h(x, 20.2)
    for x, z in ((14.5, -17), (17.5, -14), (21, -17.5), (25, -14.5), (26, -17.5)):
        m.spawn_z(x, z, yaw=3.14)
    for x, z in ((-25, -16), (-22, -19.5), (-18.5, -15.5), (-14, -19)):
        m.spawn_z(x, z, yaw=3.14)
    # 西侧 A 实验室和东侧仓储间里也能重生（附近有人类时不会选这里），不然丧尸每次都要从最北边跑过来
    for x, z in ((-22.5, -3), (-15, -7.8), (-23.5, -8), (14.8, -7.5), (20.5, 5.5)):
        m.spawn_z(x, z, yaw=3.14)
    m.hold(0, 1.2, 3.2)           # 反应堆平台
    m.hold(0, 3.9, -8.6)          # 悬廊
    m.hold(-4.5, 3.9, 8.6)
    m.hold(-19, 3.9, -4)          # 西平台
    m.hold(25.5, 3.9, 0)          # 仓储夹层
    m.hold(0, 0, -21)             # 机房最里面
    m.hold(-23, 0, 7)             # B 实验室
    return m


# =====================================================================
# 地图三：午夜码头
# 室外夜景。四排集装箱隔出几条巷子，单层的箱顶（2.6 米）和双层的箱顶（5.2 米）
# 之间用箱子台阶连接，排与排之间搭着木板桥；B 排中间横着第三层，是全图最高点（7.8 米）。
# 西北角有瞭望塔，东南角是货棚，西南停着一辆货车。
# =====================================================================
def dock() -> MapBuilder:
    m = MapBuilder(
        "dock", "午夜码头",
        "夜里的集装箱码头。箱顶是天然的防线，木板桥是箱顶之间唯一的路——守住桥头，或者被包抄。",
        (-33, -1, -25), (33, 14, 25),
        env={
            "indoor": False,
            "sky": ["#081232", "#646498"],
            "fog": ["#293e6c", 18, 95],
            "hemi": ["#a4cbff", "#5a506c", 0.92],
            "sun": {"dir": [-0.45, 1.0, -0.65], "color": "#a4beff", "intensity": 1.25},
            "exposure": 1.25,
            "envIntensity": 0.08,
            "shadows": True,
            "stars": True,
        },
    )
    fence = "#7b838c"
    m.floor(-33, -25, 33, 25, "asphalt")
    # 围墙（北、东、西）；南边是岸线：一道矮护墩 + 看不见的空气墙
    for x0, z0, x1, z1 in ((-33, -25, 33, -24), (-33, -24, -32, 24), (32, -24, 33, 24)):
        m.box(x0, 0, z0, x1, 4.2, z1, "corrugated", fence)
        m.clip(x0, 4.2, z0, x1, 14, z1)       # 围墙顶上不让站：从瞭望塔能迈上去，一路走到地图外沿
    m.box(-33, 0, 24, 33, 0.5, 25, "concrete")
    m.clip(-33, 0.5, 24, 33, 14, 25)

    def stack(x: float, z: float, tints: list[str]) -> None:
        """从地面往上叠几层集装箱（长边沿 x）。"""
        for level, t in enumerate(tints):
            m.container(x, z, "x", y=level * 2.6, tint=t)

    def steps(x: float, z: float, direction: int, y: float = 0.0) -> None:
        """两级箱子台阶：先 0.9 米再 1.8 米，direction=+1 表示越往 +x 越高。上去之后再跳 0.8 米就是箱顶。"""
        low = x if direction > 0 else x + 0.95
        high = x + 0.95 if direction > 0 else x
        m.crate(low, z, 0.9, y=y)
        m.crate(high, z, 0.95, y=y, height=1.8)

    def plank(x: float, z0: float, z1: float, y: float) -> None:
        """排与排之间的木板桥，顶面和箱顶齐平，人可以从桥下走过。"""
        m.box(x - 0.28, y - 0.15, z0, x + 1.58, y, z1, "wood")

    # ---- A 排（最北）z ∈ [-13, -10.6] ----
    stack(-21, -13, [BLUE])
    stack(-15, -13, [RED, GREY])
    stack(1, -13, [GREEN])
    stack(7, -13, [ORANGE, TEAL])
    # ---- B 排 z ∈ [-5, -2.6]：中间两摞双层，上面再横一个，底下留出 2 米宽的门洞 ----
    stack(-17, -5, [GREY])
    stack(-11, -5, [YELLOW, BLUE])
    stack(-3, -5, [RED, GREEN])
    m.container(-7, -5, "x", y=5.2, tint=ORANGE)
    stack(3, -5, [TEAL])
    stack(17, -5, [GREY])
    # ---- C 排 z ∈ [3, 5.4] ----
    stack(-21, 3, [ORANGE])
    stack(-15, 3, [GREEN, RED])
    stack(5, 3, [BLUE])
    stack(11, 3, [GREY, YELLOW])
    # ---- D 排（最南）z ∈ [11, 13.4] ----
    stack(-9, 11, [TEAL])
    stack(3, 11, [RED])

    # ---- 地面 → 单层箱顶 ----
    steps(-22.9, -12.4, +1)          # A 排西头
    steps(-0.9, -12.4, +1)           # A 排绿箱西头
    steps(-18.9, -4.4, +1)           # B 排西头
    steps(9.0, -4.4, -1)             # B 排青箱东头
    steps(15.1, -4.4, +1)            # B 排最东边那个灰箱
    steps(-22.9, 3.6, +1)            # C 排西头
    steps(3.1, 3.6, +1)              # C 排蓝箱西头
    steps(-10.9, 11.6, +1)           # D 排西头
    steps(9.0, 11.6, -1)             # D 排东头
    # ---- 单层箱顶 → 旁边的双层箱顶 ----
    steps(-16.9, -12.4, +1, y=2.6)   # A 排
    steps(5.1, -12.4, +1, y=2.6)
    steps(-12.9, -4.4, +1, y=2.6)    # B 排
    steps(3.0, -4.4, -1, y=2.6)
    steps(-16.9, 3.6, +1, y=2.6)     # C 排
    steps(9.1, 3.6, +1, y=2.6)
    # ---- 双层箱顶 → 最高的第三层 ----
    steps(-8.9, -4.4, +1, y=5.2)
    steps(-1.0, -4.4, -1, y=5.2)

    # ---- 木板桥 ----
    plank(-10.5, -10.6, -5, 5.2)     # A 排双层 ↔ B 排双层
    plank(5.5, -10.6, -5, 2.6)       # A 排绿箱 ↔ B 排青箱
    plank(-10.5, -2.6, 3, 5.2)       # B 排双层 ↔ C 排双层
    plank(-16.7, -2.6, 3, 2.6)       # B 排灰箱 ↔ C 排橙箱
    plank(7.4, -2.6, 3, 2.6)         # B 排青箱 ↔ C 排蓝箱
    plank(6.5, 5.4, 11, 2.6)         # C 排蓝箱 ↔ D 排红箱

    # 中央空地补上两处掩体，B 排高箱新增向南侧的宽落脚板。
    m.box(-6.8, 4.96, -2.6, -3, 5.2, -0.5, "grate")
    m.box(-6.6, 0, 1.2, -3.8, 1.45, 2.8, "shutter", GREY)
    m.box(-20.4, 0, -9, -17.2, 1.45, -8, "metal", YELLOW)
    m.box(16.8, 0, 0.4, 20, 1.7, 1.8, "shutter", GREY)
    # ---- 西北角瞭望塔 ----
    m.box(-31.9, 3.6, -23.9, -27, 3.9, -19, "grate")
    for x, z in ((-31.6, -19.3), (-27.3, -19.3)):
        m.pillar(x, z, 0, 3.6, 0.3, "metal", fence)
    m.stairs(-19.8, -23.9, "-x", 2.0, 0, 3.9, "metal", tint=fence)
    m.parapet_z(-19, -31.9, -27, 3.9)
    m.parapet_x(-27, -21.9, -19, 3.9)
    m.decor(-32, 6.3, -24, -26.8, 6.5, -18.8, "corrugated", fence)                     # 塔顶棚
    for x, z in ((-31.8, -19.1), (-27.1, -19.1)):
        m.decor(x - 0.08, 3.9, z - 0.08, x + 0.08, 6.3, z + 0.08, "metal", fence)

    # ---- 东南角货棚 ----
    m.wall_z(12, 12.4, 17, 31, 0, 4.5, "corrugated", gaps=[(20, 21.6, 0, 2.3)])
    m.wall_x(17, 17.4, 12.4, 23, 0, 4.5, "corrugated", gaps=[(15, 20, 0, 3.2)])
    m.box(17, 0, 22.6, 31, 4.5, 23, "corrugated")
    m.box(30.6, 0, 12.4, 31, 4.5, 22.6, "corrugated")
    m.box(17, 4.5, 12, 31, 4.8, 23, "corrugated", fence)
    # 货棚顶从东边的检修梯或 C 排箱顶都能进入。
    m.stairs(28.5, 3, "+z", 2.2, 0, 4.8, "metal", tint=fence)
    m.box(14.6, 4.6, 5.4, 17, 4.8, 13.7, "grate")
    m.parapet_z(22.9, 17, 31, 4.8, height=0.8)
    m.box(24, 0, 13, 29.5, 2.4, 14, "metal", "#6f7780")                                # 货架
    for x, z, s in ((25.5, 18.2, 1.8), (27.4, 18.2, 0.9), (25.5, 20.1, 0.9), (19, 21.2, 1.2), (22, 16, 0.9)):
        m.crate(x, z, s)

    # ---- 西南的货车 ----
    m.box(-24, 0.9, 14.5, -21.4, 3.4, 21, "container", GREY)                           # 货厢
    for z in (15.3, 19.4):
        for x in (-23.9, -22.1):
            m.box(x, 0, z, x + 0.6, 0.9, z + 1.0, "rust", "#2a2a2a")
    m.box(-23.8, 0.5, 12, -21.6, 2.6, 14.3, "metal", "#7a3b2e")                        # 车头
    m.box(-23.6, 0, 12.4, -23.1, 0.5, 13.4, "rust", "#2a2a2a")
    m.box(-22.3, 0, 12.4, -21.8, 0.5, 13.4, "rust", "#2a2a2a")
    m.crate(-21.3, 12.1, 0.9)
    m.crate(-21.3, 13.05, 0.95, height=1.8)

    # ---- 东北角的门式起重机（爬不上去，纯当地标和掩体）----
    for x, z in ((23, -19), (29, -19), (23, -13), (29, -13)):
        m.pillar(x, z, 0, 11, 0.8, "rust", "#b58a1e")
    m.decor(22, 11, -20, 30, 11.8, -12, "rust", "#b58a1e")
    m.decor(-6, 11.8, -16.5, 30, 12.6, -15.5, "rust", "#b58a1e")                        # 吊臂
    m.box(4, 6.6, -17.2, 10, 9.2, -14.8, "container", RED)                              # 吊在半空的集装箱
    for x in (4.6, 9.4):
        m.decor(x - 0.04, 9.2, -16.04, x + 0.04, 11.8, -15.96, "metal", "#2a2a2a")

    # ---- 散落的掩体 ----
    for x, z, s in ((-27, -6, 1.2), (-25.7, -6, 0.9), (-3, -19.5, 1.2), (12, -19, 0.9), (13, -19, 0.9),
                    (26, 2, 1.8), (27.9, 2, 0.9), (-28, 6, 0.9), (0.2, 7.5, 0.9), (-4, 18, 0.9), (12.5, 17.5, 1.2),
                    (20.5, 6.5, 0.9), (-1, -9, 0.9)):
        m.crate(x, z, s)
    m.box(-30.5, 0, 0, -29.3, 1.1, 3.5, "concrete")                                     # 水泥护墩
    m.box(13, 0, -1.5, 16.5, 1.1, -0.9, "concrete")

    # ---- 路灯 ----
    for x, z in ((-26, -15.5), (0, -20), (22.5, -8), (-27, 8.5), (-1.5, 8.2), (22, 8.5), (-9, 19.5), (10, 20)):
        m.pillar(x, z, 0, 6.4, 0.18, "metal", "#2a2f36")
        m.light(x, 6.3, z, "#ffb46a", 1.1, 24)
    m.light(24, 3.9, 17.5, "#ffe2b0", 0.8, 14)
    m.light(-29.5, 5.6, -21.5, "#dfe9ff", 0.5, 12, fixture=False)

    # ---- 出生点、防守点 ----
    for x in range(-16, 15, 2):
        m.spawn_h(x, 21.8, yaw=0)
        if x not in (-10, -8, 10):
            m.spawn_h(x + 1, 16.2 if abs(x) > 6 else 15.6)
    for x, z in ((26, -22), (26, -16), (20.5, -21.5), (30.5, -16), (26, -10.5)):
        m.spawn_z(x, z, yaw=3.14)
    for x, z in ((-6, -21.5), (2, -22), (8, -20.5), (-11, -19)):
        m.spawn_z(x, z, yaw=3.14)
    m.hold(-4, 7.8, -3.8)         # 第三层：全图最高点
    m.hold(-12.5, 5.2, -11.8)     # A 排双层
    m.hold(14.5, 5.2, 4.2)        # C 排东侧双层
    m.hold(-29.5, 3.9, -21.5)     # 瞭望塔
    m.hold(-22.7, 3.4, 18)        # 货车车顶
    m.hold(28.5, 0, 20.8)         # 货棚最里面
    m.hold(23, 4.8, 15)
    m.hold(8, 2.6, 4.2)           # C 排蓝箱
    return m


def greenhouse() -> MapBuilder:
    """沿海的种质保存站。泵房、育苗架和中央连桥组成高低两层环线。"""
    m = MapBuilder(
        "greenhouse", "潮汐温室",
        "暴雨笼罩的海岸隔离站。泵房与育苗架由观景桥相连，穿过树岛绕行下层，或沿设备箱抄上高台。",
        (-22, -1, -18), (22, 16, 18), env={
            "indoor": False, "sky": ["#142940", "#a2d5da"], "fog": ["#a6c8cb", 16, 65],
            "hemi": ["#e2f9ff", "#729aaf", 1.75],
            "sun": {"dir": [-0.65, 1.1, -0.72], "color": "#e0faff", "intensity": 2.13},
            "exposure": 1.0, "envIntensity": 0.38, "shadows": True,
        })
    frame, rim, pump, warm = "#335465", "#b8d9d3", "#29bebc", "#e89236"
    m.floor(-22, -18, 22, 18, "floor", tint="#7d9da2")
    # 四面窗台，窗格与雨幕由客户端绘制。
    for x0, z0, x1, z1 in ((-22, -18, 22, -17.55), (-22, 17.55, 22, 18),
                            (-22, -17.55, -21.55, 17.55), (21.55, -17.55, 22, 17.55)):
        m.box(x0, 0, z0, x1, 0.85, z1, "metal", frame)
        m.clip(x0, 0.85, z0, x1, 16, z1)
    # 中层连桥两侧均有通往树岛的出口，桥下净空 2.46 米。
    m.box(-11, 2.46, -3.8, 11, 2.7, -0.6, "grate", rim)
    for s in (-1, 1):
        color = pump if s < 0 else warm
        m.box(s*11, 2.46, -7, s*19.5, 2.7, 4, "metal", rim)
        m.stairs(14*s - 1.5, 9.5, "-z", 3, 0, 2.7, "metal", depth=0.5, tint=color)
        # 后侧设备阶梯，连续三段高度都低于默认跳跃高度。
        for i in range(3):
            m.box(15.5*s, 0, -11.5 + i*1.5, 18*s, (i+1)*0.9, -10 + i*1.5, "metal", color)
        m.parapet_x(s*19.4, -7, 3.9, 2.7, tint=frame, height=0.84)
        m.parapet_z(3.94, 15.8*s, 19.4*s, 2.7, tint=color, height=0.8)
        m.parapet_z(-3.75, 3*s, 8*s, 2.7, tint=color, height=0.74)
        m.parapet_z(-0.65, 6*s, 10.5*s, 2.7, tint=frame, height=0.75)
        for x, z in ((6, -2.2), (12, -6), (18, -6), (18, 3), (12, 3)):
            m.pillar(s*x, z, 0, 2.46, 1.05, "metal", frame)
        # 两翼设备柜的实心遮挡。上层、下层行走面保持齐平。
        m.box(16.6*s, 2.7, -2.3, 18*s, 5.3, 1.65, "shutter", color)
        m.box(12.6*s, 2.7, -5.2, 14.6*s, 3.52, -4, "metal", color)
        m.box(13*s, 0, -4.7, 15.1*s, 2.46, -2.9, "shutter", color)
        m.box(14*s, 0, 0, 18.1*s, 0.88, 1.4, "metal", color)
        m.box(8*s, 0, -10.5, 11*s, 2.25, -9, "shutter", frame)
        m.box(5*s, 0, 7.6, 9*s, 1.12, 9, "metal", rim)
        m.box(16*s, 0, 11, 19.5*s, 2.15, 12.5, "shutter", color)
        m.box(3.6*s, 0, -13, 7.7*s, 1.16, -11.7, "metal", rim)
        m.light(15*s, 2.03, 2.7, "#75fbfb" if s < 0 else "#ffb658", 0.85, 10)
        m.light(14*s, 6.8, -2.5, "#75fbfb" if s < 0 else "#ffba68", 1.2, 13)
    # 树岛：树干与主要围挡为实体，细根在花池内部，不拦截人物。
    m.box(-3.3, 0, 0.6, 3.3, 0.74, 5.2, "metal", rim)
    m.box(-1.15, 0.74, 1.95, 1.15, 8.5, 4.25, "wood", "#534238")
    m.box(-2.6, 0, -9.5, 2.6, 1.8, -7.8, "shutter", pump)
    m.box(-1.95, 0, 10.85, 1.95, 1.85, 12.2, "shutter", frame)
    m.light(0, 2.06, -2.25, "#adffeb", 0.62, 8)
    m.light(0, 5.5, 7.5, "#ffe8bb", 0.68, 15, fixture=False)
    for x in range(-14, 15, 3):
        for z in (14.2, 16.4):
            m.spawn_h(x, z, yaw=x*0.042)
        m.spawn_z(x, -15.6, yaw=3.14-x*0.042)
    for x, z in ((-20.35, -5.5), (20.35, -5.5), (-19.8, 8.4), (19.8, 8.4)):
        m.spawn_z(x, z, yaw=3.14)
    for x, y, z in ((-14, 2.7, 0), (14, 2.7, -2.5), (0, 2.7, -2.2), (2.1, 0.74, 3.3),
                    (8.6, 0, 10.5), (-19.45, 0, -3.5), (5, 0, -10)):
        m.hold(x, y, z)
    return m


FANTASY_MAPS = [solstice, warehouse, lab, dock, greenhouse]
MAPS = FANTASY_MAPS + [lambda k=k:arena(k) for k in palettes] + INFECTION_MAPS + [tideport, bastion]


# =====================================================================
# 体检和预览
# =====================================================================
def validate(data: dict) -> list[str]:
    problems: list[str] = []
    gmap = GameMap(data)
    player = json.loads((ROOT / "shared/rules.json").read_text(encoding="utf-8"))["player"]
    gmap.configure_navigation(player)
    t0 = time.time()
    nav = gmap.nav
    nav_time = time.time() - t0
    if not all((gmap.spawns_human, gmap.spawns_zombie, gmap.holds)):
        return ["缺少人类出生点、丧尸出生点或防守点"]
    start = nav.nearest_node(*data["spawns"]["zombie"][0][:3])
    if start < 0:
        return ["第一个丧尸出生点没有对应的寻路节点"]
    reach = nav.reachable_from(start)
    # 跳下去的路未必能原路跳回来。反向走一遍图，确认每个点也能回到共同起点。
    incoming: list[list[int]] = [[] for _ in nav.adj]
    for a, edges in enumerate(nav.adj):
        for b, _, _ in edges:
            incoming[b].append(a)
    back, stack = {start}, [start]
    while stack:
        for prev in incoming[stack.pop()]:
            if prev not in back:
                back.add(prev)
                stack.append(prev)
    for label, pts in (("人类出生点", data["spawns"]["human"]), ("丧尸出生点", data["spawns"]["zombie"]),
                       ("红方基地",data.get("bases",{}).get("red",[])),("蓝方基地",data.get("bases",{}).get("blue",[])),("防守点", data["holds"])):
        for p in pts:
            x, y, z = p[:3]
            r = player["radius"]
            if not gmap.box_free(x - r, y + 0.002, z - r, x + r, y + player["height"], z + r):
                problems.append(f"{label} {p[:3]} 卡在盒子里")
            floor = gmap.ground_below(x, y + 0.2, z)
            if floor is None or abs(floor - y) > 0.05:
                problems.append(f"{label} {p[:3]} 没踩在地面上")
            n = nav.nearest_node(x, y, z)
            if n < 0 or n not in reach or abs(nav.ys[n] - p[1]) > 0.3:
                problems.append(f"{label} {p[:3]} 机器人走不到（最近节点 {nav.pos(n) if n >= 0 else None}）")
            elif n not in back:
                problems.append(f"{label} {p[:3]} 机器人无法离开所在区域")
    edges = sum(len(a) for a in nav.adj)
    print(f"  盒子 {len(data['boxes'])}，寻路节点 {len(nav.xs)}，边 {edges}，可达 {len(reach)}，生成用时 {nav_time:.2f}s")
    return problems


def preview(data: dict, out: Path) -> None:
    from PIL import Image, ImageDraw
    gmap = GameMap(data)
    nav = gmap.nav
    scale = 14
    x0, z0 = gmap.min[0], gmap.min[2]
    w = int((gmap.max[0] - x0) * scale)
    h = int((gmap.max[2] - z0) * scale)
    img = Image.new("RGB", (w, h), (12, 12, 14))
    d = ImageDraw.Draw(img)
    reach = nav.reachable_from(nav.nearest_node(*data["spawns"]["zombie"][0][:3]))
    order = sorted(range(len(nav.xs)), key=lambda n: nav.ys[n])
    for n in order:
        px, pz = (nav.xs[n] - x0) * scale, (nav.zs[n] - z0) * scale
        hgt = nav.ys[n]
        if n not in reach:
            col = (70, 20, 20)
        else:
            v = int(60 + min(hgt, 8) * 22)
            col = (v // 3, v, 255 - v // 2) if not nav.crouch[n] else (220, 120, 220)
        r = scale * 0.25 - 0.5
        d.rectangle([px - r, pz - r, px + r, pz + r], fill=col)
    for n in order:  # 跳跃/下落边
        for b, _c, kind in nav.adj[n]:
            if kind and n in reach:
                d.line([(nav.xs[n] - x0) * scale, (nav.zs[n] - z0) * scale,
                        (nav.xs[b] - x0) * scale, (nav.zs[b] - z0) * scale],
                       fill=(255, 220, 0) if kind == 1 else (255, 90, 60), width=1)
    for p in data["spawns"]["human"]:
        d.ellipse([(p[0] - x0) * scale - 4, (p[2] - z0) * scale - 4, (p[0] - x0) * scale + 4, (p[2] - z0) * scale + 4],
                  fill=(60, 160, 255))
    for p in data["spawns"]["zombie"]:
        d.ellipse([(p[0] - x0) * scale - 4, (p[2] - z0) * scale - 4, (p[0] - x0) * scale + 4, (p[2] - z0) * scale + 4],
                  fill=(60, 255, 90))
    for p in data["holds"]:
        d.rectangle([(p[0] - x0) * scale - 5, (p[2] - z0) * scale - 5, (p[0] - x0) * scale + 5, (p[2] - z0) * scale + 5],
                    outline=(255, 255, 255), width=2)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)


def main() -> None:
    out_dir = ROOT / "shared" / "maps"
    out_dir.mkdir(parents=True, exist_ok=True)
    only = [a for a in sys.argv[1:] if not a.startswith("--")]
    failed = False
    for fn in MAPS:
        m = fn()
        if only and m.id not in only:
            continue
        data = (rebuild(m) if fn in FANTASY_MAPS else m).export()
        bases(data)
        print(f"{m.id}（{m.name}）")
        problems = validate(data)
        for p in problems:
            print("  [问题]", p)
            failed = True
        if "--preview" in sys.argv:
            preview(data, ROOT / "tools" / "preview" / f"{m.id}.png")
        if not problems:
            with open(out_dir / f"{m.id}.json", "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    if failed:
        sys.exit(1)
    with open(out_dir / "index.json", "w", encoding="utf-8") as f:
        json.dump([fn().id for fn in MAPS], f)


if __name__ == "__main__":
    main()
