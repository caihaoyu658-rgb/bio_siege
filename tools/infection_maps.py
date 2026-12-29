"""感染地图。所有可落脚的屋面、车厢和连接桥都是实体，装饰条不参与寻路。"""
from mapkit import MapBuilder


STEEL = "#53677e"
DARK = "#293849"
GLASS = "#30526a"
WHITE = "#ebeff2"
RED = "#e44735"
AMBER = "#ffc04c"
ICE = "#92deec"


def _zone(key, name, desc, x, z, ground, wall, sky, hemi, sun, indoor=False):
    env = dict(indoor=indoor, sky=sky, fog=[sky[1], 29, 100], hemi=hemi,
               sun=dict(dir=[.45, .85, -.62], color=sun, intensity=1.1 if indoor else 2.35),
               exposure=1, envIntensity=.35, shadows=not indoor)
    m = MapBuilder(key, name, desc, (-x, -1, -z), (x, 18, z), env)
    m.floor(-x, -z, x, z, ground[0], tint=ground[1])
    h = 12 if indoor else (1.15 if key == "alpine" else 2.9)
    m.room_shell(-x, -z, x, z, 0, h, wall[0], .75, wall[1])
    if indoor:
        m.floor(-x, -z, x, z, "metal", 12.4, .4, DARK)
    for d in (-1, 1):
        if not indoor:
            m.clip(d*x, h, -z, d*(x-.75), 18, z)
            m.clip(-x, h, d*z, x, 18, d*(z-.75))
        # 16 人不会叠在一起。人类从南北进场，复活的感染体从东西两翼切入。
        for a in (-1, 1):
            for i in (2, 5, 8, 11):
                m.spawn_h(a*i, d*(z-2.5), yaw=0 if d > 0 else 3.14159)
                m.spawn_z(d*(x-2), a*i, yaw=d*1.5708)
    return m


def _deck(m, x0, z0, x1, z1, y, color=STEEL, line=AMBER, mat="metal"):
    """上层通道的外缘做撞色压条，方便从地面和跳台识别落点。"""
    m.floor(x0, z0, x1, z1, mat, y, .32, color)
    for z in (z0, z1):
        m.decor(x0, y-.28, z-.02, x1, y-.16, z+.02, "metal", line)
    for x in (x0, x1):
        m.decor(x-.02, y-.28, z0, x+.02, y-.16, z1, "metal", line)


def _climb(m, x, z, direction, width, y0, y1, color=STEEL):
    """每级 25 cm，半米进深对齐人机网格。"""
    m.stairs(x, z, direction, width, y0, y1, "metal", .5, color)


def _barricade(m, x, z, width, h, color=AMBER, y=0):
    """上沿带反光块的路障，底座和墙身的碰撞一致。"""
    a, b = x-width/2, x+width/2
    m.box(a, y, z-.4, b, y+h, z+.4, "metal", STEEL)
    for s in (-1, 1):
        f = z+.4*s
        m.decor(a, y+h-.34, f, b, y+h-.06, f+s*.02, "metal", DARK)
        for i in range(int(width)):
            m.decor(a+i+.1, y+h-.31, f, a+i+.6, y+h-.09, f+s*.04, "metal", color)


def _cross(m, x, y, z, size):
    m.decor(x-.03, y-size, z-size/3, x+.03, y+size, z+size/3, "metal", RED)
    m.decor(x-.03, y-size/3, z-size, x+.03, y+size/3, z+size, "metal", RED)


def cordon():
    m = _zone("cordon", "封锁街区", "从医院屋顶跳过北侧断桥，沿商铺后巷回防。救护车和临街窗口可临时守点。",
              28, 22, ("asphalt", None), ("concrete", "#e7dbcc"),
              ["#434f79", "#feb789"], ["#ffe6d2", "#b49999", 1.85], "#ffcc9e")
    blue = "#327d92"
    # 门诊楼与百货市场各有临街入口、侧门和后巷出口，底层能直接穿行。
    m.room_shell(-22, -11, -10, 8, 0, 3.68, "panel", tint="#d0e0e6",
                 west=[(-4, .5, 0, 2.8)], east=[(-9, -5, .8, 2.7), (-2, 1, 0, 3), (3, 6, .8, 2.7)],
                 north=[(-14, -11, 0, 2.6)], south=[(-15, -12, 0, 2.6)])
    m.room_shell(10, -8, 22, 11, 0, 3.68, "brick",
                 west=[(-7, -2, 0, 3), (1, 4, .8, 2.6), (6, 10, 0, 3)], east=[(3, 7, 0, 2.7)],
                 north=[(11, 14, 0, 2.8)], south=[(12, 15, 0, 2.6)])
    _deck(m, -22, -11, -10, 8, 4, WHITE, blue)
    _deck(m, 10, -8, 22, 11, 4, "#caab92", RED)
    _climb(m, -20, 16, "-z", 3, 0, 4, blue)
    _climb(m, 17, -16, "+z", 3, 0, 4, "#b8674e")
    for d in (-1, 1):
        # 楼梯背面可借逐级堆高的防疫物资箱转上屋顶。
        for i, height in enumerate((.8, 1.6, 2.4, 3.2)):
            m.box(d*17, 0, d*(17-1.5*i), d*20, height, d*(15.5-1.5*i),
                  "container", AMBER if i % 2 == 0 else WHITE)
        col = blue if d < 0 else RED
        m.decor(10*d, 3, 9.9*d, 9.78*d, 3.64, -7.85*d, "metal", col)
        for z in (-6, 0, 6):
            m.parapet_x(21.95*d, z-1.8, z+1.8, 4, height=.85, tint=col)
        # 后场空调机与前沿的短墙错位，遭到夹击能绕开或跳下楼。
        m.box(17*d, 4, 5*d, 20*d, 4.9, 8*d, "shutter", WHITE)
        m.parapet_x(10.1*d, -4.5, .5, 4, height=.8, tint=col)
        m.parapet_z(-7.9*d, 11*d, 15*d, 4, height=.8, tint=col)
        m.light(15*d, 3, 2*d, "#b3f8ff" if d < 0 else "#ffd5ac", .65, 9, False)
        # 人行道与禁行标线。
        m.decor(d*6.8, .003, -18, d*9.96, .02, 18, "concrete", "#eee1cd")
        m.decor(d*6.6, .004, -18, d*6.76, .02, 18, "metal", AMBER)
        for i in range(4):
            m.decor(d*.12, .004, d*(4+i*3.7), d*.23, .02, d*(6+i*3.7), "metal", WHITE)
        for i in range(-5, 6):
            m.decor(i-.32, .03, d*9.5, i+.32, .05, d*12, "metal", WHITE)
        _barricade(m, 0, d*15, 10, 2.05, col)
        _barricade(m, 6*d, d*5, 4, .9)
        m.box(5*d, 0, -6*d, 7*d, 1.85, -3*d, "container", col)
        m.box(11*d, 0, d*13, 14*d, .95, d*14.5, "wood")
    for z in (-3.5, 2):
        _cross(m, -9.94, 1.8, z, .62)
    m.box(-19, 0, -6.5, -15, .94, -5.6, "metal", blue)
    m.box(-16, 0, -5.6, -15, .94, -2, "metal", blue)
    m.box(-19, 0, 3, -14, 2.25, 4, "shutter", WHITE)
    for x in (13, 17):
        m.box(x, 0, -5.5, x+1, 1.9, -1, "shutter", WHITE)
        m.box(x, 0, 3.5, x+1, .92, 8, "wood")

    # 北侧天桥留两米断口，落空后可借桥墩掩护转进任一侧建筑。
    for d in (-1, 1):
        _deck(m, d, -10.5, 10*d, -7.5, 4, STEEL)
        m.parapet_z(-10.4, d*2, d*8, 4, height=.82, tint=STEEL)
        m.pillar(d*3, -9.2, 0, 3.68, 1, "concrete")
    _deck(m, 10, -10.5, 14, -8, 4, STEEL)

    # 救护车的保险杠、引擎盖和驾驶室组成跳点，车尾另有物资箱。
    m.box(-1.4, 0, -1, 1.4, 2.6, 3.2, "metal", WHITE)
    m.box(-1.27, 0, -2.35, 1.27, 1.8, -1, "metal", WHITE)
    m.box(-1.27, 0, -3.5, 1.27, .9, -2.35, "metal", WHITE)
    m.decor(-1.18, 1, -2.38, 1.18, 1.72, -2.35, "metal", GLASS)
    m.decor(-.94, .22, -3.52, .94, .74, -3.5, "shutter", DARK)
    for d in (-1, 1):
        m.decor(1.4*d, .62, -1, 1.43*d, .89, 3.2, "metal", RED)
        _cross(m, 1.4*d, 1.72, 1, .62)
        m.decor(1.27*d, 1, -2.21, 1.3*d, 1.72, -1.1, "metal", GLASS)
        m.decor(.84*d, .55, -3.54, 1.21*d, .84, -3.5, "metal", AMBER)
        m.decor(.41*d, 1.8, -1.75, .99*d, 1.98, -1.42, "metal", RED if d < 0 else ICE)
    m.box(-1.3, 0, 3.2, 1.3, 1.7, 4.6, "container", AMBER)
    m.box(-1.3, 0, 4.6, 1.3, .85, 6, "wood")
    for p in [(-12, 4, -8.5), (-18.5, 4, 4), (12, 4, 8.5), (18.5, 4, -4),
              (3.2, 4, -8.5), (0, 2.6, 1.9), (-12, 0, 4.5), (11.5, 0, 2)]:
        m.hold(*p)
    return m


def _train(m, x, z, color):
    """车底是可直接迈过的一级台阶。每节车厢有横穿门和能翻越的窗口。"""
    m.box(x-2, 0, z-13, x+2, .36, z+13, "metal", DARK)
    _deck(m, x-2, z-13, x+2, z+13, 3.5, WHITE, color)
    gaps = []
    for t in (-6.5, 6.5):
        # 一对车门夹着两扇可翻越侧窗。
        for a in (-4.25, 4.25):
            gaps.append((z+t+a-1.1, z+t+a+1.1, .36, 2.95))
        for a in (-1.4, 1.4):
            gaps.append((z+t+a-1.15, z+t+a+1.15, 1.2, 2.72))
    for s in (-1, 1):
        edge = x+2*s
        m.wall_x(edge, edge-.19*s, z-13, z+13, .36, 3.18, "metal", gaps, WHITE)
        for mid in (-6.5, 6.5):
            # 两排长椅用于从车内翻窗。中间保留 2.5 米过道。
            m.box(edge-.19*s, .36, z+mid-2.6, edge-.73*s, .81, z+mid+2.6, "metal", color)
            m.decor(edge, .61, z+mid-3.15, edge+.03*s, 1.09, z+mid+3.15, "metal", color)
            for a in (-3.05, 3.05):
                m.decor(edge, .36, z+mid+a-.09, edge+.04*s, 3, z+mid+a+.09, "metal", AMBER)
        m.decor(edge, 2.97, z-13, edge+.04*s, 3.15, z+13, "metal", color)
        end = z+13*s
        m.box(x-2, .36, end, x+2, 3.18, end-.22*s, "metal", color)
        m.decor(x-1.8, 1.42, end, x+1.8, 2.95, end+.04*s, "metal", DARK)
        for d in (-1, 1):
            m.decor(x+d*.06, 1.54, end, x+d*1.68, 2.82, end+.05*s, "metal", GLASS)
            m.decor(x+d*1.1, .8, end, x+d*1.74, 1.12, end+.05*s, "metal", WHITE)
        m.decor(x-1.5, .4, end, x+1.5, .65, end+.07*s, "metal", DARK)
        # 车顶风机为末端防守点留出一侧打斜线的射击角度。
        m.box(x-1.05, 3.5, z+7*s, x+1.05, 4.17, z+8.8*s, "shutter", STEEL)
        m.box(edge, .36, z-.35, edge-.9*s, 3.18, z+.35, "corrugated", STEEL)


def terminus():
    m = _zone("terminus", "零号终站", "穿过敞开的车门和侧窗，在两列列车间换线。车顶直通检票天桥，行李堆可以反包车尾。",
              23, 28, ("floor", "#b1c6d4"), ("panel", "#657c97"),
              ["#101e3c", "#314864"], ["#d6e7ff", "#9bb3cc", 1.75], "#b8d5fc", True)
    for d in (-1, 1):
        x = 7*d
        col = "#148ba9" if d < 0 else "#f3703b"
        _train(m, x, 2*d, col)
        for s in (-1, 1):
            # 钢轨和站台警戒线全长通向两侧封死的隧道。
            m.decor(x+s*.86, .001, -27.25, x+s*1.04, .075, 27.25, "metal", STEEL)
            m.decor(x+s*2.3, .001, -27.25, x+s*2.6, .022, 27.25, "metal", AMBER)
            m.decor(x-2.6, .02, 27.26*s, x+2.6, 4.85, 27.15*s, "shutter", DARK)
            m.decor(x-2.8, 4.85, 27.25*s, x+2.8, 5.21, 27.06*s, "metal", col)
            m.pillar(16*d, 8*s, 0, 3.18, .8, "metal", DARK)
            m.pillar(12*d, 12*s, 0, 12, 1.2, "metal", STEEL)
            m.decor(12*d-.63, 2.6, 12*s-.63, 12*d+.63, 3.2, 12*s+.63, "metal", col)
            m.light(11*d, 6.85, 8.5*s, "#a1d4ff" if d < 0 else "#ffc08b", 1.3, 16, False)
            m.light(7*d, 2.79, 2*d+6*s, "#ddf6ff", .32, 7, False)
        # 一端走楼梯，另一端可沿行李箱起跳，桥下站台可直接从两车之间通过。
        _deck(m, 14*d, -10, 19*d, 10, 3.5, STEEL, col)
        _deck(m, 9*d, -1.75, 14*d, 1.75, 3.5, STEEL, col)
        _climb(m, 16.5*d-1.5, -17*d, "+z" if d > 0 else "-z", 3, 0, 3.5, col)
        for i, h in enumerate((.88, 1.76, 2.64)):
            m.box(x-1.4, 0, d*(19.5-i*1.5), x+1.4, h, d*(18-i*1.5), "container",
                  WHITE if i == 1 else col)
        m.parapet_x(18.95*d, -10, 10, 3.5, height=.9, tint=col)
        m.parapet_x(14.05*d, 4*d, 10*d, 3.5, height=.8, tint=col)
        m.parapet_z(1.65*d, 9*d, 13*d, 3.5, height=.75, tint=col)
        # 检票台挡住两队基地间的直线，闸机中间留出冲刺通道。
        m.box(-4.8, 0, d*20.5, 4.8, 2.65, d*21.5, "shutter", col)
        m.decor(-4.85, 2.26, d*20.42, 4.85, 2.51, d*20.5, "metal", WHITE)
        for a in (-3.5, 0, 3.5):
            m.box(a-.38, 0, 14*d, a+.38, .9, 16*d, "metal", WHITE)
            m.decor(a-.3, .9, 14.2*d, a+.3, .925, 15.8*d, "metal", col)
        m.box(d*1.4, 0, d*6, d*2.9, 2.1, d*9, "shutter", STEEL)
        m.box(13*d, 0, 17*d, 17*d, 1, 19*d, "wood")
        m.box(11*d, 0, 3*d, 12*d, 1.78, 6*d, "metal", col)
        m.hold(x, 3.5, d*13)
        m.hold(x, 3.5, -9*d)
        m.hold(16.5*d, 3.5, 8*d)
        m.hold(x, .36, -9*d)
    _deck(m, -5, -1.75, 5, 1.75, 3.5)
    for d in (-1, 1):
        m.parapet_z(1.65*d, -3.7, 3.7, 3.5, height=.85, tint=WHITE)
    m.hold(0, 3.5, 0)
    return m


def silo():
    m = _zone("silo", "孢子冷却塔", "沿环廊爬上六米高的塔芯，跨过断口撤往南北哨台。底层可从检修口蹲行穿过。",
              24, 24, ("concrete", "#aac8b8"), ("corrugated", "#628582"),
              ["#15394e", "#9adfc2"], ["#d5fff4", "#83a4a7", 1.65], "#deffd6")
    mint, orange, hull = "#65ecc1", "#ff853d", "#416372"
    # 中心是贯穿三层的实心反应塔，任何高度都可以绕塔切断对面视线。
    m.box(-3, 0, -3, 3, 12, 3, "corrugated", hull)
    for y in (.2, 2.5, 5.4, 8.6, 11.4):
        m.decor(-3.07, y, -3.07, 3.07, y+.24, 3.07, "metal", mint)
    for d in (-1, 1):
        col = mint if d < 0 else orange
        # 中层环道宽三至四米。一边的楼梯被堵后，另三处仍有上升路线。
        _deck(m, -15, 11*d, 15, 15*d, 3, hull, col)
        _deck(m, 12*d, -11, 15*d, 11, 3, hull, col)
        _climb(m, -8*d-1.5, 21*d, "-z" if d > 0 else "+z", 3, 0, 3, col)
        _climb(m, d*21, 4*d-1.5, "-x" if d > 0 else "+x", 3, 0, 3, col)
        m.parapet_x(14.94*d, -9*d, .5*d, 3, height=.82, tint=hull)
        m.parapet_z(14.94*d, 4*d, 13*d, 3, height=.82, tint=hull)
        # 内层通向塔芯，外层尽头的独立哨台可助跑跨越 1.5 米断口。
        _deck(m, 3*d, -3, 6*d, 3, 6, WHITE, mint)
        _deck(m, -6, 3*d, 6, 6*d, 6, WHITE, mint)
        _climb(m, 12*d, -1.5, "-x" if d > 0 else "+x", 3, 3, 6, STEEL)
        _deck(m, -1.5, 6*d, 1.5, 9.5*d, 6, WHITE, col)
        _deck(m, -2, 11*d, 2, 15*d, 6, WHITE, col)
        _climb(m, 8*d, 13*d-1.5, "-x" if d > 0 else "+x", 3, 3, 6, hull)
        m.parapet_z(14.94*d, -2, 2, 6, height=.86, tint=col)
        m.parapet_z(5.94*d, 2.8*d, 6*d, 6, height=.86, tint=hull)
        m.parapet_x(5.94*d, -5*d, -2.5*d, 6, height=.86, tint=hull)
        m.light(0, 7.4, 8*d, "#65ffe0" if d < 0 else "#ffad67", .8, 12, False)
        for s in (-1, 1):
            m.pillar(13.5*s, 13*d, 0, 2.68, 1, "metal", STEEL)
            m.pillar(13.5*s, 6*d, 0, 2.68, .75, "metal", STEEL)
            m.pillar(5*s, 5*d, 0, 5.68, .85, "metal", hull)
            m.pillar(1.55*s, 14.4*d, 3, 5.68, .7, "metal", hull)
            # 地面两侧机房的检修口净高 1.35 米，沿外面跑可绕开。
            m.wall_x(8*s, 9*s, d*7.5-3, d*7.5+3, 0, 2.7, "panel",
                     [(d*7.5-1.1, d*7.5+1.1, 0, 1.35)], hull)
            m.decor(8*s-.03*s, 1.35, d*7.5-1.2, 9*s+.03*s, 1.55, d*7.5+1.2, "metal", col)
        m.box(17*d, 0, -9*d, 19*d, 2.4, -3*d, "container", hull)
        m.box(16*d, 0, 10*d, 18*d, .92, 14*d, "container", col)
        m.box(3*d, 0, -8*d, 5*d, .85, -6*d, "metal", col)
        m.box(-4.9, 0, 17*d, 4.9, 2.1, 18*d, "corrugated", hull)
        m.decor(-4.9, 1.65, 16.95*d, 4.9, 1.85, 18.05*d, "metal", col)
        m.hold(0, 6, 13.25*d)
        m.hold(4.5*d, 6, 4.5*d)
        m.hold(13.4*d, 3, -8*d)
        m.hold(-11*d, 3, 13.5*d)
    return m


def _cabin(m, x, color):
    # 厢底走南侧检修道，车顶走北侧窄桥，门洞纵横互通。
    _deck(m, x-2.5, -2, x+2.5, 2, 2.5, DARK, color)
    _deck(m, x-2.5, -2, x+2.5, 2, 5.5, color, WHITE)
    m.room_shell(x-2.5, -2, x+2.5, 2, 2.5, 5.18, "metal", .15, color,
                 north=[(x-2.1, x+2.1, 3.27, 4.87)], south=[(x-1.15, x+1.15, 2.5, 4.99)],
                 west=[(-1.23, 1.23, 2.5, 4.99)], east=[(-1.23, 1.23, 2.5, 4.99)])
    for s in (-1, 1):
        m.decor(x-2.53, 5, 1.99*s, x+2.53, 5.24, 2.04*s, "metal", DARK)
        m.decor(x+1.42*s, 2.88, 2, x+2.25*s, 3.09, 2.04, "metal", WHITE)
        m.decor(x+1.4*s, 3.5, 2, x+2.22*s, 4.85, 2.03, "metal", GLASS)
    m.box(x-.09, 3.27, -2, x+.09, 4.87, -1.85, "metal", DARK)


def alpine():
    m = _zone("alpine", "雪岭索道", "从山站冲上三节吊舱的车顶，走窄桥或直接跳舱。被夹击时跳到南侧检修道，从舱内反绕。",
              30, 21, ("tiles", "#ddeafa"), ("metal", "#63829f"),
              ["#3071b1", "#d6efff"], ["#ebf7ff", "#bbcae9", 1.75], "#fff5df")
    for x in (-7, 0, 7):
        _cabin(m, x, RED if x else AMBER)
    _deck(m, -13, 2, 13, 4, 2.5, STEEL, AMBER, "grate")
    for d in (-1, 1):
        color = RED if d < 0 else "#3478ac"
        _deck(m, 2.5*d, -2, 4.5*d, -.65, 5.5, DARK, AMBER, "grate")
        _deck(m, 9.5*d, -2, 13*d, -.3, 5.5, DARK, AMBER, "grate")
        _deck(m, 9.5*d, -1.3, 13*d, 2, 2.5)
        # 双层索道站。南北两侧可上站厅，屋顶为站内楼梯留出挑空。
        _deck(m, 13*d, -6, 22*d, 6, 2.5, WHITE, color)
        _deck(m, 13*d, -6, 18*d, 6, 5.5, WHITE, color)
        _deck(m, 21*d, -6, 22*d, 6, 5.5, WHITE, color)
        _deck(m, 18*d, -6, 21*d, -2.5, 5.5, WHITE, color)
        _deck(m, 18*d, 2.5, 21*d, 6, 5.5, WHITE, color)
        _climb(m, 15.5*d-1.5, 11, "-z", 3, 0, 2.5, color)
        _deck(m, 18*d, -9, 22*d, -6, 2.5, STEEL, color)
        _climb(m, 20*d-1.5, -14, "+z", 3, 0, 2.5, STEEL)
        _climb(m, 19.5*d-1.5, -3.5, "+z", 3, 2.5, 5.5, color)
        # 站外消防梯从地面直达屋顶，不与站内楼梯挤同一个拐角。
        _climb(m, 20.5*d-1.5, 17, "-z", 3, 0, 5.5, STEEL)
        m.parapet_x(13.06*d, 1, 5.9, 5.5, height=.82, tint=color)
        m.parapet_z(-5.9, 13*d, 17*d, 5.5, height=.82, tint=color)
        m.box(13*d, 2.5, -5.8, 13.28*d, 5.18, -3, "metal", color)
        m.box(16*d, 0, -1.5, 20*d, 2.18, 1.5, "wood")
        for s in (-1, 1):
            m.pillar(14*d, 5.2*s, 0, 2.18, .72, "metal", DARK)
            m.pillar(21*d, 5.2*s, 0, 2.18, .72, "metal", DARK)
            m.pillar(17.3*d, 5.2*s, 2.5, 5.18, .72, "metal", DARK)
            m.pillar(21.5*d, 5.2*s, 2.5, 5.18, .72, "metal", DARK)
        # 地面可从积雪货箱跳上检修道，或绕过索道站避开中央火力。
        m.box(4*d, 0, 4, 7*d, 1.68, 5.75, "container", color)
        m.box(4*d, 0, 5.75, 7*d, .84, 7.5, "wood")
        m.box(7*d, 0, -10, 10*d, 2.25, -6, "wood")
        m.box(6.94*d, 2.25, -10.06, 10.06*d, 2.45, -5.94, "tiles", WHITE)
        m.box(22*d, 0, 8, 24*d, 1.8, 13, "container", color)
        _barricade(m, 0, 14*d, 10, 1.95, color)
        _barricade(m, 12*d, 10.5, 3, .9, color)
        m.light(15*d, 4.8, 1, "#ffbd7d", .48, 8, False)
        m.hold(15*d, 5.5, 4.2)
        m.hold(20*d, 5.5, -4.5)
        m.hold(7*d, 2.5, -.4)
        m.hold(7*d, 5.5, .8)
    m.hold(0, 5.5, 0)
    return m


INFECTION_MAPS = [cordon, terminus, silo, alpine]
