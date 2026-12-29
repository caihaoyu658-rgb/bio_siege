'''潮汐天文港。游戏和 Blender 按同一份坐标施工，饰面标签不进入网络包。'''
from math import atan2, pi
from mapkit import MapBuilder

IVORY = '#fff2d6'
SAND = '#e4c29c'
BLUE = '#316588'
REEF = '#258f98'
NAVY = '#33465d'
RED = '#b95147'
SUN = '#edac58'
TWO = (-1, 1)


class Port(MapBuilder):
    def __init__(self):
        super().__init__('tideport', '潮汐天文港',
                         '登上星仪回廊，沿空桥转往灯塔或天线台。跳进浅水渠，从桥下包抄。',
                         (-46, -2, -36), (46, 28, 36),
                         dict(indoor=False, sky=['#245698', '#ffedce'], fog=['#d1e2e5', 36, 146],
                              hemi=['#cce6ff', '#d8b6b2', 1.26], envIntensity=.195, shadows=True,
                              sun=dict(dir=[-.65, .93, .55], color='#ffe2bc', intensity=2.88), exposure=.95))
        self.tags = {}

    def block(self, tag, x, y, z, w, h, d, color=IVORY, mat='panel'):
        self.tags[len(self.boxes)] = tag
        self.box(x-w/2, y, z-d/2, x+w/2, y+h, z+d/2, mat, color)

    def deck(self, tag, x, z, w, d, y=4, color=IVORY):
        self.block(tag, x, y-.44, z, w, .44, d, color, 'tiles')

    def stair(self, x, z, direction, width=3, y0=0, y1=4):
        start = len(self.boxes)
        self.stairs(x, z, direction, width, y0, y1, 'tiles', .5, IVORY)
        for i in range(start, len(self.boxes)):
            self.tags[i] = 'step' + direction


def tideport():
    m = Port()
    # 浅渠底标高 -25 cm，两步之内可从任意一侧离水。三座低桥和三座高桥相互错开。
    m.floor(-14, -36, 14, 36, 'tiles', tint='#f5e3c8')
    for s in TWO:
        m.floor(s*14, -36, s*20, 36, 'tiles', -.25, .75, '#299ba4')
        m.floor(s*20, -36, s*46, 36, 'tiles', tint='#e9d6bd')
        for z in (-25, 0, 25):
            m.block('quay', s*17, -.25, z, 6, .25, 5, '#dca479', 'wood')
        for z in (-13, 13):
            for i, h in enumerate((.4, .8, .4)):
                m.block('stone', s*(15.25+i*1.75), -.25, z+i-1, 1.5, h, 1.5, IVORY)
        for d in TWO:
            m.block('edge', 32*s, 0, 35.7*d, 28, .95, .6, SAND)
        m.block('edge', 0, 0, 35.7*s, 28, .95, .6, SAND)
        m.block('edge', 45.7*s, 0, 0, .6, .95, 70.8, SAND)
        m.clip(45.4*s, .95, -36, 46*s, 28, 36)
        m.clip(-46, -.25, s*35.4, 46, 28, s*36)
        m.block('sluice', 16*s, -.25, 35.68, 4, .95, .6, BLUE)
        m.block('sluice', 16*s, -.25, -35.68, 4, .95, .6, BLUE)
    # 中央星仪，中庭上下两圈均贯通。跨渠桥下也可穿行。
    m.block('orrery', 0, 0, 0, 4.6, 2.15, 4.6, NAVY)
    m.block('lens', 0, 2.15, 0, 2.55, 4.65, 2.55, REEF)
    m.light(0, 7.8, 0, '#73f9ff', 1.4, 15, False)
    for s in TWO:
        m.deck('gallery', 0, s*8.5, 22, 5)
        m.deck('gallery', s*8.5, 0, 5, 12)
        m.deck('viaduct', s*17, 0, 12, 3.6)
        # 单侧矮墙留射击口，另一侧可跳往水渠。
        m.block('rail', s*17, 4, s*1.65, 7, .85, .3, REEF)
        m.stair(5.5*s-1.5, 19*s, '-z' if s==1 else '+z')
        m.block('rail', -6*s, 4, 10.8*s, 4, .85, .4, REEF)
        m.block('planter', -6*s, 0, 15*s, 3, .95, 5, SAND)
        m.block('tree', -6*s, .95, 15*s, .65, 2.3, .65, NAVY)
        # 低维护通道横穿水渠边的发电机房，另一翼设连续跳箱。
        m.block('pump', 12*s, 0, -6*s, 3.5, .2, 6, BLUE)
        m.block('pump', 12*s, 1.65, -6*s, 3.5, 1.9, 6, REEF)
        for t in TWO:
            m.block('bulkhead', 12*s, .2, -6*s+t*2.7, 3.5, 1.45, .6, BLUE)
        for i in range(4):
            m.block('case', 12.4*s, 0, (9-1.72*i)*s, 2.6, .8*(i+1), 1.72, [BLUE, RED, SUN, REEF][i])
        for d in TWO:
            for x,z in [(9,4),(4,9)]:
                m.block('column', s*x, 0, d*z, 1.26, 3.56, 1.26, IVORY)
                m.block('column', s*x, 4, d*z, 1.26, 7, 1.26, IVORY)
            m.block('column', s*9, 0, d*9, 1.15, 3.56, 1.15, SAND)
        m.hold(7.5*s, 4, 7.75*s)
        m.hold(7.5*s, 4, -7.75*s)
        # 南北出生广场，楼上可越过小缺口直接跳到东西两侧的街顶。
        for d in TWO:
            x,z = 10*s,25*d
            m.deck('arcade', x, z, 7, 10)
            for u in TWO:
                for v in TWO:
                    m.block('post', x+2.8*u, 0, z+4.3*v, .8, 3.56, .8)
            m.block('cafe', x, 0, 26*d, 5, 3.56, 3, BLUE if d<0 else RED)
            for u in TWO:
                for v in TWO:
                    m.block('mast', x+2.91*u, 4, (26.4+v*2.74)*d, .21, 4.55, .21, NAVY)
            m.block('rail', x, 4, 29.8*d, 6.75, .8, .4, BLUE)
            m.deck('walk', 16*s, 21.5*d, 5, 3)
            m.deck('walk', 21.25*s, 21.5*d, 3.5, 3)
            m.stair(x-1.5, 12*d, '+z' if d==1 else '-z')
            # 防止交叉处安装时产生台阶侧向卡点。
            m.block('cart', s*3.9, 0, d*23, 2.8, 1.35, 1.65, REEF if s>0 else RED)
            m.hold(s*10, 4, 28*d)
            m.block('planter', s*4.5, 0, d*29, 3.5, .85, 1.8, IVORY)
        # 上层高桥和内廊接入两座观测楼，底层各有一间十字形大厅。
        tone = RED if s < 0 else BLUE
        m.deck('terrace', 30.5*s, 0, 15, 24)
        m.block('engine', 30*s, 0, 0, 5.8, 3.56, 5.8, tone)
        m.block('drum', 30*s, 4, 0, 6, 3.25, 6, tone)
        m.block('mount', 30*s, 7.25, 0, 5.5, 4, 5.5, NAVY)
        m.light(30*s, 2.7, -5, '#ffc977' if s<0 else '#6aeaff', .65, 9, False)
        # 双楼梯相反方向上行，分别在高台南北面落地。
        m.stair(25*s-1.5, 9.5, '-z', 3, 4, 7.25)
        m.stair(35*s-1.5, -9.5, '+z', 3, 4, 7.25)
        for d in TWO:
            m.deck('balcony', (30+1.75*d)*s, 5*d, 9.5, 4, 7.25)
            m.deck('balcony', (30+4.75*d)*s, 0, 3.5, 6, 7.25)
            m.block('rail', 30*s, 7.25, 6.81*d, 5, .88, .38, tone)
            m.block('rail', 37.8*s, 4, d*5, .4, .9, 5, tone)
            m.hold(s*(30+2.5*d), 7.25, 5*d)
            for a in (24, 37):
                for b in (4, 11):
                    m.block('post', a*s, 0, b*d, 1, 3.56, 1, IVORY)
            m.block('pod', (30+2*s*d)*s, 0, d*7.65, 1.72, 2.93, 1.72, NAVY)
            m.block('shutter', 37*s, 0, 7.5*d, 1, 3.56, 6, tone)
            m.block('kiosk', 24*s, 0, 7.5*d, 1, 3.56, 5, tone)
            m.block('rail', 31*s, 0, 11.5*d, 3.5, 1, .6, REEF)
            m.stair((27 if d==1 else 34)*s-1.5, d*20, '-z' if d==1 else '+z')
            # 角落街区的屋顶、天桥和木栈道构成第二条闭环。
            m.deck('market', 30.5*s, 25*d, 15, 10)
            for a in (23.6,37.4):
                for b in (20.8,29.2):
                    m.block('post', a*s, 0, b*d, .85, 3.56, .85, SAND)
            m.block('shop', 30.5*s, 0, 26.5*d, 11, 3.56, 5, tone)
            m.block('villa', (30.5+1.5*d)*s, 4, 27.25*d, 8, 4.75, 5, REEF if s*d>0 else RED)
            m.block('rail', 23.18*s, 4, 26.5*d, .36, .9, 6, REEF)
            m.hold(s*25, 4, d*22)
            m.deck('walk', 37*s, 16*d, 2, 8)
            m.block('planter', (33 if d==1 else 27)*s, 0, 16*d, 3, .95, 4, IVORY)
            m.block('tree', (33 if d==1 else 27)*s, .95, 16*d, .64, 2.25, .64, NAVY)
            # 外围路线用可跳的运输箱和船具柜分割视野。
            m.block('gear', 41.8*s, 0, d*18, 3, 2.8, 6, tone)
            m.block('case', 41.8*s, 0, d*22, 2.7, 1.55, 2, SUN)
            m.block('case', 40.5*s, 0, d*23.9, 2, .77, 1.8, BLUE)
            m.block('planter', 22*s, 0, d*30.4, 2.25, .85, 4, IVORY)
            m.block('tree', 22*s, .85, 30.4*d, .6, 2, .6, NAVY)
            m.block('case', s*31, 0, d*32, 4.5, 1.48, 1.75, REEF)
        # 两组人类分别沿广场中线、街顶进入，视线避开花池和拱廊立柱。
        for d in TWO:
            for a,y,z in [(2.1,0,33.6),(.85,0,28),(8.2,4,22.4),(11.8,4,22.4)]:
                m.spawn_h(a*d, z*s, y, atan2(a*d,z*s))
            for a in (2,5,8,11):
                m.spawn_z(43*s, a*d, 0, s*pi*.5)
        m.block('cart', s*40, 0, 0, 2.5, 1.35, 3.4, SUN)
    return m
