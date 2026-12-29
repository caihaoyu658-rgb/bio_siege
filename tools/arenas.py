"""Three independent arenas. Geometry is shared by the server and the Blender scene."""
from mapkit import MapBuilder

palettes={
    'crown':('王冠圣庭','三路竞技 · 穿过双列柱廊，从侧翼高台夺取中庭。','#eee7d0','#907044','#508adb','#f5dbaf'),
    'astral':('星穹仪宫','竞技 · 争夺星仪下的中央天桥，沿两翼低路反包。','#555389','#c6a476','#170d44','#9774c2'),
    'forge':('熔火王座','竞技 · 双层外环环绕中央熔炉，利用交错石墙转移。','#543f45','#a45d2c','#481f2c','#ec773a')}
def arena(key):
    name,desc,tile,trim,high,low=palettes[key]
    m=MapBuilder(key,name,desc,(-29,-1,-33),(29,23,33),dict(
        indoor=False,sky=[high,low],fog=[low,40,130],hemi=['#ffeedd',low,1.6],
        sun=dict(dir=[.46,.84,-.68],color='#ffeecc',intensity=2.3),exposure=1,envIntensity=.4,shadows=True))
    m.floor(-29,-33,29,33,'tiles',tint=tile)
    m.room_shell(-29,-33,29,33,0,5,'tiles' if key=='crown' else 'brick',1,tint=tile)
    def wall(x,z,w,d,h=3):
        m.box(x-w/2,0,z-d/2,x+w/2,h,z+d/2,'tiles' if key=='crown' else 'brick',tile)
    def gallery(x,z,w,d,h):
        m.floor(x-w/2,z-d/2,x+w/2,z+d/2,'tiles',h,.45,tile)
        for s in (1,-1):
            m.stairs(x-w/2,z+s*(d/2+h*1.6),'-z' if s>0 else '+z',w,0,h,'tiles',.4,tile)
            m.hold(x,h,z+s*d*.34)
            wall(x,z+s*d*.31,1.4,1.4,h-.45)
    for s in (1,-1):
        wall(0,s*24,13,1.4,3.4)
        for i in range(8):
            m.spawn_h((i-3.5)*1.6,s*30,yaw=0 if s>0 else 3.14)
            m.spawn_z((i-3.5)*1.6,s*27,yaw=0 if s>0 else 3.14)
        for a in (-1,1):
            wall(15*a,s*20,6,1.6,2.5)
            wall(23*a,14*s,2,4,2)
            m.light(12*a,6,17*s,'#ff6c34' if s<0 else '#47bdff',2.7,16,False)
        if key=='crown':
            gallery(s*15,0,6,16,3)
            for i in range(-2,3): wall(s*8,6*i,2,2,9)
            wall(0,9*s,4,2,1.5)
            wall(3*s,0,2,7,2.6)
        elif key=='astral':
            for a in (-1,1):
                wall(s*11,a*10,2,10,4)
                wall(s*17,a*4,5,2,2)
            wall(s*22,0,2,9,3)
            m.hold(s*18,0,12)
        else:
            gallery(s*19,0,5,19,4)
            wall(7*s,5*s,4,13,4)
            wall(5*s,-9*s,9,2,2)
            wall(12*s,-6*s,1.5,6,3)
            wall(2*s,16*s,5,2,2)
    if key=='astral': gallery(0,0,8,24,4)
    if key=='forge':wall(0,0,5,5,6)
    return m

def bases(data):
    z=data['bounds']['max'][2]-1
    if data['id'] in palettes:z=32
    # Two ranks with enough separation for eight players per side.
    data['bases']={k:[[(-4.4,-2.3,2.3,4.4)[i],0,d*(z-1.25-1.35*j),0 if d==1 else 3.14159]
                      for i in range(4) for j in range(2)] for k,d in [('red',-1),('blue',1)]}
