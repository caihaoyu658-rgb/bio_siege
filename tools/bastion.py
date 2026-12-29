"""赤霞要塞。红方从北港进攻，蓝方从南门防守；A 炮台、B 船坞可经中庭转点。"""
from math import pi

from mapkit import MapBuilder


class Bastion(MapBuilder):
    def export(self):
        data = super().export()
        data["sites"] = {"A": [-16, 0, 8], "B": [16, 0, 8]}
        data["siteRadius"] = 3
        return data


def bastion():
    m = Bastion(
        "bastion", "赤霞要塞",
        "爆破专用。沿海堤攻占 A 炮台，穿过帆棚进入 B 船坞，或借钟楼中庭转点。",
        (-25, -2, -25), (25, 20, 25),
        env={
            "indoor": False,
            "sky": ["#305c99", "#ffe7cc"],
            "fog": ["#ffdebd", 30, 106],
            "hemi": ["#e4eeff", "#c9a9af", 1.48],
            "sun": {"dir": [-.88, 1, -.45], "color": "#ffd39a", "intensity": 2.55},
            "exposure": .96, "envIntensity": .23, "shadows": True,
        },
    )
    stone, coral, sand, green = "#fff1d7", "#dd7052", "#ffcf93", "#36999b"
    m.floor(-25, -25, 25, 25, "tiles", tint="#eddbca")

    # 下沿矮墙能越过瞄准；空气墙只负责封住海岸。
    for d in (-1, 1):
        m.box(-25, 0, 25*d, 25, 3.1, 24.5*d, "tiles", stone)
        m.clip(-25, 3.1, 25*d, 25, 20, 24.5*d)
        m.box(24.5*d, 0, -24.5, 25*d, 1.08, 24.5, "tiles", sand)
        m.clip(24.5*d, 1.08, -24.5, 25*d, 20, 24.5)
        # 双方出生广场的门楼和两对出口。门洞错开，不能从出生点直瞄对手或包点中心。
        m.box(-3.15, 0, 16*d, 3.15, 5.4, 18.25*d, "tiles", coral if d < 0 else stone)
        for s in (-1, 1):
            m.box(8.25*s, 0, 16*d, 20*s, 5, 19*d, "tiles", sand if s < 0 else green)
            m.box(3.15*s, 3.55, 16*d, 8.25*s, 4.4, 18.25*d, "tiles", stone)
            m.box(5*s, 0, 3*d, 11.5*s, 6.5 if s == d else 5.5, 12.5*d,
                  "tiles", coral if s == d else stone)
            m.box(2.6*s, 0, 8*d-.9, 5*s, 2.25, 8*d+.9, "wood", "#deba86")
            m.crate(21.9*s-1, 20*d-1, 2, height=2.15, tint="#f9ce9c")
            for x in (2.3, 4.4):
                for z in (21.4, 22.75):
                    (m.spawn_h if d > 0 else m.spawn_z)(s*x, d*z, yaw=0 if d > 0 else pi)

    # 中央钟楼挡住长直线，周围可双向绕行。
    m.box(-1.45, 0, -1.45, 1.45, 2.6, 1.45, "tiles", green)
    m.box(-1.2, 2.6, -1.2, 1.2, 8.5, 1.2, "tiles", stone)
    for s in (-1, 1):
        # 正中可穿行的连廊。两处门洞连到两侧外场，不用经过出生区。
        m.box(5*s, 4.1, -3, 11.5*s, 4.6, 3, "tiles", sand)
        # 前场的错位掩体，靠海一侧留出绕行空间。
        m.box(14*s, 0, -9.5, 17.3*s, 2.45, -7.35, "wood", "#fdcc91")
        m.box(19.3*s, 0, -4.75, 22.15*s, 1.42, -2.7, "wood", "#eec995")
        m.box(11.5*s, 0, 2.9, 14.85*s, 2.3, 4.4, "wood", "#ffd895")
        m.box(17.8*s, 0, 11.8, 20*s, 1.38, 13.5, "wood", "#ffdeae")
        m.hold(16*s, 0, 8)
        m.hold(12.8*s, 0, 6.4)
        m.hold(2.8*s, 0, 1.8)

    # A 炮台可从南北两端上堤，或从缺口跳入安放区。
    m.box(-24.5, 0, 2, -20.75, 2, 12, "tiles", coral)
    m.stairs(-24.5, -2, "+z", 3.75, 0, 2, "tiles", .5, stone)
    m.stairs(-24.5, 16, "-z", 3.75, 0, 2, "tiles", .5, stone)
    m.box(-24.5, 2, 2, -24.05, 2.93, 12, "tiles", sand)
    for z in (2, 9):
        m.box(-21.25, 2, z, -20.75, 2.91, z+3, "tiles", stone)
    m.hold(-22, 2, 4)
    # B 船坞的帆棚下是低矮箱列，边线和场内两条进路。
    for x in (18.9, 23.4):
        for z in (1.4, 14.5):
            m.pillar(x, z, 0, 4.65, .45, "wood", "#edbb81")
    m.box(20, 0, 4, 22, 2.55, 6.3, "wood", "#fdce90")
    m.box(22, 0, 9, 24.5, 1.17, 10.6, "wood", "#fdce90")
    return m
