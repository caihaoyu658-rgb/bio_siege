"""五张地图的碰撞、高差、出生点和防守点。装饰地标由客户端按同一坐标绘制。"""
from mapkit import MapBuilder


def rebuild(old: MapBuilder) -> MapBuilder:
    key = old.id
    x, z, height, tile, tint, accent, desc = {
        "solstice": (27, 21, 4, "tiles", "#ffe3bd", "#cc4631", "日轮天宫 · 四翼云台经十字飞桥相连，可从桥下绕行。"),
        "warehouse": (24, 18, 3, "brick", "#aca7bc", "#924433", "狮心军械厅 · 双层回廊俯瞰货堆，沿外侧楼梯反包。"),
        "lab": (26, 21, 3.5, "panel", "#b1d6dc", "#318278", "深井培养区 · 四座培养舱包围双层环廊，内外两线互通。"),
        "dock": (30, 22, 3, "wood", "#ecbe94", "#9d5842", "望月帆港 · 穿行船腹与码头，争夺横跨潮沟的船桥。"),
        "greenhouse": (23, 19, 3, "tiles", "#caf6e0", "#298174", "浮莲花园 · 双层折形花廊贯穿水庭，绕过花岛登上观景台。"),
    }[key]
    env = dict(old.env)
    indoor = env["indoor"]
    env["hemi"] = [env["hemi"][0], env["hemi"][1], 1.55 if indoor else 1.8]
    if key == "solstice":
        env["sky"] = ["#84569f", "#ffbb78"]
    m = MapBuilder(key, old.name, desc, (-x-1, -1, -z-1), (x+1, 17, z+1), env)
    m.floor(-x-1, -z-1, x+1, z+1, tile, tint=tint)
    m.room_shell(-x-1, -z-1, x+1, z+1, 0, 13 if indoor else 1.15, tile, 1, tint=accent if not indoor else tint)
    if indoor:
        m.floor(-x, -z, x, z, tile, 13.5, .5, tint)
    else:
        for d in [-1, 1]:
            m.clip(d*x, 1, -z, d*(x+1), 17, z)
            m.clip(-x, 1, d*z, x, 17, d*(z+1))

    def deck(l, t, r, b, y=height):
        m.floor(l, t, r, b, "wood" if key in ("dock", "warehouse") else tile, y, .38, tint)
        for a in (t, b):
            m.decor(l, y-.32, a-.04, r, y-.14, a+.04, "metal", accent)

    def climb(a, b, direction, width=3, y=height):
        dx, dz = {"+x": (1, 0), "-x": (-1, 0), "+z": (0, 1), "-z": (0, -1)}[direction]
        m.stairs(a-dx*y*1.6, b-dz*y*1.6, direction, width, 0, y, tile, .4, tint)

    if key == "solstice":
        deck(-21, -2, 21, 2)
        for d in (-1, 1):
            deck(15*d, -7, 23*d, -2)
            deck(15*d, 2, 23*d, 7)
            deck(-3, 2*d, 3, 15*d)
            climb(-1.5, 15*d, "-z" if d>0 else "+z")
            for e in (-1, 1):
                climb(15*d, 4*e-1.5, "+x" if d>0 else "-x")
                m.pillar(20*d, 5*e, 0, 10, .7, "wood", accent)
                m.hold(18*d, height, 3*e)
            m.hold(0, height, d*12)
        m.pillar(0, 0, 0, 4, 2.5, tile, accent)
    elif key == "warehouse":
        for d in (-1, 1):
            deck(-21, 13*d, 21, 16*d)
            for end in (-1,1): deck(4*end,11*d,21*end,13*d)
            deck(16*d, -11, 21*d, 11)
            climb(-10*d-1.5, 11*d, "+z" if d>0 else "-z")
            for e in (-1, 1):
                climb(16*d, 7*e-1.5, "+x" if d>0 else "-x")
                m.pillar(14*d, 11*e, 0, 13, 1, "brick", "#747489")
                m.hold(18*d, height, 8*e)
                m.hold(9*d, height, 13*e)
                m.crate(7.5*d-1.5, 4*e-1.5, 3, height=2.4)
    elif key == "lab":
        for d in (-1, 1):
            deck(-13, 8*d, 13, 12*d)
            deck(9*d, -8, 13*d, 8)
            climb(13*d, -1.5, "-x" if d>0 else "+x")
            climb(-1.5, 12*d, "-z" if d>0 else "+z")
            for e in (-1, 1):
                m.pillar(6*d, 5*e, 0, 8, 3, "metal", "#48ce88")
                m.hold(11*d, height, 6*e)
                m.hold(7*d, height, 10*e)
                m.wall_x(17*d, 17*d+.55, 6*e, 12*e, 0, 4, tile, tint=tint)
    elif key == "dock":
        deck(-5, -15, 5, 15)
        for d in (-1, 1):
            deck(5*d, 5*d, 21*d, 9*d)
            deck(17*d, -11*d, 22*d, 5*d)
            climb(5*d, -7*d-1.5, "-x" if d>0 else "+x")
            climb(17*d, -1.5, "+x" if d>0 else "-x")
            climb(-1.5, 15*d, "-z" if d>0 else "+z")
            m.pillar(0, 7*d, 0, 15, .8, tile, accent)
            m.hold(19*d, height, 0)
            for e in (-1, 1):
                m.hold(d*3, height, e*11)
                m.crate(12*d-1, 12*e-1, 2, height=2.5)
                m.pillar(4*d, 12*e, 0, height, .55, tile)
    else:
        deck(-11, -2, 11, 2)
        # 花廊下的实体花池阻断出生端直线视野，旁边低台可跳上。
        for d in (-1,1):
            m.box(-1.65,0,d*10.8,1.65,2.25,d*12.2,tile,accent)
            m.box(1.65*d,0,3.05*d,3.5*d,.74,4.5*d,tile,tint)
        for d in (-1, 1):
            deck(8*d, 2*d, 12*d, 13*d)
            deck(-5*d, 10*d, 8*d, 14*d)
            climb(-5*d, 12*d-1.5, "+x" if d>0 else "-x")
            climb(11*d, -1.5, "-x" if d>0 else "+x")
            climb(10*d-1.5, 2*d, "+z" if d>0 else "-z")
            m.hold(9*d, height, 7*d)
            m.hold(0, height, 12*d)
            m.hold(7*d, height, 0)
            m.pillar(4*d, 6*d, 0, 4.6, 2.6, tile, accent)
    supports = {
        'solstice': [(7,1.6),(1.9,9),(16,1.5)],
        'warehouse': [(18,10),(5,14)],
        'lab': [(10,9)],
        'dock': [(4,4),(19,5)],
        'greenhouse': [(7,1.5)]
    }
    for a,b in supports[key]:
        for d in (-1,1):
            for e in (-1,1):
                m.pillar(a*d,b*e,0,height-.38,.65,'metal',accent)
    # 出生点与上层入口错开。交错的矮墙打断两端视线。
    for d in (-1, 1):
        for e in (-1, 1):
            m.light(10*d, 7, 9*e, "#ffb661" if key=="warehouse" else "#a4ecff", 2.2, 20, False)
            for j in range(4):
                m.spawn_h(d*(x-1.7), e*(3+j*2.2), yaw=d*1.57)
                m.spawn_z(e*(6+j*2.8), d*(z-1.3), yaw=0 if d>0 else 3.14)
            if key!="greenhouse": m.box(3*d-.6, 0, 3*e-.6, 3*d+.6, 1.35, 3*e+.6, tile, accent)
            m.box(d*(x-4), 0, 12*e, d*(x-4.6), 2.1, 15*e, tile, accent)
        m.box(8*d, 0, -1.3, 8*d+.6, 2.15, 1.3, tile, accent)
    return m
