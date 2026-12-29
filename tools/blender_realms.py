"""Run with Blender --background --python tools/blender_realms.py."""
from math import pi,sin,cos
from pathlib import Path
import bpy,json,random
from mathutils import Vector
from collections import defaultdict
from functools import lru_cache
import numpy as np
root=Path(__file__).resolve().parents[1]
# Only these eight maps use the Blender inlay atlas. Infection scenery is drawn in the client.
INLAY_MAPS = ['solstice','warehouse','lab','dock','greenhouse','crown','astral','forge']
bpy.context.preferences.filepaths.save_version=0
gold=0xffb535; pearl=0xffe4ac; brass=0xa05b23; midnight=0x192036
red=0xb31e24; cyan=0x44ffde; rose=0xff7aac; coal=0x332333
@lru_cache(None)
def rgb(c):return [((c>>i&255)/255)**2.2 for i in (16,8,0)]+[1.]
def part(points,indices,c,layer='Detail'):
    vs,fs,cs=layers[layer]
    offset=len(vs)
    vs.extend((x,-z,y) for x,y,z in points)
    fs.extend(tuple(offset+i for i in f) for f in indices)
    cs.extend([rgb(c)]*(len(vs)-offset))

def box(x,y,z,w,h,d,c,layer='Detail',angle=0):
    part([(x+u*cos(angle)-v*sin(angle),y+t,z+v*cos(angle)+u*sin(angle))
          for t in (-h/2,h/2) for u,v in ((-w/2,-d/2),(-w/2,d/2),(w/2,d/2),(w/2,-d/2))],
          [(0,3,2,1),(4,5,6,7)]+[(i,(i+1)%4,4+(i+1)%4,4+i) for i in range(4)],c,layer)
def rod(a,b,r,c,end=None,N=6,layer='Detail'):
    a,b=Vector(a),Vector(b)
    axis=(b-a).normalized()
    u=axis.orthogonal().normalized()
    v=axis.cross(u)
    q=[u*cos(i*2*pi/N)+v*sin(i*2*pi/N) for i in range(N)]
    part([p+off*s for p,s in [(a,r),(b,r if end is None else end)] for off in q],
         [tuple(reversed(range(N))),tuple(range(N,2*N))]+[(i,(i+1)%N,N+(i+1)%N,N+i) for i in range(N)],c,layer)
def halo(x,y,z,r,width,c,tilt=0,roll=0,layer='Detail',n=48):
    pts=[]
    for i in range(n):
        a=i*2*pi/n
        for j in range(5):
            b=j*2*pi/5
            R=r+cos(b)*width
            X=R*cos(a);Y=R*sin(a)*sin(tilt)+width*sin(b)*cos(tilt)
            Z=R*sin(a)*cos(tilt)-width*sin(b)*sin(tilt)
            pts.append((x+X*cos(roll)-Y*sin(roll),y+Y*cos(roll)+X*sin(roll),z+Z))
    part(pts,[(5*i+j,5*i+(j+1)%5,5*((i+1)%n)+(j+1)%5,5*((i+1)%n)+j) for i in range(n) for j in range(5)],c,layer)
def star(x,y,z,r,count,metal,vertical=False):
    def at(a,l):
        s=l*sin(a)
        return x+l*cos(a),y+(s if vertical else 0),z+(0 if vertical else s)
    for i in range(count):
        a=2*pi*i/count
        point=at(a,r*(1 if i%2 else .75))
        p,q=at(a+.16,r*.36),at(a-.16,r*.36)
        part([(x,y,z),q,point,p,at(a,r*.54)],[(0,1,2),(0,2,3)],metal if i%2 else pearl,'Light')
    for rr in [.27,.79,.96]:halo(x,y,z,r*rr,.013*r,metal,pi/2 if vertical else 0,layer='Light')
def pier(x,y,z,h,r,base,trim):
    rod((x,y,z),(x,y+h,z),r,base,r*.83,12)
    for p,width,thick,c in [(0,1.35,.27,trim),(.34,1.12,.12,brass),(.55,1.2,.07,trim),(h-.68,1,.08,trim),(h-.46,1.2,.22,trim),(h-.21,1.36,.21,base)]:
        rod((x,y+p,z),(x,y+p+thick,z),r*width,c,N=12)
    for j in range(8):
        a=j*pi/4
        rod((x+r*cos(a),y+.5,z+r*sin(a)),(x+.85*r*cos(a),y+h-.6,z+.85*r*sin(a)),r*.06,trim,N=4)
def lantern(x,y,z,light):
    rod((x,y-.43,z),(x,y+.43,z),.23,light,N=8,layer='Light')
    for s in [-1,1]:
        rod((x,y+s*.38,z),(x,y+s*.64,z),.39,gold,.07,8)
        rod((x,y+s*.62,z),(x,y+s*.84,z),.095,red,.035)
    for i in range(4):
        a=i*pi/2
        rod((x+.234*cos(a),y-.4,z+.234*sin(a)),(x+.234*cos(a),y+.4,z+.234*sin(a)),.025,brass)
def roof(x,y,z,w):
    # Curved tile courses, gilded corner ridges and rolled eaves.
    for a in range(4):
        def pt(u,v):
            h=y+w*(.61*(1-v)**2+.17*(u*v)**4)
            return x+w*v*(cos(a*pi/2)-u*sin(a*pi/2)),h,z+w*v*(sin(a*pi/2)+u*cos(a*pi/2))
        for j in range(-9,9):
            u=j/9
            for k in range(5):
                v=k/5
                part([pt(u,v),pt(u+1/9,v),pt(u+1/9,v+.2),pt(u,v+.2)],[(0,1,2,3)],brass if k<4 else gold)
                rod(pt(u,v),pt(u,v+.2),.061 if j!=-9 else .128,gold,N=4)
            rod(pt(u,1),pt(u+1/9,1),.14,red)
        lantern(*pt(.92,1),0xffc047)
def flower(x,y,z,r,c):
    for k in range(2):
        for i in range(9):
            a=(i+.5*k)*2*pi/9
            p=Vector((x,y,z));d=Vector((cos(a),.28+k*.54,sin(a)))*r
            w=Vector((-sin(a),0,cos(a)))*r*.28
            mid=p+d*.56
            part([p,mid+w,p+d*(1-.26*k),mid-w,mid+Vector((0,.18*r,0))],
            [(0,1,4),(1,2,4),(2,3,4),(3,0,4)],c if i%2 else (0xffbbdc if c==rose else 0x70dda0))
    rod((x,y,z),(x,y+r*.65,z),r*.22,0xffca41,.03,9,'Light')
def arch(x,z,w,base,h,c,along=False):
    def pt(t):
        u=w*cos(t)
        return (x if along else x+u,base+h*sin(t),z+u if along else z)
    for i in range(12):
        rod(pt(i*pi/12),pt((i+1)*pi/12),.19,c,N=6)
def motif(x,y,z,w,h,axis=0):
    u=Vector((w/2,0,0)) if axis!=1 else Vector((0,0,w/2))
    v=Vector((0,h/2,0)) if axis!=2 else Vector((0,0,h/2))
    p=Vector((x,y,z))
    corners=[p-u-v,p+u-v,p+u+v,p-u+v]
    part(corners,[(0,1,2,3)],0xffffff,'Inlay')
    for i,q in enumerate(corners):
        r=min(w,h)*(.012 if axis==2 else .029)
        rod(q,corners[i-1],min(.082,r),gold,N=5)
        if axis!=2:
            rod(q-v*.039,q+v*.039,r*1.63,brass,.005,5)
            rod(q-v*.039,q-v*.098,r*1.63,gold,.005,5)

def detail():
    a,b=limits
    trim=cyan if key=='lab' else gold
    glow={'lab':cyan,'greenhouse':0xdfffc5,'astral':0xcf84ff,'forge':0xff680e}.get(key,0xffce76)
    stone={'forge':coal,'astral':0x33295e,'warehouse':0x44283a,'dock':0x38212b,'lab':0x263e5c,'solstice':red,'greenhouse':0x226363}.get(key,pearl)
    for l,y,n,r,t,f,m,flag,tint in data['boxes']:
        w,h,d=r-l,t-y,f-n
        if flag==2:continue
        x,z=(l+r)*.5,(n+f)*.5
        shade=data['tints'][tint] if tint else ''
        box(x,(y+t)*.5,z,w,h,d,int(shade[1:],16) if shade else 0x80665a,'Structure')
        if h<.6 and t>1.5 and t<7 and max(w,d)>4:
            for s in [-1,1]:
                for gap,col in [(.11,trim),(.23,stone)]:
                    if w>d:box(x,t+.014,z+s*(d/2-gap),w,.019,.074,col)
                    else:box(x+s*(w/2-gap),t+.014,z,.074,.019,d,col)
            if min(w,d)>2:
                size=min(w,d)*.76
                motif(x,t+.034,z,size,size,2)
                for i in [-1,1]:
                    if w>d:motif(x+i*w*.37,t+.032,z,size*.43,size*.43,2)
                    else:motif(x,t+.032,z+i*d*.37,size*.43,size*.43,2)
            if key=='solstice':
                box(x,t+.01,z,w*.55 if d>w else w,.012,d if d>w else d*.55,0x9d1a28)
        if key=='crown' and h==9:
            pier(x,0,z,9.65,1.21,pearl,gold)
            for s in [-1,1]:
                box(x,5.47,z+s*1.14,1.39,6.54,.13,0x15234a)
                motif(x,5.9,z+s*1.24,1.32,1.65)
                for offset in [-.64,.64]:
                    box(x+offset,5.47,z+s*1.23,.063,6.54,.07,gold)
                    rod((x+offset,2.2,z+s*1.23),(x,1.67,z+s*1.23),.058,gold)
                for i in range(3):
                    box(x,2.57+i*.145,z+s*1.23,1.36,.074,.056,gold)
            for i in range(8):
                a0=i*pi/4
                px,pz=x+cos(a0)*1.12,z+sin(a0)*1.12
                rod((px,8.93,pz),(x+cos(a0)*1.62,9.9,z+sin(a0)*1.62),.24,gold,.014)
                rod((px,8.93,pz),(px,8.17,pz),.224,brass,.008)
            if z<12:
                arch(x,z+3,3,7.2,2.2,brass,True)
                arch(x,z+3,3,7.5,2.2,gold,True)
                lantern(x,8.26,z+3,glow)
        if h>1 and h<8 and max(w,d)<15 and min(w,d)>.54 and y==0:
            for g in [.16,h-.15]:
                box(x,g,z,w+.04,.083,d+.04,trim)
            for s in (-1,1):
                for q in (-1,1):
                    box(x+s*w/2,h*.5,z+q*d/2,.097,h,.097,brass)
            if max(d,w)>1.4:
                for s in (-1,1):
                    size=min(h*.78,max(w,d)*.73)
                    if w>=d:motif(x,h*.51,z+s*(d/2+.036),size,size)
                    else:motif(x+s*(w/2+.036),h*.51,z,size,size,1)
    star(0,.035,0,4.28,20,trim)
    if key in ('astral','forge','crown'):
        base={'astral':0x221341,'forge':0x501327,'crown':0x1c2a50}[key]
        for s in (-1,1):
            for x in (-21,0,21):
                box(x,.008,s*17.6,3.74,.012,26.9,base)
                for t in [-1,1]:
                    for o in [1.52,1.73]:
                        box(x+o*t,.019,s*17.6,.055,.008,26.9,gold)
                for k in range(4):
                    star(x,.028,s*(6+k*7),1.16,8,gold)
            for j in range(-3,4):
                z=j*b/3.55
                box(s*(a-.021),2.45,z,.044,4.86,.33,base)
                for t in [-1,1]:
                    box(s*(a-.047),2.45,z+t*.19,.071,4.84,.053,gold)
                if j<3:
                    for t in [.35,.54,4.55,4.79]:
                        box(s*(a-.023),t,z+b/7.1,.062,.083,b/3.55,trim)
                    arch(s*(a-.09),z+b/7.1,b/7.1-.34,.59,3.46,brass,True)
                    motif(s*(a-.075),2.11,z+b/7.1,2.15,2.27,1)
    if key=='solstice':
        motif(0,4.06,0,3.88,3.88,2)
        for s in [-1,1]:
            for d in [-1,1]:
                motif(s*19,7,d*2.25,2,3)
                motif(s*20,6,d*5.37,.65,3)
    if key in ('astral','forge','crown','solstice'):
        for s in [-1,1]:
            for i in range(-4,5):
                x=i*7.4;z=s*(b+10+random.random()*4)
                H=random.uniform(11,21)
                box(x,H*.5,z,6.7,H,6,stone)
                for level in [6,9,H-.5]:
                    box(x,level,z,7,.25,6.25,trim)
                    for q in [-1,0,1]:
                        box(x+q*1.75,level-1.4,z-s*3.04,.78,1.78,.15,glow,'Light')
                rod((x,H,z),(x,H+5,z),4.8,midnight,.14,8)
                rod((x,H+4.6,z),(x,H+7,z),.32,gold,.03,6)
                if i%2==0:
                    for d in [-1,1]:
                        x2=d*(a+7);z2=i*7
                        box(x2,H*.5,z2,7,H,9,stone)
                        rod((x2,H,z2),(x2,H+6,z2),6.68,brass,.4,8)
                        motif(x2-d*3.54,H*.55,z2,5.8,7,1)
                        for j in range(5):
                            box(x2-d*3.54,H-2,z2-3+j*1.5,.16,2,.78,glow,'Light')
    for side in [-1,1]:
        for i in range(-3,4):
            z=i*b/3.55
            x=side*(a+1.9 if not data['env']['indoor'] else a-.35)
            h=11.8 if data['env']['indoor'] else 10.3+1.3*(i%2)
            pier(x,0,z,h,.63,stone,trim)
            if i!=3:
                arch(x,z+b/7.1,b/7.1,6.7,3.8,trim,True)
            if not data['env']['indoor']:
                rod((x,h,z),(x,h+3.6,z),1.4,trim,.01,8)
            lantern(x-side*.72,5,z,glow)
        for i in range(-3,4):
            z=side*(b+2 if not data['env']['indoor'] else b-.57)
            x=i*a/3.55
            pier(x,0,z,11.5,.51,stone,trim)
            if i<3:arch(x+a/7.1,z,a/7.1,6.2,4.5,trim)
            if key in ('warehouse','astral','crown','forge'):
                box(x,7,z-side*.67,2.1,6,.05,0x103fc3 if side>0 else red)
                motif(x,7,z-side*.74,2.04,3.34)
                for j in [-1,1]:box(x+j,7,z-side*.79,.063,6,.075,gold)
        if key in ('crown','forge','astral'):
            box(0,3.34,24*side,13,.16,1.5,trim)
            for s in [-1,1]:
                pier(5.95*s,0,side*24,7,.41,stone,gold)
                lantern(5.95*s,7.53,side*24,glow)
            arch(0,24*side,5.95,6.8,2.8,gold)
        if key=='solstice':
            for x,y,z,w in [(19*side,9.43,0,4.3),(0,6.5,30*side,8.4)]:
                for j in range(2):roof(x,y+2*j,z,w*(1-.33*j))
            for s in [-1,1]:
                for i in range(5):
                    x,z=side*(4+i*2.35),s*1.9
                    flower(x,4.95,z,.41,gold)
                    if i<4:
                        for j in range(2):
                            halo(x+side*(.58+1.17*j),4.36,z,.29,.04,gold,pi/2,n=16)
                for i in range(3):
                    x=side*(10+5*i);z=s*22
                    for j in range(22):
                        ang=random.random()*6.28
                        flower(x+2.6*cos(ang),5.6+random.random()*2.2,z+2.6*sin(ang),.67,rose)
        elif key=='warehouse':
            for j in range(-2,3):
                arch(0,j*6,22.5,6.7,6,gold)
            for i in range(12):
                ang=i*pi/6
                rod((side*9,12.9,0),(9*side+2.6*cos(ang),8,2.6*sin(ang)),.046,gold)
                lantern(side*9+1.45*cos(ang),7.3,1.45*sin(ang),glow)
            halo(9*side,7.1,0,1.5,.122,gold)
        elif key=='lab':
            for s in [-1,1]:
                x,z=6*s,side*5
                for sgn in [-1,1]:
                    motif(x,4,z+sgn*2.108,1.68,3.32)
                for i in range(6):
                    halo(x,1.1+1.43*i,z,2.12,.065,glow,layer='Light')
                for i in range(8):
                    an=i*pi/4
                    rod((x+2.1*cos(an),8.46,z+2.1*sin(an)),(x+3.64*cos(an),12.8,z+3.64*sin(an)),.19,stone)
            for r in [4,5,9,11]:halo(0,11+side*.2,0,r,.11,cyan,layer='Light')
        elif key=='greenhouse':
            for i in range(22):
                x=-22+i*2
                z=side*(b+.69)
                flower(x,1.3,z,1.73,0x0f8268)
                flower(x,2,z,1.12,rose)
            for s in [-1,1]:
                for j in range(4):
                    flower(4*s,3.6+j*.3,6*side,2.8-j*.28,rose if j>1 else 0x18a081)
        elif key=='dock':
            for i in range(-5,6):
                x=i*4.9
                box(x,3,side*26,4.7,8,5,stone)
                rod((x,6.8,side*26),(x,10+i%2,side*26),4.1,midnight,.28,4)
                for j in range(3):
                    for h in [2.5,5.4]:box(x+j*1.25-1.25,h,side*23.44,.71,1.2,.2,glow,'Light')
            for i in range(-6,7):
                x=i*.63
                rod((x,5.7,side*10.1),(x*.62,12.3,side*7),.037,brass,N=4)
            for s in [-1,1]:
                for j in range(9):
                    halo(5*s,2.78,side*(j*1.55+.64),.185,.042,gold,0,pi/2,n=16)
            motif(0,9,side*8.02,2.57,2.57)
    if key=='solstice':
        star(0,9,.12,3.7,24,gold,True)
        halo(0,9,0,3.72,.15,brass,pi/2)
    if key in ('crown','astral','forge'):
        for i in range(4):
            halo(0,10,0,3+i*.44,.114,trim,.62+i*.29,i*pi/4)
        if key=='crown':
            for i in range(14):
                an=i*pi/7
                rod((cos(an)*3,8.3,3*sin(an)),(cos(an)*4,12+i%2,4*sin(an)),.63,gold,.048,8)
            for h in [8.1,8.6,9.3]:halo(0,h,0,3.2,.18,gold)
            for i in range(-2,3):
                arch(0,i*6,8,8.85,4.1,gold)
        elif key=='forge':
            for s in [-1,1]:
                rod((0,6.5,0),(s*4,13,0),.36,coal)
                box(s*4,13,0,4.6,2.4,2,brass)
                box(s*4,13,0,4.8,.4,2.1,glow,'Light')
        else:
            for i in range(18):
                an=pi*i/9
                x,z=cos(an)*5,sin(an)*5
                rod((x,9,z),(x,11,z),.34,pearl,.01)
                rod((x,9,z),(x,8,z),.34,glow,.01,layer='Light')
        star(0,10,0,2.7,16,glow,True)
def save():
    bpy.context.preferences.filepaths.save_version=0
    for label,(vertices,faces,colors) in layers.items():
        mesh=bpy.data.meshes.new(label)
        mesh.from_pydata(vertices,[],faces)
        mesh.validate()
        mesh.update()
        attr=mesh.color_attributes.new('Color','FLOAT_COLOR','POINT')
        attr.data.foreach_set('color',np.asarray(colors,dtype=np.float32).ravel())
        obj=bpy.data.objects.new(label,mesh)
        bpy.context.collection.objects.link(obj)
        mat=bpy.data.materials.new(label)
        mat.use_nodes=True
        nodes=mat.node_tree.nodes
        vert=nodes.new('ShaderNodeVertexColor')
        vert.layer_name='Color'
        node=nodes.get('Principled BSDF')
        mat.node_tree.links.new(vert.outputs[0],node.inputs['Base Color'])
        node.inputs['Roughness'].default_value=.39
        if label=='Light':
            mat.node_tree.links.new(vert.outputs[0],node.inputs['Emission Color'])
            node.inputs['Emission Strength'].default_value=1.3
        if label=='Inlay':
            tile=INLAY_MAPS.index(key)
            uv=mesh.uv_layers.new(name='Crest')
            for face in mesh.polygons:
                for idx,(u,v) in zip(face.loop_indices,[(0,0),(1,0),(1,1),(0,1)]):
                    uv.data[idx].uv=((tile%4+.01+u*.98)/4,(1-tile//4+.01+v*.98)/2)
            tex=nodes.new('ShaderNodeTexImage')
            tex.image=bpy.data.images.load(str(root/'docs/turnarounds/ornaments.png'))
            tex.image.pack()
            mat.node_tree.links.new(tex.outputs[0],node.inputs['Base Color'])
            mat.node_tree.links.new(tex.outputs[0],node.inputs['Emission Color'])
            node.inputs['Emission Strength'].default_value=.26
        obj.data.materials.append(mat)
        obj.select_set(label!='Structure')
    bpy.ops.export_scene.gltf(filepath=str(root/f'client/public/assets/forge/{key}.glb'),export_format='GLB',use_selection=True,export_animations=False)
    bpy.ops.wm.save_as_mainfile(filepath=str(root/f'art/blender/{key}.blend'),compress=True)
for key in INLAY_MAPS:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    layers=defaultdict(lambda:([],[],[]))
    data=json.loads((root/f'shared/maps/{key}.json').read_text(encoding='utf8'))
    limits=[data['bounds']['max'][i]-1 for i in (0,2)]
    random.seed(42)
    detail()
    save()

