'''在 Blender 中生成与 tideport.py 共用尺寸的海上天文台，独立导出 GLB 和可编辑分区工程。'''
from collections import defaultdict
from functools import lru_cache
from math import pi, sin, cos, tau, sqrt, atan2
from pathlib import Path
import json
import sys
import random

import bpy
import numpy as np
from mathutils import Vector as V

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from tideport import tideport

port = tideport()
live = json.loads((ROOT / 'shared/maps/tideport.json').read_text(encoding='utf8'))
assert port.boxes == live['boxes'], '先运行 python tools/build_maps.py tideport'
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
rng = random.Random(1927)
two = (-1,1)
ivory, paper, biscuit, clay = 0xffecc4, 0xfff9e9, 0xd29a67, 0xb86242
gold, sun, brass, bronze = 0xe5a048, 0xffdc80, 0xb76b2f, 0x784027
teal, peacock, ink, lapis = 0x118f98, 0x0c535f, 0x132942, 0x215184
glass, mint, ruby, rose = 0x247594, 0x76ffff, 0xb3323f, 0xef5873
iron, wood = 0x415470, 0x703626
Y = V((0,1,0))
layers = defaultdict(lambda: ([], [], []))
district = 'Meridian'


@lru_cache(None)
def rgb(c):
    return [((c>>a & 255)/255)**2.2 for a in (16,8,0)]+[1.]


def mesh(verts, faces, c, finish='Stone'):
    if isinstance(c,tuple):
        c,finish = c
    pts, polys, colors = layers[district, finish]
    k = len(pts)
    pts.extend((x,-z,y) for x,y,z in verts)
    polys.extend(tuple(k+i for i in f) for f in faces)
    if isinstance(c,list):
        colors.extend(rgb(t) for t in c)
    else:
        colors.extend([rgb(c)]*(len(pts)-k))


def metal(c):
    return c,'Brass'


def glow(c):
    return c,'Glow'


def connect(n):
    return [tuple(range(n-1,-1,-1)),tuple(range(n,2*n))]+[
        (j,(j+1)%n,n+(j+1)%n,n+j) for j in range(n)]


def block(x,y,z,w,h,d,c,rot=0,cut=0):
    a,b=w*.5,d*.5
    u,v=cos(rot),sin(rot)
    cut=min(cut,a*.92,b*.92)
    path = [(-a,-b),(-a,b),(a,b),(a,-b)] if cut==0 else [
        (-a,-b+cut),(-a,b-cut),(-a+cut,b),(a-cut,b),
        (a,b-cut),(a,-b+cut),(a-cut,-b),(-a+cut,-b)]
    mesh([(x+t*u-q*v,y+s*h*.5,z+q*u+t*v) for s in two for t,q in path],connect(len(path)),c)


def frame(axis):
    axis=V(axis).normalized()
    u=axis.orthogonal().normalized()
    return u, axis.cross(u)


def circles(p,axis,r,n):
    p=V(p)
    u,v=frame(axis)
    return [p+r*(cos(i*tau/n)*u+sin(i*tau/n)*v) for i in range(n)]


def pipe(a,b,r,c,end=None,n=8):
    dr=V(b)-V(a)
    mesh(circles(a,dr,r,n)+circles(b,dr,end if end is not None else r,n),connect(n),c)


def drum(x,y,z,r,h,c,end=None,n=32):
    pipe((x,y,z),(x,y+h,z),r,c,end,n)


def hoop(p,axis,r,w,c,n=48,k=5):
    p=V(p)
    axis=V(axis).normalized()
    u,v=frame(axis)
    pts=[]
    for j in range(n):
        q=cos(j*tau/n)*u+sin(j*tau/n)*v
        for a in range(k):
            pts.append(p+q*(r+w*cos(tau*a/k))+axis*(w*sin(tau*a/k)))
    mesh(pts,[(a*k+j,((a+1)%n)*k+j,((a+1)%n)*k+(j+1)%k,a*k+(j+1)%k)
         for a in range(n) for j in range(k)], c)


def orb(p,r,c,n=10,k=6,flute=0):
    x,y,z=p
    rx,ry,rz=(r,r,r) if isinstance(r,(int,float)) else r
    pts=[]
    for j in range(k+1):
        b=(j/k-.5)*pi
        for i in range(n):
            a=i*tau/n+j*.18
            s=cos(b)*(1+rng.uniform(-flute,flute) if flute else 1)
            pts.append((x+rx*cos(a)*s,y+sin(b)*ry,z+rz*sin(a)*s))
    faces=[]
    for i in range(n):
        for j in range(k):
            a,b=j*n+i,j*n+(i+1)%n
            faces.append((a,b+n,b) if j==0 else (a,a+n,b) if j==k-1 else (a,a+n,b+n,b))
    mesh(pts,faces,c)


def star(p,axis,r,c,points=8):
    axis=V(axis).normalized()
    u,v=frame(axis)
    p=V(p)
    path=[]
    for j in range(2*points):
        a=pi*j/points
        path.append(p+(u*cos(a)+v*sin(a))*r*(.32 if j%2 else .71 if j%4 else 1))
    mesh(path+[p+axis*r*.12],[(i,(i+1)%len(path),len(path)) for i in range(len(path))],c)


def curve(path,w,c,n=5):
    for a,b in zip(path,path[1:]):
        pipe(a,b,w,c,n=n)


def arch(a,b,y,h,thick,c):
    a,b=V(a),V(b)
    # Stone voussoirs have an elliptical soffit and a flat extrados to carry the roof.
    normal=Y.cross(b-a).normalized()
    last=None
    for i in range(17):
        t=pi*i/16
        p=a.lerp(b,.5-.5*cos(t))+Y*y
        foot=p+Y*(h*sin(t))
        top=p+Y*(h+.45)
        now=[foot-normal*thick,foot+normal*thick,top+normal*thick,top-normal*thick]
        if last:
            mesh(last+now,connect(4),c if i%2 else ivory)
            for s in two:
                pipe(last[0 if s<0 else 1],now[0 if s<0 else 1],.098,metal(gold),n=6)
        last=now
    mid=(a+b)*.5+Y*(y+h-.14)
    for s in two:
        star(mid+normal*s*(thick+.05),s*normal,.42,metal(sun),4)


def meridian():
    global district
    district='Meridian'
    # Octagonal arcade, zodiac frieze and segmented copper dome.
    corners=[(9,0,4),(4,0,9),(-4,0,9),(-9,0,4),(-9,0,-4),(-4,0,-9),(4,0,-9),(9,0,-4)]
    for a,b in zip(corners,corners[1:]+corners[:1]):
        arch(a,b,7.52,3.13,.46,paper)
        # 二层拱下有足够跳跃空间；一层不在入口处增加虚假遮挡。
        for f in [.18,.82]:
            point=V(a).lerp(V(b),f)
            pipe(point+Y*8.3,point+Y*10,.035,brass,n=5)
            lamp(*(point+Y*8),.79)
    for y,r,h,c in [(10.94,10.72,.3,peacock),(11.19,10.93,.18,metal(gold)),
                    (11.36,10.45,1.21,lapis),(12.46,10.7,.25,metal(gold)),(12.67,10.34,.42,ivory)]:
        drum(0,y,0,r,h,c,n=64)
    for i in range(64):
        a=i*tau/64
        x,z=cos(a),sin(a)
        if i%4==0:
            star((x*10.53,11.94,z*10.53),(x,0,z),.53,glow(sun))
        else:
            block(x*10.48,11.94,z*10.48,.1,.64 if i%2==0 else .32,.093,metal(gold),a)
        if i%2==0:
            block(10.58*x,10.8,10.58*z,.62,.53,.48,ivory,a)
    base=12.91
    def point(i,j,r=10.1):
        a=i*tau/48
        b=j*pi*.5/12
        return V((r*cos(b)*cos(a),base+r*.9*sin(b),r*cos(b)*sin(a)))
    for i in range(48):
        # The deep meridian slit and brass ribs are visible from both approaches.
        for j in range(12):
            p,q,t,f=point(i,j),point(i+1,j),point(i+1,j+1),point(i,j+1)
            gap=abs((i+.5)%24-12)<2
            c=ink if gap else [0x177982,0x19919a,0x24a4a2,0x147b88][(i//2+j//4)%4]
            if j==11:mesh([q,p,t],[(0,1,2)],metal(c))
            else:mesh([q,p,f,t],[(0,1,2,3)],metal(c))
            if i%2==0:
                pipe(p,f,.21 if i%24 in (10,14) else .084,metal(gold if i%4==0 or i%24 in (10,14) else peacock),n=5)
            if j in (1,5,9):
                pipe(p,q,.065,metal(brass if j==5 else gold),n=5)
    drum(0,21.8,0,2,1.1,metal(gold),.92)
    drum(0,22.9,0,.93,.52,peacock,.6)
    orb((0,23.6,0),.52,glow(mint))
    pipe((0,23.5,0),(0,25.8,0),.18,metal(gold),.012)
    # Fork, graduated barrel, scalloped flange and lens stack.
    axis=V((-.085,.51,.86)).normalized()
    pivot=V((0,base+.5,0))
    u,v=frame(axis)
    def at(t):
        return pivot+axis*t
    for start,end,r,col,finish in [
            (7.68,10.6,2.27,ink,1.93),(9.8,10.35,2.21,brass,2.24),(10.35,10.55,2.18,sun,2.18),
            (10.55,14.6,1.77,peacock,1.94),(12.26,12.52,1.98,gold,2.0),(14.6,14.94,2.18,sun,2.28),
            (14.94,15.8,2.24,lapis,2.24),(15.8,16.16,2.32,gold,2.32),(16.16,16.24,1.99,ink,1.99),
            (16.24,16.28,1.76,glass,1.76)]:
        pipe(at(start),at(end),r,metal(col),finish,n=36)
    for i in range(18):
        d=u*cos(tau*i/18)+v*sin(tau*i/18)
        pipe(at(10.4)+d*1.8,at(14.65)+d*1.94,.068,metal(gold),n=5)
        pipe(at(15)+d*2.25,at(15.78)+d*2.25,.075,glow(mint) if i%3==0 else metal(brass),n=5)
    for r in (1.82,1.6,.83):
        hoop(at(16.3),axis,r,.05,glow(mint))
    orb(at(16.13),1.43,metal(0x164d82),24,12)
    star(at(17.57),axis,.82,glow(mint))
    # The planetarium's underside doubles as the dial for a suspended orrery.
    for r in (2.8,4.5,6.2,8.9):
        hoop((0,10.89,0),Y,r,.07,metal(gold))
    for i in range(16):
        a=i*tau/16
        star((7.4*cos(a),10.85,7.4*sin(a)),-Y,.59,glow(sun),4)
    for h,r in [(0,2.44),(.5,2.37),(2,2.48),(2.15,2.33),(6.69,1.58)]:
        hoop((0,h+.05,0),Y,r,.135,metal(gold))
    for a in range(8):
        x,z=1.79*cos(a*pi/4),1.79*sin(a*pi/4)
        pipe((x,2.18,z),(x,6.65,z),.065,metal(sun))
    # Rotate the celestial rings around world Y in the game.
    district='Orrery'
    center=V((0,8.35,0))
    orb(center,1.12,glow(0x65ecff),32,20)
    for i in range(3):
        axis=V((cos(i*2.1),1.45+i,sin(i*2.1))).normalized()
        u,v=frame(axis)
        r=1.84+i*1.15
        hoop(center,axis,r,.074,metal(sun),64)
        a=1.2+i*2.24
        p=center+r*(u*cos(a)+v*sin(a))
        orb(p,.27+.09*i,glow([rose,sun,0x97aaff][i]),14,8)
        if i==2:hoop(p,axis,.68,.06,metal(ivory),24)
    district='Meridian'

def lamp(x,y,z,s=1):
    drum(x,y-.4*s,z,.2*s,.77*s,glow(0xffdc70),.27*s,8)
    drum(x,y+.37*s,z,.42*s,.31*s,metal(brass),.05*s,8)
    drum(x,y-.61*s,z,.08*s,.22*s,metal(gold),.28*s,8)
    for i in range(4):
        a=i*pi/2
        pipe((x+.21*s*cos(a),y-.39*s,z+.21*s*sin(a)),(x+.28*s*cos(a),y+.39*s,z+.28*s*sin(a)),.034*s,ink,n=4)


def stations():
    global district
    district='Beacon'
    for y,r,t,r2,c in [(11,4.13,.42,3.9,ivory),(11.42,3.9,.37,3.9,metal(brass)),
                        (11.79,3.87,4.35,3.26,ruby),(16.14,3.26,4.2,2.68,paper),
                        (20.34,2.68,3.24,2.19,ruby),(23.58,2.19,.65,3.6,peacock),
                        (24.23,3.6,.3,3.6,metal(gold)),(24.53,2.52,.73,2.44,ink),
                        (25.26,2.32,2.69,2.32,glow(0xffed9b)),(27.95,2.89,.24,2.89,metal(gold)),
                        (28.19,3,.38,2.42,teal),(28.57,2.42,1.58,.22,peacock),(30.15,.31,2.3,.04,metal(gold))]:
        drum(-30,y,0,r,t,c,r2,32)
    for i in range(16):
        a=i*tau/16
        x,z=cos(a),sin(a)
        pipe((-30+2.36*x,25.2,2.36*z),(-30+2.36*x,28,2.36*z),.084,metal(bronze))
        pipe((-30+3.43*x,24.5,3.43*z),(-30+3.43*x,25.54,3.43*z),.05,ink,n=5)
        pipe((-30+2.48*x,28.5,2.48*z),(-30+.21*x,30.16,.21*z),.065,metal(gold),n=5)
        if i%4==0:
            for j in range(3):
                h=13.2+4.26*j
                p=V((-30,h,0))
                d=V((x,0,z))
                t=3.69-.59*j
                pipe(p+d*(t-.17),p+d*(t+.15),.71,metal(gold),n=18)
                pipe(p+d*(t+.15),p+d*(t+.19),.55,ink,n=18)
                hoop(p+d*(t+.19),d,.41,.04,glow(0xffdf96),18)
    for h in (24.96,25.54):
        hoop((-30,h,0),Y,3.43,.075,ink)
    # East radio telescope. Paraboloid panels carry the feed on a real four-leg truss.
    district='Array'
    p=V((30,15.7,0))
    normal=V((-.55,.78,.32)).normalized()
    u,v=frame(normal)
    drum(30,11.17,0,4.04,.44,ivory,n=24)
    drum(30,11.61,0,3.8,.24,metal(gold),n=24)
    drum(30,11.85,0,2.87,.61,lapis,2.6,24)
    for i in two:
        block(30+1.75*i,13.85,0,1.22,3.1,3.14,teal,cut=.43)
        pipe((30,15,0),(30+2.57*i,15,0),1.14,metal(gold),n=18)
    def point(r,i):
        a=i*tau/32
        return p+(u*cos(a)+v*sin(a))*r+normal*(r*r*.046)
    for i in range(32):
        for j in range(6):
            a,b=.33+j*1.4,1.73+j*1.4
            mesh([point(a,i),point(b,i),point(b,i+1),point(a,i+1)],[(0,1,2,3)],
                 [paper,0xd3f5ff,0xb4d7da,0xefede2][(i//3+j)%4])
            pipe(point(a,i),point(b,i),.072,iron,n=5)
            if j in (2,5):pipe(point(b,i),point(b,i+1),.12,metal(gold if j==5 else teal),n=6)
        if i%2==0:
            a=point(5,i)-normal*1.4
            pipe(point(.33,i),a,.084,peacock)
            pipe(a,point(8.72,i),.092,peacock)
            pipe(a,point(5.8,i+2),.08,brass)
        if i%8==0:
            pipe(point(7.6,i),p+normal*7.9,.115,iron)
    pipe(p+normal*7,p+normal*9,1.1,metal(gold),.39,18)
    pipe(p+normal*9,p+normal*10,.26,glow(mint))
    for t in (7.8,8.34):
        hoop(p+normal*t,normal,1,.08,lapis,24)


def flowers(x,y,z,s,light=False):
    for i in range(11):
        a=i*2.4
        pos=V((x,y,z))
        offset=V((s*cos(a),0,s*sin(a)))
        tip=pos+offset*rng.uniform(.45,1)+Y*rng.uniform(.28,.75)*s
        mid=pos.lerp(tip,.5)+Y*.27*s
        u=Y.cross(offset)*.19
        mesh([pos,mid-u,tip,mid+u,mid+Y*.07],[(0,1,4),(1,2,4),(2,3,4),(3,0,4)],rng.choice((0x125648,0x228465,0x84b943,0x4b9651)))
        if i%3==0:
            # Separate petals, stem and stamen instead of a single solid flower.
            pipe(pos,tip,.024,peacock,n=4)
            for j in range(6):
                u=V((cos(j*pi/3),0,sin(j*pi/3)))*s*.28
                v=Y.cross(u)*.54
                q=tip+u*.62+Y*.11
                mesh([tip,q-v,tip+u+Y*.18,q+v,q-Y*.05],
                     [(0,1,4),(1,2,4),(2,3,4),(3,0,4)],
                     (0xffb33d,0xffde75)[j%2] if light else (0xf04765,0xff839a)[j%2])
            orb(tip+Y*.1,.086,sun,5,3)


def tree(x,y,z,kind):
    pipe((x,y,z),(x,y+1.85,z),.42,wood,.27,n=9)
    for i in range(5):
        a=i*2.4
        tip=(x+cos(a)*1.54,y+2.4+i*.37,z+sin(a)*1.54)
        pipe((x,y+1,z),tip,.2,wood,.065,n=6)
        if kind:
            for j in range(4):
                p=V(tip)+V((rng.uniform(-.74,.74),rng.uniform(-.36,.67),rng.uniform(-.74,.74)))
                orb(p,(1.27,.97,1.18),rng.choice((0xe75266,0xff9398,0xd83b60,0xffafab,0xdd6474)),8,4,.35)
        else:
            for j in range(7):
                b=j*tau/7
                d=V((cos(b),0,sin(b)))
                q=Y.cross(d)
                p=V(tip)
                mesh([p,p+d+q*.31+Y*.75,p+d*2-Y*rng.uniform(.01,.5),p+d-q*.31+Y*.75,p+d+Y*.96],
                     [(0,1,4),(1,2,4),(2,3,4),(3,0,4)],rng.choice((0x237067,0x36865a,0x88b641,0x156658)))


def frontage(x,y,z,w,h,axis,coat,shade=False):
    # 局部坐标的 +Z 指向门外。门廊与墙面分开，便于更换朝向和宽度。
    a=axis*pi/2
    tangent=V((cos(a),0,sin(a)))
    outward=V((-sin(a),0,cos(a)))
    def pt(u,v,d):
        return V((x,y,z))+tangent*u+Y*v+outward*d
    def panel(u,v,d,sw,sh,sz,c):
        block(*pt(u,v,d),sw,sh,sz,c,a)
    sections=max(1,round(w/2.55))
    step=w/sections
    for i in range(sections):
        u=step*(i-(sections-1)/2)
        sw=step*.78
        low=.34 if i==sections//2 else h*.26
        height=h*.8-low
        panel(u,h*.5,.022,sw+.15,h*.8,.09,ivory)
        panel(u,low+height*.5,.081,sw,height,.06,ink)
        panel(u,low+height*.5,.121,sw-.19,height-.16,.04,glass if i%2 else peacock)
        for m in (-1,0,1):
            panel(u+m*sw*.44,low+height*.5,.159,.068,height,.047,metal(gold))
        # Window catches and narrow strips of reflected sky.
        for dx in (-.18,.18):
            a0=pt(u+sw*dx,low+height*.7,.144)
            a1=pt(u+sw*dx+sw*.15,low+height*.93,.144)
            mesh([a0,a0+tangent*.068,a1+tangent*.068,a1],[(0,1,2,3)],0x4c9da9)
        if i==sections//2:
            for s in two:
                pipe(pt(.11*s,low+height*.32,.171),pt(.11*s,low+height*.51,.171),.043,metal(gold),n=6)
        panel(u,low+height*.64,.16,sw,.062,.062,metal(gold))
        panel(u,low,.154,sw+.18,.14,.28,ivory)
        if i!=sections//2:
            panel(u,low+.077,.24,sw-.07,.24,.26,clay)
            for t in (-.29,.06,.33):
                orb(pt(u+sw*t,low+.24,.29),(.25,.18,.24),rose if t else 0x498c41,6,3,.26)
    if shade:
        n=int(w/.54)
        for i in range(n):
            l,r=w*(i/n-.5),w*((i+1)/n-.5)
            c=coat if i%2==0 else ivory
            mesh([pt(l,h-.5,.06),pt(r,h-.5,.06),pt(r,h-.96,1),pt(l,h-.96,1)],[(0,1,2,3)],c)
            panel((l+r)*.5,h-1.08,1,r-l,.25,.06,c)
        pipe(pt(-w/2,h-.97,.98),pt(w/2,h-.97,.98),.06,metal(brass))
    else:
        for s in two:
            panel(s*(w*.5-.23),h*.46,.1,.14,h*.84,.2,ivory)
            panel(s*(w*.5-.23),h*.76,.12,.26,.14,.28,metal(gold))
    panel(0,h-.23,.05,w+.04,.16,.21,metal(brass))


def villa(x,y,z,w,h,d,coat):
    # Pitched terracotta or glazed tile roof, ridge, chimney, shutters, striped awning.
    ridge=y+h+1.56
    for s in two:
        mesh([(x-w*.5-.4,y+h,z+s*(d*.5+.48)),(x+w*.5+.4,y+h,z+s*(d*.5+.48)),
              (x+w*.5+.4,ridge,z),(x-w*.5-.4,ridge,z)],[(0,1,2,3)],coat)
        mesh([(x+s*w*.5,y+h,z-d*.5),(x+s*w*.5,y+h,z+d*.5),(x+s*w*.5,ridge,z)],[(0,1,2)],ivory)
        for i in range(6):
            b=i/6
            pipe((x-w*.5-.4,y+h+1.56*b,z+s*(d*.5+.48)*(1-b)),
                 (x+w*.5+.4,y+h+1.56*b,z+s*(d*.5+.48)*(1-b)),.082,teal if coat==peacock else clay,n=6)
        block(x,y+h-.09,z+s*d*.5,w+.8,.24,.68,ivory)
        frontage(x,y,z+s*d*.5,w,h,0 if s>0 else 2,coat,s*z<0)
        frontage(x+s*w/2,y,z,d,h,-s,coat)
    block(x+2,ridge-.1,z-.82,.74,2,.82,paper)
    block(x+2,ridge+.94,z-.82,.94,.23,1,coat)
    pipe((x-w*.5-.48,ridge,z),(x+w*.5+.48,ridge,z),.18,metal(gold))

def specimen(x,z):
    # Visual helix of the quarantine bay. A dark backing and an opaque plinth
    # make the entire collision volume readable as cover.
    for y,r,h,c in [(0,1.21,.2,ink),(.2,1.16,.17,iron),(.37,1.14,.08,glow(0xffb12e)),
                    (.45,1.12,.16,peacock),(2.58,1.12,.18,ink),(2.76,1.16,.07,glow(0xa3ff74)),
                    (2.83,1.16,.1,iron)]:
        drum(x,y,z,r,h,c,n=12)
    for u in two:
        for d in two:
            block(x+u*.814,1.52,z+d*.814,.14,2.56,.14,metal(brass),cut=.028)
            for axis in range(2):
                def place(v,y,dist):
                    return V((x+v if axis else x+dist*u,y,z+dist*u if axis else z+v))
                if d==1:
                    block(*place(0,1.6,.874),1.51 if axis else .05,2.04,.05 if axis else 1.51,0x0a5153)
                    for j in range(12):
                        k=cos(j*.61)*.39
                        pipe(place(-k, .77+j*.148,.93),place(k,.77+j*.148,.93),.025,0x4fa488,n=4)
                        for sign in two:
                            pipe(place(k*sign,.77+j*.148,.94),place(cos((j+1)*.61)*.39*sign,.918+j*.148,.94),
                                 .042,glow(0x93ff6a if sign==1 else 0x36edd7),n=5)
                for j in range(5):
                    block(*place(.65*d,.77+j*.391,.92),.088,.19,.088,metal(sun))
    for d in two:
        block(x,2.95,z+.52*d,1.23,.15,.17,iron)
        pipe((x,2.93,z+.52*d),(x,3.56,z+.52*d),.13,ink)


def fittings():
    global district
    for i,(l,b,n,r,t,f,m,flag,color) in enumerate(port.boxes):
        if flag:continue
        x,y,z=(l+r)/2,(b+t)/2,(n+f)/2
        w,h,d=r-l,t-b,f-n
        district='Meridian' if abs(x)<14 and abs(z)<15 else (
            'Western' if x<0 else 'Eastern')+('North' if z<-12 else 'South' if z>12 else 'Pier')
        col=int(port.tints[color][1:],16)
        tag=port.tags.get(i)
        block(x,y,z,w,h,d,(col,'Structure'))
        if not tag:continue
        along=d>w
        def band(level,size,extra,coat):
            block(x,level,z,w+extra,size,d+extra,coat,cut=min(.092,extra*.45))
        if tag.startswith('step'):
            # 鼻沿用亮色，靠墙两侧的嵌条顺着踏步走。
            ax=tag[-1]=='x'
            u=1 if '-' in tag else -1
            for off,height,material in [(.198,t-.053,brass),(.098,t+.003,metal(gold))]:
                block(x+u*off*ax,height,z+u*off*(not ax),.116 if ax else w,.025,d if ax else .116,material)
            for s in two:
                block(x+s*(.5*w-.14)*(not ax),t+.008,z+s*(.5*d-.14)*ax,w if ax else .14,.012,.14 if ax else d,peacock)
            if h>.51:
                # Cheek plates and brass stringer. Each segment follows its own step.
                for s in two:
                    block(x+s*(.5*w+.01)*(not ax),t-.31,z+s*(.5*d+.01)*ax,
                          w-.006 if ax else .045,.33,.045 if ax else d-.006,peacock)
            if h>.82:
                block(x,b+.19,z,w+.036,.3,d+.036,peacock)
        elif tag in ('viaduct','walk','gallery','balcony','terrace','market','arcade'):
            # 偏移避免相邻桥面叠在一起。跨水段增加钢桁架与梁底照明。
            for s in two:
                if w>=d or min(w,d)>=4:
                    block(x,b+.14,z+s*d*.5,w-.045,.19,.12,peacock)
                    block(x,b+.29,z+s*d*.5,w-.045,.05,.13,metal(gold))
                    block(x,t+.008,z+s*(d*.5-.21),w-.06,.01,.115,lapis)
                if d>w or min(w,d)>=4:
                    block(x+s*w*.5,b+.14,z,.12,.19,d-.045,peacock)
                    block(x+s*w*.5,b+.29,z,.13,.05,d-.045,metal(gold))
                    block(x+s*(w*.5-.21),t+.009,z,.115,.01,d-.06,lapis)
                if tag in ('balcony','walk'):
                    for i in (.15,.85):
                        anchor=V((l+w*i if w>=d else x+s*w*.36,b,z+s*d*.36 if w>=d else n+d*i))
                        toward=V((.63 if i<.5 else -.63,0,0)) if w>=d else V((0,0,.63 if i<.5 else -.63))
                        pipe(anchor,anchor+toward-Y*.4,.091,metal(brass),n=6)
                        pipe(anchor+toward-Y*.4,anchor+toward*2,.091,peacock,n=6)
                if tag=='viaduct':
                    for j in range(9):
                        pipe((l+j*w/9,b-.6*(j%2),z+s*1.7),(l+(j+1)*w/9,b-.6*((j+1)%2),z+s*1.7),.068,brass,n=5)
                    block(x,b-.63,z+s*1.7,w,.14,.17,ink)
                    block(x,b-.64,z+s*1.8,w*.82,.066,.026,glow(mint))
                if tag in ('gallery','terrace','arcade','market'):
                    block(x,b-.03,z+s*d*.23,w*.73,.066,.18,metal(brass))
                    block(x,b-.065,z+s*d*.23,w*.68,.016,.12,glow(0xffe9a8))
        elif tag in ('post','column'):
            for lvl,height,extra,c in [(b+.16,.3,.22,biscuit),(b+.4,.13,.13,peacock),
                                       (b+.5,.074,.12,metal(gold)),(t-.38,.34,.14,peacock),
                                       (t-.51,.074,.14,metal(gold)),(t-.09,.18,.32,ivory)]:
                band(lvl,height,extra,c)
            for s in two:
                block(x,y,z+s*d*.5,w*.42,h-1.05,.024,teal if tag=='column' else biscuit)
                block(x+s*w*.5,y,z,.024,h-1.05,d*.42,teal if tag=='column' else biscuit)
                if tag=='column':
                    star((x,y,z+s*(d*.5+.026)),(0,0,s),.34,metal(sun),4)
                    star((x+s*(w*.5+.026),y,z),(s,0,0),.34,metal(sun),4)
        elif tag in ('rail','edge','sluice','stone'):
            band(t-.076,.17,.078,ivory)
            band(b+.11,.21,.042,peacock)
            if tag=='edge':
                count=round(max(w,d)/6)
                for j in range(count):
                    at=(j+.5)/count-.5
                    px,pz=x+(0 if along else w*at),z+(d*at if along else 0)
                    block(px,.65,pz,.79,1.3,.79,ivory,cut=.08)
                    block(px,1.31,pz,.88,.11,.88,peacock)
                    if j%3==1:
                        drum(px,1.36,pz,.117,2,metal(brass),n=6)
                        lamp(px,3.58,pz,.96)
            if tag=='rail':
                for s in two:
                    star((x if not along else x+s*(w/2+.022),y,z if along else z+s*(d/2+.022)),
                         (s,0,0) if along else (0,0,s),.22,metal(sun))
        elif tag=='pod':
            specimen(x,z)
        elif tag=='mast':
            band(b+.22,.44,.17,metal(brass))
            band(b+.54,.16,.085,teal)
            band(t-.25,.36,.073,metal(gold))
            orb((x,t+.12,z),.19,metal(sun))
        elif tag=='quay':
            for s in two:
                block(x,t+.01,z+2.4*s,w-.04,.022,.18,metal(brass))
                for a in two:
                    drum(x+a*2.74,-.29,z+s*2.4,.16,.82,wood,n=8)
                    drum(x+a*2.74,.4,z+s*2.4,.17,.09,ivory,n=8)
        elif tag=='tree':
            tree(x,b,z,z*x<0)
        elif tag=='planter':
            band(t-.11,.235,.1,ivory)
            band(t-.3,.083,.072,teal)
            band(b+.085,.16,.064,brass)
            block(x,t+.008,z,w-.34,.02,d-.34,wood)
            for s in (-.29,0,.29):
                flowers(x+w*s,t,z+s*d,.86,s>0)
        elif tag=='villa':
            villa(x,b,z,w,h,d,peacock if x*z>0 else ruby)
        elif tag in ('shop','cafe','drum','engine','mount','kiosk','shutter','gear'):
            band(b+.18,.36,.08,ink)
            band(t-.14,.24,.14,metal(brass))
            band(t-.41,.14,.09,ivory)
            for s in two:
                if tag in ('cafe','shop'):
                    frontage(x,b,z+s*d*.5,w,h,0 if s>0 else 2,ruby if z<0 else teal,True)
                    frontage(x+s*w*.5,b,z,d,h,-s,peacock)
                elif tag in ('mount','drum','engine'):
                    for a in two:
                        block(x+s*(w*.5-.26),y,z+a*(d*.5-.26),.59,h,.59,ivory,cut=.12)
                    for axis in (0,1):
                        unit=V((1,0,0)) if axis else V((0,0,1))
                        p=V((x,y,z))+unit*((w if axis else d)/2+.068)*s
                        if not axis and tag in ('engine','mount'): continue
                        pipe(p,p+unit*s*.06,.97,metal(gold),n=20)
                        pipe(p+unit*s*.06,p+unit*s*.1,.84,ink,n=20)
                        star(p+unit*s*.12,unit*s,.76,glow(sun if x<0 else mint))
                    if tag=='mount':
                        for j in (-1.62,1.62):
                            block(x+j,y,z+s*(d*.5+.02),.31,h-.77,.2,lapis)
                            block(x+s*(w*.5+.02),y,z+j,.2,h-.77,.31,lapis)
                elif tag=='kiosk':
                    frontage(x+s*w*.5,b,z,d,h,-s,teal)
                else:
                    block(x+s*w/2,y,z,.1,h*.64,d*.84,ink)
                    for j in range(8):
                        block(x+s*(w/2+.06),b+h*(.22+.079*j),z,.06,.083,d*.79,iron)
                    if tag=='gear':frontage(x,b,z+s*d*.5,w,h,0 if s>0 else 2,teal)
        elif tag in ('case','cart','pump','bulkhead','orrery'):
            band(b+.062,.12,.07,ink)
            band(t-.057,.128,.068,metal(gold))
            for s in two:
                for q in two:
                    block(x+s*(w/2-.063),y,z+q*(d/2-.063),.18,h,.18,iron)
                if h>.55:
                    for axis in range(2):
                        a=w if axis else d
                        def plate(v,lift,pad,sw,sh,c):
                            block(x+v if axis else x+s*(w/2+pad),y+lift,z+s*(d/2+pad) if axis else z+v,
                                  sw if axis else .035,sh,.035 if axis else sw,c)
                        plate(0,0,.014,a*.74,h*.64,ink)
                        plate(0,0,.036,a*.68,h*.54,peacock if tag=='pump' else iron)
                        for j in (-1,1):
                            plate(j*a*.25,0,.055,.079,h*.44,metal(gold))
                        plate(0,h*.12,.071,a*.28,.06,glow(mint if tag=='pump' else sun))
                        for j in range(3):plate(0,-h*.17+j*.058,.068,a*.23,.034,ink)
        elif tag=='lens':
            for s in two:
                for j in (-.72,0,.72):
                    block(x+s*w*.5,y,z+j,.05,h-.22,.21,glow(mint))
                    block(x+j,y,z+s*d*.5,.21,h-.22,.05,glow(mint))

def awning(s,d):
    # Four corner tension points, alternating dyed canvas and a scalloped valance.
    x,z=10*s,26.4*d
    def pt(i,j):
        u,v=i/7-1,j/5-1
        y=7.67+.39*(u*u+v*v)+.37*u*v*s*d
        return V((x+u*2.91,y,z+v*2.74))
    for i in range(14):
        c=(peacock if d<0 else ruby) if i%4<2 else ivory
        for j in range(10):
            mesh([pt(i,j),pt(i+1,j),pt(i+1,j+1),pt(i,j+1)],[(0,1,2,3)],c)
        for j in (0,10):
            a,b=pt(i,j),pt(i+1,j)
            mesh([a,b,b-Y*.24,(a+b)*.5-Y*.38,a-Y*.24],[(0,1,2,3,4)],c)
            pipe(a,b,.05,metal(gold),n=5)
    for i in (0,14):
        curve([pt(i,j) for j in range(11)],.068,metal(brass))
        for j in (0,10):
            a=pt(i,j)
            pipe(a,a+Y*(8.52-a.y),.062,metal(gold))
    lamp(x,7.12,z,.85)
    pipe((x,7.34,z),(x,7.71,z),.041,metal(gold))


def avenue():
    global district
    district='Promenade'
    for s in two:
        # Compass mosaics in the arrivals plazas.
        for x,z,r,base in [(0,s*23,3.6,0),(0,s*30,1.7,0),(s*30,-8.8,2.36,4),
                           (s*30,8.8,2.36,4),(s*8.5,0,2,4),(0,s*8.5,2,4)]:
            drum(x,base+.004,z,r,.009,peacock,n=40)
            for frac,c in [(.97,gold),(.86,ivory),(.64,brass)]:
                hoop((x,base+.022,z),Y,r*frac,.036,c,n=40,k=4)
            for i in range(16):
                a=i*pi/8
                e=V((cos(a),0,sin(a)))
                side=Y.cross(e)
                p=V((x,base+.026,z))
                peak=p+e*r*(.84 if i%2==0 else .55)
                for q in two:
                    mesh([p,p+r*.128*(e+q*side),peak],[(0,1,2)],(sun if q<0 else brass) if i%2==0 else (paper if q<0 else teal))
            drum(x,base+.033,z,r*.096,.016,sun,n=16)
        for d in two:
            awning(s,d)
            # Pavement inlay, path threads and curved suspension above the canals.
            for x in (2.45*s,13.78*s,20.25*s,38.54*s):
                length=35 if abs(x)>3 else 17
                block(x,.007,d*(35-length/2),.19,.012,length-.04,peacock)
                block(x+s*.18,.008,d*(35-length/2),.068,.012,length-.04,brass)
            for i in range(7):
                pos=9.2+i*.91
                for off in two:
                    block(off*.32,.012,d*pos,.78,.02,.132,teal,off*d*.51)
            # High bunting beyond the jump arc. Mooring masts stay at the parapet edge.
            for x in (4.5,13.5):
                drum(x*s,0,35.63*d,.085,6.67,metal(brass),n=8)
                orb((x*s,6.78,35.63*d),.16,sun)
            def point(v):
                return V((s*(4.5+9*v),6.6-4*v*(1-v),d*35.62))
            curve([point(i/12) for i in range(13)],.024,wood,4)
            for i in range(12):
                p,q=point((i+.14)/12),point((i+.86)/12)
                mesh([p,q,p.lerp(q,.5)+V((.12,-.86,-.19))],[(0,1,2)],(ruby,teal,ivory,gold)[i%4])
            for x in (13.71,20.28):
                for z in (8,18,29):
                    drum(s*x,0,d*z,.15,3.4,peacock,n=8)
                    lamp(s*x,3.68,d*z,.97)
                    drum(s*x,0,d*z,.28,.36,metal(brass),.2,8)
            for i in range(9):
                x=15.8 if s>0 else 16.8
                z=6+i*1.48
                block(x*s,-.235,d*z,1.5,.016,.34,lapis)
    for radius in (3.9,5.17):
        hoop((0,.012,0),Y,radius,.046,brass)
    for i in range(24):
        a=tau*i/24
        block(4.48*cos(a),.012,4.48*sin(a),.86,.02,.19,lapis,a)


def skyline():
    global district
    district='Sea'
    # A broken coastline leaves stretches of unobstructed sea between islands.
    for x,z,s in [(-63,-49,11),(-22,-83,16),(68,-44,23),(77,34,12),(-52,58,18),(-86,7,12),(22,75,12)]:
        for j in range(3):
            orb((x+(j-1)*s*.63,-4,z), (s*.93,s*(.21+.16*j),s*.86),0x466673,12,6,.15)
            orb((x+(j-1)*s*.63,-3.9,z), (s*.89,s*(.25+.16*j),s*.84),0x346f65,12,6,.15)
        for i in range(9):
            q=x+rng.uniform(-s,s)
            f=z+rng.uniform(-s*.7,s*.7)
            height=rng.uniform(.25,.91)*s
            drum(q,-5.2,f,s*.54,height,0x746081 if i%2 else 0x655b76,s*.23,n=7)
            drum(q,height-5.2,f,s*.26,.86,0x428276,s*.19,n=7)
            if i%4==0:
                drum(q,height-4.5,f,.76,s*.31,ivory,.62,n=8)
                drum(q,height-4.5+s*.31,f,.97,1.84,ruby,.04,n=8)
                for v in range(3):
                    a=tau*v/3
                    p=V((q,height-5.12+s*.31,f-(1 if f>0 else -1)))
                    d=V((cos(a),sin(a),0))
                    side=V((-sin(a),cos(a),0))
                    mesh([p,p+d*3,p+d*2.72+side*.64,p+side*.23+d*.77],[(0,1,2,3)],ivory)
        for i in range(10):
            q=x+rng.uniform(-s,s)
            f=z+rng.uniform(-s*.7,s*.7)
            h=rng.uniform(3,8)
            block(q,-4+h*.5,f,3.86,h,4.4,paper)
            drum(q,h-4,f,2.88,2,ruby if i%2 else lapis,.08,n=4)
    for i in range(36):
        a=tau*i/36
        d=rng.uniform(108,127)
        r=rng.uniform(12,25)
        orb((d*cos(a),-5,d*sin(a)),(r,rng.uniform(4,15),r),0x45648c,10,5,.31)
    for x,z,yaw in [(12,49,.35),(-52,-17,1.3),(-28,-51,.17),(55,9,1.94)]:
        def at(t,h,s=0):
            return V((x+t*cos(yaw)-s*sin(yaw),h-5,z+t*sin(yaw)+s*cos(yaw)))
        for s in two:
            mesh([at(-6,2),at(-4.1,1.4,s*1.63),at(3.2,1.4,s*1.56),at(6.3,2.23),at(3.7,-.43),at(-4.2,-.43)],
                 [(0,1,5),(1,2,4,5),(2,3,4)],wood)
            pipe(at(-4.1,1.37,s*1.68),at(3.2,1.37,s*1.68),.16,gold)
        for u,h in [(-1.6,14),(2.35,10)]:
            pipe(at(u,.7),at(u,h),.136,wood)
            for s in range(4):
                def sail(j,f):
                    d=j/4
                    return at(u-f*3.75*(1-d*.94)-.23,2.23+(h-2.38)*d,sin(f*pi)*.76*(1-d))
                for k in range(4):
                    mesh([sail(s,k/4),sail(s,(k+1)/4),sail(s+1,(k+1)/4),sail(s+1,k/4)],[(0,1,2,3)],
                         ivory if s!=2 else teal)
            mesh([at(u,h),at(u+2,h-.3),at(u,h-.69)],[(0,1,2)],ruby)


def save():
    bpy.context.scene.unit_settings.system='METRIC'
    materials={}
    collections={}
    for (name,style),(vertices,faces,colors) in layers.items():
        if name not in collections:
            group=bpy.data.collections.new(name)
            bpy.context.scene.collection.children.link(group)
            collections[name]=group
        if style not in materials:
            mat=bpy.data.materials.new(style)
            mat.use_nodes=True
            mat.use_backface_culling=False
            nodes=mat.node_tree.nodes
            attr=nodes.new('ShaderNodeVertexColor')
            attr.layer_name='Color'
            bsdf=nodes.get('Principled BSDF')
            mat.node_tree.links.new(attr.outputs[0],bsdf.inputs['Base Color'])
            bsdf.inputs['Metallic'].default_value=.38 if style=='Brass' else .045
            bsdf.inputs['Roughness'].default_value=.36 if style=='Brass' else .77
            if style=='Glow':
                mat.node_tree.links.new(attr.outputs[0],bsdf.inputs['Emission Color'])
                bsdf.inputs['Emission Strength'].default_value=1.35
            materials[style]=mat
        key=name+'_'+style
        geo=bpy.data.meshes.new(key)
        geo.from_pydata(vertices,[],faces)
        geo.validate()
        geo.update()
        attr=geo.color_attributes.new('Color','BYTE_COLOR','POINT')
        attr.data.foreach_set('color',np.asarray(colors,dtype=np.float32).ravel())
        obj=bpy.data.objects.new(key,geo)
        collections[name].objects.link(obj)
        obj.data.materials.append(materials[style])
        obj.select_set(style!='Structure')
    bpy.ops.export_scene.gltf(filepath=str(ROOT/'client/public/assets/forge/tideport.glb'),
                              export_format='GLB', use_selection=True, export_animations=False,
                              # All faces are intentionally flat. GLTFLoader reconstructs their
                              # normals from derivatives rather than expanding every hard edge.
                              export_vertex_color='ACTIVE', export_yup=True, export_texcoords=False, export_normals=False)
    # View cameras are provided in the editable project but omitted from the WebGL bundle.
    for i,(p,target) in enumerate([((13,30,53),(0,0,9)),((3,32,2),(0,0,7)),((25,-16,10),(0,0,8))]):
        bpy.ops.object.camera_add(location=p)
        cam=bpy.context.object
        cam.data.lens=26
        cam.rotation_euler=(V(target)-V(p)).to_track_quat('-Z','Y').to_euler()
        if i==0:bpy.context.scene.camera=cam
    bpy.ops.object.light_add(type='SUN',location=(-20,25,36))
    bpy.context.object.data.energy=3.2
    bpy.context.object.rotation_euler=(.6,-.59,.1)
    bpy.context.scene.world=bpy.data.worlds.new('Marine')
    bpy.context.scene.world.color=(.44,.59,.79)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                area.spaces.active.region_3d.view_distance=78
                area.spaces.active.shading.color_type='VERTEX'
                area.spaces.active.overlay.show_overlays=False
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'art/blender/tideport.blend'),compress=True)
    print('Tideport', len(layers),'parts,', sum(len(v) for v,f,c in layers.values()),'verts')


meridian()
stations()
fittings()
avenue()
skyline()
save()
