"""绯隼 / Crimson Falcon. Rebuild using Blender 4.3 in background mode.
Design coordinates follow the drawing (lateral, forward, row from the top).
The editable scene keeps individual parts. The game uses one batch with joint IDs,
ambient occlusion and separate roughness, metal and emission per surface.
"""
from math import pi, cos, sin, sqrt
from pathlib import Path
import sys
import bpy
import bmesh
from mathutils import Vector, bvhtree

ROOT = Path(__file__).resolve().parents[1]
S = 1.85 / 964
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
parts = []
palette = {}
groups = {}


def finish(name, color, roughness, metal, glow=0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    rgb = [((c / 255 + .055) / 1.055) ** 2.4 for c in bytes.fromhex(color)]
    mat.diffuse_color = (*rgb, 1)
    bsdf = mat.node_tree.nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value = (*rgb, 1)
    bsdf.inputs['Roughness'].default_value = roughness
    bsdf.inputs['Metallic'].default_value = metal
    if glow:
        bsdf.inputs['Emission Color'].default_value = (*rgb, 1)
        bsdf.inputs['Emission Strength'].default_value = glow
    palette[mat] = (roughness, metal, glow)
    return mat


pearl = finish('01 • Ivory enamel', 'fff0db', .27, .33)
silver = finish('02 • Titanium', 'b59d98', .36, .69)
gold = finish('03 • Champagne', 'ffb954', .26, .78)
pale = finish('04 • Gilt edge', 'ffe39b', .22, .67)
bronze = finish('05 • Burnished brass', '9b4a23', .38, .68)
red = finish('06 • Vermilion lacquer', 'ce1434', .26, .44)
ruby = finish('07 • Scarlet', 'ef3042', .26, .32)
wine = finish('08 • Garnet', '770f2c', .38, .43)
fabric = finish('09 • Mulberry silk', 'ad092c', .56, .025)
suit = finish('10 • Ballistic knit', '36314c', .62, .07)
panel = finish('11 • Graphite laminate', '4a415f', .44, .22)
black = finish('12 • Gasket', '141123', .49, .14)
iron = finish('13 • Gunmetal', '312739', .31, .51)
amber = finish('14 • Amber diode', 'ff4904', .26, .2, 2.3)
light = finish('15 • Sunfire', 'ffbf36', .22, .1, 3.3)
glass = finish('16 • Obsidian visor', '0f0b18', .16, .4)
thread = finish('17 • Copper stitching', 'ff843b', .36, .51)


def tailoring():
    # The offline shaders use the original mesh coordinates. Two crossed
    # directions of yarn keep the weave continuous around the silhouette.
    for mat in [suit,panel,fabric,iron,red,ruby,pearl,gold]:
        tree = mat.node_tree
        bsdf = tree.nodes.get('Principled BSDF')
        cloth = mat in (suit,panel,fabric)
        def node(kind, x, y):
            n = tree.nodes.new('ShaderNode'+kind)
            n.location=(x,y)
            return n
        coord=node('TexCoord',-1300,60)
        bump=node('Bump',-260,-100)
        bump.inputs['Strength'].default_value=.32 if cloth else .12
        bump.inputs['Distance'].default_value=.00044 if cloth else .00015
        tree.links.new(bump.outputs[0],bsdf.inputs['Normal'])
        if cloth:
            bsdf.inputs['Sheen Weight'].default_value=.13
            combine=node('Math',-500,0)
            combine.operation='MULTIPLY'
            for i in [0,1]:
                wave=node('TexWave',-840,250-410*i)
                wave.bands_direction='DIAGONAL' if i else 'Z'
                wave.inputs['Scale'].default_value=96 if i else 74
                wave.inputs['Distortion'].default_value=1.7
                tree.links.new(coord.outputs['Object'],wave.inputs[0])
                tree.links.new(wave.outputs['Fac'],combine.inputs[i])
            tree.links.new(combine.outputs[0],bump.inputs['Height'])
        else:
            bsdf.inputs['Coat Weight'].default_value=.28
            noise=node('TexNoise',-780,70)
            noise.inputs['Scale'].default_value=410
            noise.inputs['Detail'].default_value=2
            tree.links.new(coord.outputs['Object'],noise.inputs[0])
            tree.links.new(noise.outputs['Fac'],bump.inputs['Height'])


def section(name, bone=0, sign=1):
    global group, joint, side
    if name not in groups:
        groups[name] = bpy.data.collections.new(name)
        scene.collection.children.link(groups[name])
    group, joint, side = groups[name], bone, sign


def mesh(name, mat, pts, faces, smooth=True):
    data = bpy.data.meshes.new(name)
    data.from_pydata([(x*side*S, y*S, (980-z)*S) for x, y, z in pts], [], faces)
    bm = bmesh.new()
    bm.from_mesh(data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=.00001)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(data)
    bm.free()
    data.materials.append(mat)
    data.update()
    if smooth:
        for f in data.polygons:
            f.use_smooth = len(f.vertices) <= 4
    ob = bpy.data.objects.new(name, data)
    group.objects.link(ob)
    ob['joint'] = joint
    parts.append(ob)
    return ob


def skin(name, mat, rings, smooth=True, loop=False):
    n, m = len(rings[0]), len(rings)
    faces = []
    for j in range(m if loop else m-1):
        a, b = j*n, (j+1) % m*n
        for i in range(n):
            k = (i+1) % n
            faces.append((a+i, a+k, b+k, b+i))
    if not loop:
        faces.extend([tuple(range(n)), tuple(range(n*(m-1), n*m))])
    return mesh(name, mat, [p for ring in rings for p in ring], faces, smooth)


def power(k, exponent):
    return abs(k)**exponent * (1 if k > 0 else -1)


def hull(name, mat, rows, n=16, shape=1, smooth=True):
    # Each row: height on drawing, lateral & depth center, two radii,
    # optional drop at the front and at the back (scalloped cut).
    rings = []
    for z, x, y, w, d, *sag in rows:
        ring = []
        for i in range(n):
            a = 2*pi*i/n
            c = cos(a)
            k = 0 if not sag else (sag[0] if c > 0 else sag[-1]) * abs(c)**3
            ring.append((x+w*power(sin(a), shape), y+d*power(c, shape), z+k))
        rings.append(ring)
    return skin(name, mat, rings, smooth)


def orb(name, mat, pos, size, n=12, m=7):
    x, y, z = pos
    w, d, h = size
    rows = []
    for i in range(m+1):
        a = pi * (i/m-.5) * .96
        rows.append((z+h*sin(a), x, y, w*cos(a), d*cos(a)))
    hull(name, mat, rows, n)


def line(name, mat, points, radius, n=7, smooth=True):
    path = [Vector(p) for p in points]
    rings = []
    ref = None
    for i, p in enumerate(path):
        tangent = (path[min(len(path)-1, i+1)]-path[max(0, i-1)]).normalized()
        if ref is None:
            ref = tangent.orthogonal().normalized()
        normal = tangent.cross(ref).normalized()
        ref = normal.cross(tangent).normalized()
        r = radius[i] if isinstance(radius, (list, tuple)) else radius
        rings.append([p + r*(ref*cos(2*pi*j/n)+normal*sin(2*pi*j/n)) for j in range(n)])
    skin(name, mat, rings, smooth)


def blade(name, mat, strips, relief=3, thickness=2, normal=(0,1,0), smooth=False):
    # Sweep a folded sheet along two 3D rails. The chamfer, spine and
    # underside are modeled to preserve highlights at grazing angles.
    rings = []
    for i, (a, b) in enumerate(strips):
        a, b = Vector(a), Vector(b)
        up = Vector(normal)
        k = min(1, (a-b).length / 9)
        rise = relief[i] if isinstance(relief, list) else relief
        rings.append([a, a.lerp(b,.09)+up*k*rise*.46, a.lerp(b,.48)+up*k*rise,
                      a.lerp(b,.91)+up*k*rise*.46, b, b-up*thickness, a-up*thickness])
    return skin(name, mat, rings, smooth)


def plate(name, mat, rows, relief=3, thickness=2, back=False, smooth=False):
    # Transverse cross-sections (row, left, right, depth L, depth R).
    rails = [((l, y, z), (r, t[0] if t else y, z)) for z,l,r,y,*t in rows]
    blade(name, mat, rails, relief, thickness, (0,-1 if back else 1,0), smooth)


def jewel(name, pos, w, h, d, mat, facing=1):
    x,y,z = pos
    rings = []
    for depth, scale in [(-2, .92), (0,1), (d*.52,.83), (d,.32)]:
        rings.append([(x+dx*w*scale,y+facing*depth,z+dz*h*scale)
                      for dx,dz in [(0,-1),(1,0),(0,1),(-1,0)]])
    skin(name,mat,rings,False)


def helmet():
    section('01   Peregrine • helmet', 1)
    hull('Cranial shell', pearl, [(20,0,-11,5,8),(23,0,-10,18,23),(30,0,-10,31,37),
        (42,0,-9,40,46),(55,0,-8,44,52),(72,0,-8,46,54),
        (88,0,-9,43,50),(101,0,-11,39,41),(110,0,-10,30,34)], 28)
    hull('Face seal', glass, [(48,0,5,31,37),(60,0,4,44,46),(76,0,3,45,50),
        (89,0,4,42,49),(101,0,8,36,42),(119,0,17,25,30),(134,0,29,12,17)], 20,.86)
    plate('Chin / respirator', iron, [(86,-25,25,43),(97,-28,28,41),
        (117,-22,22,39),(130,-13,13,43),(138,-4,4,43)], [15,14,13,10,6], 7)
    plate('Mandible inset', black, [(96,-15,15,50),(113,-14,14,48),(124,-5,5,51)], 6)
    plate('Crown keel', pearl, [(17,-.5,.5,-14),(22,-8,8,8),(32,-17,17,22),
        (48,-17,17,38),(61,-10,10,48),(75,-1,1,55)], [2,5,8,8,7,3], 8)
    for s in (-1,1):
        section('01   Peregrine • helmet', 1, s)
        line('Nape seal',iron,[(0,-46,104),(19,-44,104),(32,-35,98),(39,-24,90)],3)
        blade('Nape plates',silver,[((2,-57,84),(2,-49,102)),
              ((19,-53,76),(20,-46,102)),((34,-40,60),(34,-34,91)),
              ((42,-22,57),(42,-20,71))],3,5,(.4,-.84,0))
        blade('Brow shield', pearl, [((0,53,74),(10,53,77)),((8,51,61),(22,48,66)),
            ((16,40,46),(34,35,54)),((20,20,32),(40,17,50)),((17,-6,24),(42,-2,47)),
            ((10,-36,30),(39,-31,52)),((1,-51,44),(24,-51,53))], 4, 4, (.45,.45,-.75), True)
        line('Inlaid fillet', gold, [(6,55,69),(16,47,52),(21,35,40),(23,15,32),
             (23,-10,29),(19,-37,35),(10,-54,53)], [.55,1.4,1.5,1.2,1.1,.9,.4])
        blade('Gilded brow', gold, [((4,58,72),(9,58,81)),((16,55,61),(20,54,70)),
            ((28,47,51),(30,46,60)),((40,30,46),(41,30,50)),((44,7,47),(44,7,48))], 2, 3)
        blade('Eye socket', bronze, [((7,55,81),(14,55,91)),((18,54,72),(24,51,88)),
            ((32,43,61),(34,41,78)),((41,32,53),(42,31,62))], 3,3)
        for i,(m,a,b) in enumerate([(black,0,0),(amber,1,2),(light,3,4)]):
            blade('Optical slit', m, [((10+b,59+i,82),(12+b,59+i,87-a)),((19,56+i,74+a),(23,54+i,86-a)),
                ((29,48+i,66+a),(31,47+i,79-a)),((38-b,38+i+b,60+b),(39-b,37+i+b,63+b))], 1, 2)
        blade('Cheek frame', silver, [((15,45,131),(21,39,130)),((25,47,104),(32,28,117)),
              ((31,42,91),(41,10,104)),((42,21,82),(44,-16,95)),((45,-10,69),(40,-38,91))], 5,4,(.94,.3,0))
        blade('Auricular plate', pearl, [((21,43,124),(22,41,124)),((33,36,95),(32,28,110)),
            ((40,23,86),(43,5,100)),((44,0,76),(44,-11,90)),((42,-27,73),(43,-26,78))], 4,4,(.9,.4,0))
        for j in range(3):
            line('Breather', black, [(24+j*2,45-j*2,111-j*5),(28+j*2,39-j*2,109-j*5)],1.1)
        for i in (1,0):
            blade('Swept temple vane', wine if i else red, [
                ((18,51,90),(22,49,94)), ((34,40,77+i*6),(34,39,88+i*5)),
                ((42,17,59+i*12),(45,15,82+i*8)), ((46,-13,44+i*15),(49,-15,69+i*11)),
                ((51,-48,32+i*17),(54,-48,46+i*14)),
                ((58,-78+i*12,18+i*20),(58,-77+i*12,19+i*20))], 5,4,(.94,.28,0))
            line('Vane spine', ruby, [(34,42,81+i*6),(48,16,68+i*10),(54,-16,56+i*12),
                 (57,-49,39+i*15),(58,-77+i*12,19+i*20)], [.4,1.6,1.7,1,.15])
        line('Occipital seam', gold, [(2,-61,89),(17,-58,80),(27,-52,63),(32,-43,47)],1.1)
    section('01   Peregrine • helmet', 1)
    plate('Hooked gold beak', gold, [(69,-1,1,56),(81,-14,14,56),
          (93,-10,10,58),(105,-5,5,59),(117,-.4,.4,56)], [3,14,15,11,2], 7)
    line('Culmen', pale, [(0,59,69),(0,70,81),(0,73,93),(0,70,105),(0,56,117)], [.5,1.45,1.2,.85,.3])


def body():
    section('02   Torso • undersuit')
    hull('Core', suit, [(161,0,0,50,41),(180,0,0,86,50),(213,0,0,90,56),
        (254,0,0,76,54),(290,0,1,62,49),(323,0,0,57,45),(363,0,0,62,49),
        (395,0,0,74,55),(431,0,1,85,58),(462,0,0,54,52),(479,0,0,19,28)],24)
    hull('Neck', black, [(92,0,-6,29,29),(123,0,0,31,32),(169,0,0,46,40)])
    for s in (-1,1):
        section('02   Torso • undersuit', 0, s)
        for z,w,d in [(283,24,52),(313,21,47),(342,18,45)]:
            hull('Flex plate', panel, [(z-21,w,33,w*.56,10),(z-16,w*.94,37,w,17),
                 (z-6,w,38,w,d-32),(z+10,w*.91,38,w*.9,d-33),
                 (z+15,w*.80,38,w*.63,11)],16,.78)
        for j in range(3):
            z = 312 + 13*j
            line('Oblique rib', iron, [(38,37,z+16),(49,28,z),(58,11,z-5),(58,-11,z-6)],2.6)
        for i in range(2):
            line('Hip piping', panel, [(0,54,400+i*12),(27,51,386+i*13),(51,36,375+i*11)],1.5)
    section('03   Cuirass • sunheart')
    hull('Carapace', wine, [(155,0,0,46,41),(172,0,0,83,56),(198,0,0,92,64),
        (223,0,0,88,62),(248,0,0,81,57),(272,0,0,67,52,-12,-10)], 24,.86)
    for s in (-1,1):
        section('03   Cuirass • sunheart', 0, s)
        plate('Pectoral', red, [(168,4,70,49,30),(186,0,81,57,38),(208,4,83,63,35),
             (229,6,79,67,33),(244,13,74,63,31),(255,22,60,58,44),
             (260,34,44,54,49)], [7,11,15,16,13,10,4], 12, smooth=True)
        for j in range(3):
            x = [83,74,68][j]
            z = [235,263,291][j]
            plate('Lateral scale', red if j!=1 else wine, [(z,x-1,x,13),(z+17,x-21,x-2,36,14),
                  (z+36,x-37,x-6,43,15),(z+67,x-39,x-36,37,36)], 7, 7)
            line('Lateral hem', gold, [(x,15,z+4),(x-6,27,z+27),(x-31,40,z+48),(x-39,38,z+69)], [.3,3,2,1])
        line('Cuirass trim', gold, [(5,64,267),(19,64,263),(34,62,265),(47,56,271),
             (60,46,263),(75,33,249),(83,13,240)],[5,4,3,4,3,3,1.2])
        blade('Gorget base', wine, [((0,69,207),(3,72,256)),((25,73,194),(31,74,239)),
              ((55,62,181),(58,60,212)),((80,41,170),(80,40,187))], 7,8)
        for j in range(3):
            z = 204 + j*13
            blade('Peregrine insignia • quill', gold if j!=1 else pale, [
                ((3,81,z+8),(11,82,z+28)), ((20,82,z-2),(26,81,z+13)),
                ((46,74,z-13),(51,72,z-2)), ((65,62,z-23-j),(65,62,z-13-j)),
                ((80-j*4,48+j*5,z-38-j*4),(80-j*4,47+j*5,z-37-j*4))], 4,4)
        # Two cooling vents sit on the back, each with a recessed grille.
        section('04   Propulsion • back', 0, s)
        plate('Dorsal shell', red, [(156,0,36,-48,-47),(184,0,77,-60,-32),(226,0,81,-65,-23),
             (270,0,66,-59,-21),(303,0,50,-52,-31),(355,0,5,-50,-49)], 8,8,True)
        for i in range(4):
            z = 221+i*30
            line('Spine strut', wine, [(2,-71+i*5,z+28),(20,-66+i*5,z+9),
                 (46-i*6,-58+i*4,z-7),(66-i*7,-40+i*3,z-19)],[2,4,4,.9])
            line('Spine inlay', gold, [(14,-65+i*4,z+21),(27,-64+i*4,z+7),(54-i*6,-53+i*4,z-10)],[.3,2.4,.45])
        for j,mat in enumerate([iron,bronze,black]):
            y = -66-6*j
            plate('Turbine socket',mat,[(168+5*j,55,60,y+13),(190+2*j,26+2*j,77-3*j,y,y+18),
                (211,13+3*j,78-3*j,y-6,y+16),(230-3*j,13+3*j,69-2*j,y-6,y+11),
                (258-j*6,20+j*3,35,y-2,y)], 4,10,True)
        for j in range(3):
            z = 192+j*14
            blade('Ion shutter', amber if j<2 else bronze, [((25,-87,z+23),(25,-87,z+32)),
                 ((44,-81,z+11),(44,-81,z+20)),((64,-71,z-4),(64,-71,z+5))],2,5,(0,-1,0))
            if j < 2:
                line('Hot louver', light, [(26,-89,z+26),(44,-83,z+14),(63,-74,z)], 1.8)
        for x,y,z in [(19,-81,214),(23,-81,244),(68,-68,191),(69,-68,221)]:
            orb('Rivet',gold,(x,y,z),(2.6,2,2.6),8,4)
    section('03   Cuirass • sunheart')
    jewel('Sternum frame',(0,82,242),19,36,7,bronze)
    jewel('Sternum bevel',(0,87,241),16,30,6,gold)
    jewel('Sternum gasket',(0,92,242),11,21,4,wine)
    jewel('Sunheart',(0,96,242),9,17,4,amber)
    jewel('Sunheart facet',(0,100,242),5,12,3,light)
    jewel('Neck guard',(0,85,210),13,21,9,gold)
    section('05   Scarf • silk folds')
    hull('Scarf lining',wine,[(126,0,-5,49,46),(147,0,-4,65,55,11,2),
         (171,0,-4,70,64,28,9)],28)
    for i in range(4):
        rings = []
        for j in range(40):
            a = j*pi/20
            c = abs(cos(a))
            w = 68 - 5*i + 2.4*sin(3*a+i)
            h = 161-10*i + (27-3*i)*c**3 + 5*sin(2*a+i*.8)
            ring = []
            for k in range(10):
                b = pi*k/5
                r = w+9*cos(b)+3*sin(b)
                ring.append((r*sin(a),-4+cos(a)*(r+5*c),h+11*sin(b)))
            rings.append(ring)
        skin('Bias fold',fabric if i!=1 else wine,rings,True,True)


def shoulders(s):
    section('06   Epaulettes • flight feathers', 0, s)
    hull('Pauldron lining',wine,[(154,89,0,10,14),(167,101,0,26,38),
        (180,106,0,35,48),(198,106,0,33,44),(211,106,0,29,40)],20)
    for tier in (2,1,0):
        for k in range(5):
            a = (k-2)*.69
            dx,dy = cos(a),sin(a)
            # Feather ridges fan radially over the deltoid. Front and back
            # rows sweep outwards to give the tips space in silhouette.
            reach = [60,62,49][tier]
            end = [211,251,265][tier] - abs(k-2)*8
            rails = []
            for t, w in [(0,12),(.25,22),(.53,21),(.81,11),(1,.35)]:
                z0 = 173+tier*6
                z = z0+(end-z0)*t
                r = 33-4*tier + (reach-33+4*tier)*(.33*t+.67*sin(t*pi*.5))
                x = 97+r*dx+8*t
                y = (r+13-12*t)*dy-10*t*t
                rails.append(((x-w*dy,y+w*dx,z-w*.25),(x+w*dy,y-w*dx,z+w*.25)))
            axis = Vector((dx,dy,-.24))
            blade('Feather • %d.%d'%(tier,k),[pearl,pearl,red][tier],rails,[2,8,8,4,1],4,axis)
            line('Quill',pale if tier!=2 else ruby,[(Vector(a1)+Vector(a2))*.5+
                 axis*h for (a1,a2),h in zip(rails,[2,8,8,4,.4])],[.3,1.4,1,.6,.1],5)
            line('Feather edge',silver if tier!=2 else gold,[a1 for a1,a2 in rails],[.5,1,1,.85,.12],5)
    hull('Mantle • rim',gold,[(153,91,0,11,16),(160,96,0,28,39),(175,103,0,41,55),
         (179,103,0,41,55)],20)
    hull('Mantle • crown',red,[(150,90,0,9,11),(155,95,0,24,32),
        (166,101,0,35,51),(175,104,0,42,56)],20)
    for i in [-1,1]:
        rail = [((82-i*7,i*3,149),(82+i*7,i*3,149)),((79-i*7,i*34,155),(79+i*7,i*34,155)),
                ((75-i*7,i*51,170),(75+i*7,i*51,170)),((71-i*7,i*54,183),(71+i*7,i*54,183))]
        blade('Shoulder clasp',gold,rail,3,4,(0,.7*i,-.7))
        jewel('Shoulder stud',(75,i*56,173),4,5,2,light,i)
        line('Mantle piping',gold,[(82,33*i,155),(99,39*i,159),(117,42*i,165),(139,25*i,173)],
            [1.3,1.1,.9,.3])
        for j in range(2):
            jewel('Flight rank',(94+11*j,(52-2*j)*i,168+j),3,4,2,gold,i)


def arm(s):
    joint_id = 2 if s==1 else 6
    section('07   Sleeves • upper',joint_id,s)
    hull('Deltoid to elbow',suit,[(176,105,0,21,20),(194,107,0,33,34),
        (215,109,2,33,36),(242,112,1,28,35),(263,118,0,26,31),(281,123,0,22,27),
        (304,130,0,20,22),(319,133,0,21,22)])
    hull('Bicep • border',gold,[(245,114,0,30,37,22,3),(252,116,0,30,38,24,3),
         (266,120,0,30,37,23,2),(273,121,0,29,37,23,2)])
    hull('Bicep • guard',panel,[(239,114,0,32,40,10,1),(258,117,0,33,42,19,1),
        (266,120,0,33,40,23,2)])
    for i in range(3):
        z=288+i*8
        hull('Flexure',black,[(z,125+i*2,0,25-i,30-i),(z+5,127+i*2,0,25-i,29-i)],12)
    section('08   Bracers • four charges',joint_id+1,s)
    orb('Elbow',iron,(134,0,316),(24,26,26))
    hull('Vambrace',iron,[(311,135,0,19,24),(330,141,1,24,26),(354,149,1,23,25),
         (379,158,0,19,21),(412,166,0,15,18),(437,170,0,16,18)])
    hull('Lacquer',red,[(323,154,0,12,17),(339,152,1,24,29),(358,154,0,27,33),
         (386,162,0,21,26),(418,169,0,17,22)],16,.84)
    blade('Forearm dart',wine,[((167,-9,327),(167,9,327)),((180,-12,357),(180,12,357)),
          ((182,-7,379),(182,7,379)),((183,-1,400),(183,1,400))],3,4,(1,0,0))
    line('Forearm fillet',gold,[(169,0,331),(183,0,357),(185,0,379),(183,0,400)],[.4,1.4,1,.2])
    blade('Elbow spur',red,[((145,15,357),(167,13,378)),((148,19,332),(179,8,358)),
         ((149,12,310),(166,8,323)),((157,6,298),(158,5,299))],5,10,(.5,.85,0))
    for i in (-1,1):
        blade('Bracer chevron',gold,[((126,21*i,347),(130,23*i,357)),
            ((146,33*i,350),(151,33*i,362)),((158,29*i,334),(165,31*i,343)),
            ((159,14*i,304),(160,15*i,306))],3,4,(0,i,0))
        line('Bracer dart',gold,[(148,35*i,355),(153,29*i,381),(160,22*i,411)],[4,3,1.3])
    for z,m,r in [(400,gold,21),(402,iron,21),(431,gold,21),(435,wine,19)]:
        hull('Cuff',m,[(z,168,0,r,r+3),(z+(28 if m==iron else 5),170,0,r,r+3)],14,.79)
    plate('Counter bezel',gold,[(398,158,176,20),(403,153,182,24),(433,156,185,23),
        (438,160,182,22)],2,7)
    plate('Display',black,[(402,158,178,26),(405,155,181,26),(430,158,184,26),
        (433,161,181,26)],1)
    for j in range(4):
        x=159+j*6
        line('Pulse cell',amber,[(x,28,407),(x+2,28,428)],2.45,8)
        line('Plasma',light,[(x,30,408),(x+2,30,427)],1.15,6)
    section('09   Gauntlets • articulated',10 if s==1 else 11,s)
    hull('Palm',suit,[(430,170,0,14,17),(454,171,1,15,21),(478,176,3,16,24),
         (492,174,2,14,22)],14,.8)
    blade('Wrist plate',wine,[((170,19,439),(176,-18,439)),((180,21,459),(190,-16,458)),
         ((185,4,479),(185,1,479))],4,4,(1,0,0))
    line('Wrist trim',gold,[(170,19,439),(180,21,459),(185,3,480),(190,-16,458)],[1.2,1.5,2,.8])
    for j in range(4):
        y=18-j*11
        z=483+[1,4,2,-4][j]
        path = [(180,y,z-9),(181,y,z+7),(178,y,z+23),(167,y+2,z+37),(155,y+2,z+39)]
        for i in range(4):
            line('Digit',suit if i%2 else iron,path[i:i+2],[6.5-i*.32,6.4-i*.48],8)
            orb('Phalanx',panel if i==1 else iron,path[i+1],(6.2-i*.36,5.7-i*.32,6.4-i*.47),8,4)
    line('Opposable thumb',suit,[(166,10,461),(156,22,470),(151,24,484),(149,22,495),(150,20,498)],
         [11,9,8,7,5],9)
    orb('Thumb pad',iron,(154,25,478),(8,8,9),8,5)
    for j in range(4):
        y=18-j*11
        orb('Knuckle shield',silver,(186,y,483),(4,5,7),8,4)
        line('Tendon',panel,[(181,y*.8,453),(187,y,477)],[1.6,1.1])


def belt():
    section('10   Belt • falcon clasp')
    hull('Waist cinch',iron,[(335,0,0,57,45),(346,0,0,66,52),(356,0,0,77,62),
          (383,0,0,79,63),(396,0,0,73,56)],24,.86)
    for z,h,w,d,m in [(351,36,79,64,iron),(352,3,80,65,gold),(382,5,85,71,gold),
                      (356,26,81,68,pearl)]:
        hull('Belt',m,[(z,0,0,w,d),(z+h,0,0,w+1,d)],24,.8)
    for s in (-1,1):
        section('10   Belt • falcon clasp',0,s)
        line('Flank trim',bronze,[(44,36,320),(52,31,341),(63,35,357)],[1,2.4,3])
        for i in (-1,1):
            for j,m in enumerate((gold,iron)):
                y=i*(58+4*j)
                plate('Belt keeper',m,[(350+3*j,51+3*j,71-j,y,i*(42+4*j)),(384-3*j,54+3*j,74-j,y,i*(42+4*j))],
                      3,9,i<0)
            jewel('Belt stud',(60,i*62,366),5,6,3,gold,i)
            for j in range(3):
                orb('Strap inset',bronze,(31+7*j,(65-j*1.6)*i,368),(1.65,1.8,1.65),8,4)
        for j in range(3):
            z=351+j*10
            blade('Buckle • wings',gold,[((0,75,z+13),(5,75,z+29)),((14,73,z+3),(16,73,z+17)),
                 ((28-j*3,68,z),(27-j*3,69,z+5))],4,5)
        line('Belt seam',bronze,[(26,67,355),(27,67,383)],1.4)
    section('10   Belt • falcon clasp')
    jewel('Buckle',(0,73,381),10,27,9,gold)
    jewel('Buckle setting',(0,81,380),4,10,4,light)
    jewel('Rear buckle',(0,-70,369),17,17,6,wine,-1)


def skirt(s):
    section('11   Split coat • brocade',4 if s==1 else 8,s)
    # Sewn gussets follow the thigh rather than spanning both hips.
    def cloth(u,v):
        a=.37+u*2.62
        x=(72+v*47+8*sin(pi*v))*sin(a)+9*v
        d=57+v*29+18*sin(pi*v)+4*sin(6*pi*u)*v
        y=d*cos(a)-5*v
        hem=472+120*u+48*sin(u*2*pi)**4-12*sin(u*pi)
        return Vector((x,y,378+(hem-378)*v))
    rails = []
    for j in range(9):
        path = [cloth(i/24,j/8) for i in range(25)]
        inside = [p+Vector((-2*sin(.37+2.62*i/24),-2*cos(.37+2.62*i/24),0)) for i,p in enumerate(path)]
        rails.append(path+inside[::-1])
    skin('Forked tabard',fabric,rails)
    for u in [0,.48,1]:
        line('Fold',wine,[cloth(u,j/8) for j in range(9)],3.3)
        line('Silk piping',gold,[cloth(u,j/8)+Vector((2,3*cos(pi*u),0)) for j in range(9)],1.8)
    line('Hem',gold,[cloth(i/24,1) for i in range(25)],2.5)
    for k in [0,1]:
        def motif(u,v):
            return cloth(1-u if k else u,v)+Vector((2,3-6*k,0))
        blade('Brocade feather',gold,[(motif(a,t),motif(b,t)) for a,b,t in [
            (.042,.046,.2),(.06,.094,.47),(.095,.14,.65),(.18,.185,.9)]],.8,1,(.45,1-2*k,0))
        blade('Brocade spur',pale,[(motif(a,t),motif(b,t)) for a,b,t in [
            (.15,.155,.4),(.135,.166,.53),(.133,.158,.66),(.167,.168,.82)]],.8,2,(.45,1-2*k,0))
        for j in range(2):
            line('Tail stitch',thread,[motif(.018+j*.013,v/12) for v in range(2,12)],.46,5)
    line('Hip reinforcement',wine,[cloth(j/24,.16) for j in range(25)],4)
    line('Hip binding',gold,[cloth(j/24,.176) for j in range(25)],2.6)


def leg(s):
    idx = 4 if s==1 else 8
    section('12   Cuisses • upper legs',idx,s)
    thigh=[(395,39,0,32,39),(418,42,2,41,49),(453,45,4,46,58),
        (490,49,5,47,59),(528,56,6,43,54),(557,61,5,39,49),(580,64,5,36,43),
        (612,69,4,33,37),(642,72,3,28,31)]
    hull('Thigh',suit,thigh,24)
    for i in [-1,1]:
        def rail(angles,offset=0):
            return [(x+(w+1)*sin(a+offset),y+i*(d+1)*cos(a+offset),z)
                    for (z,x,y,w,d),a in zip(thigh[2:],angles)]
        angles=[.77,.61,.34,-.04,-.45,-.86,-1.06]
        blade('Thigh stripe',gold,list(zip(rail(angles,-.102),rail(angles,.102))),1.35,3,(0,i,0))
        line('Thigh stitch',panel,rail(angles,-.22),1.05)
        line('Outer piping',silver,rail([1.2]*7),1.45)
        line('Seam',black,rail([1.05]*7),1.3)
        line('Inner seam',panel,rail([-.95]*6),1.1)
    for j in range(3):
        z=609+j*11
        hull('Knee bellows',black if j%2 else panel,[(z,71,0,32,35),(z+9,72,1,32,36)])
    section('13   Greaves • raptor knees',idx+1,s)
    orb('Knee joint',iron,(73,4,641),(34,36,39))
    hull('Calf liner',suit,[(639,73,3,28,32),(669,77,0,28,29),
         (715,85,-5,31,34),(744,88,-7,31,34),(780,93,-5,24,29),
         (833,98,0,19,23),(888,103,0,20,23)],18)
    def collar(z,w,d,h,mat):
        x=77+.16*(z-665)
        hull('Calf collar',mat,[(z,x,-3,w,d,31,-8),(z+h,x+h*.16,-3,w+2,d+2,31,-8)],24)
    collar(664,33,38,9,gold)
    collar(672,34,39,23,wine)
    collar(692,38,44,22,red)
    collar(709,41,47,10,gold)
    hull('Shin armor',red,[(714,85,-5,42,47,29,-5),(752,89,-4,40,46,14,-6),
        (798,96,-1,31,36,19,-14),(842,100,0,24,28,10,-8),(872,102,0,23,28,-8,2)],24)
    plate('Knee flange',wine,[(661,59,92,34),(674,54,98,29),(701,65,96,37),
          (725,79,84,45)],10,9)
    plate('Calf vent',iron,[(702,71,94,-46),(719,64,108,-49),(746,69,110,-48),
          (795,83,109,-36),(828,98,101,-31)],5,9,True)
    for j in range(4):
        z=717+j*10
        line('Heat sink',bronze,[(75+j,-52,z),(87+j,-56,z+5),(99+j,-52,z)],1.8)
    for j in [-1,1]:
        blade('Calf border',gold,[((86+j*42,-4,716),(86+j*42,-3,728)),
            ((89+j*34,25,746),(89+j*36,24,763)),((98+j*16,33,809),(98+j*20,31,822)),
            ((103+j*6,29,850),(103+j*7,29,861))],3,5,(j*.55,.75,0))
        line('Greave flute',wine,[(84+j*9,44,729),(89+j*11,42,765),(96+j*6,36,814),(101+j*4,29,842)],
             [2,2.6,1.8,.8])
        blade('Achilles support',gold,[((82+j*35,-21,687),(82+j*31,-27,674)),
            ((87+j*19,-49,723),(87+j*28,-47,721)),((91+j*16,-47,761),(91+j*21,-45,773)),
            ((100+j*3,-29,840),(100+j*7,-27,844))],2,6,(0,-1,0))
        line('Knee trim',gold,[(74+j*26,28,670),(80+j*17,42,696),(83,47,718)],[3,2,3])
    line('Greave keel',gold,[(83,47,718),(84,46,746),(90,43,769),(99,36,816),(103,31,852)],
          [3,3,2,2,5])
    jewel('Ankle pendant',(102,31,846),7,18,4,gold)
    for i,m in enumerate([iron,gold,red]):
        z = 848+10*i
        hull('Ankle chevron',m,[(z,102,0,26,31,-10,13),(z+11,103,0,27,32,-10,14)],16,.84)
    plate('Knee socket',black,[(599,71,73,35),(622,45,101,29),(645,41,102,28),
          (665,50,99,28),(697,71,78,36)],20,15)
    plate('Knee shield',pearl,[(607,70,72,40),(623,51,89,44),(635,44,101,36),
          (646,52,95,42),(656,66,80,55)],14,9)
    for j in [-1,1]:
        blade('Knee cheek',gold,[((74+j*4,59,652),(74+j*3,54,680)),
            ((74+j*19,48,644),(74+j*21,46,663)),((74+j*29,35,636),(74+j*27,32,645))],5,6)
        line('Knee visor',black,[(74+j*6,62,657),(74+j*14,57,650),(74+j*25,44,641)],[1,3,1])
        line('Knee light',light,[(74+j*8,62,655),(74+j*16,56,648)],1.3)
    plate('Knee hook',gold,[(650,73,75,60),(660,62,86,57),(690,71,80,52),(701,76,77,48)],10,8)

    section('14   Sabatons • heel spurs',idx+1,s)
    hull('Boot',wine,[(870,103,0,23,29),(898,105,1,25,31),(923,108,9,29,39),
         (939,109,23,31,57),(951,111,32,32,68),(966,112,34,32,70)],20,.82)
    hull('Sole',black,[(958,112,33,32,71),(966,112,33,34,73),
         (977,112,33,34,73),(980,112,33,32,71)],20,.64)
    hull('Welt',gold,[(952,112,33,32,71),(961,112,33,34,73),(966,112,33,34,73)],20,.7)
    hull('Toe shell',red,[(935,113,55,24,23),(940,114,60,29,31),(952,115,64,31,41),
         (959,115,64,31,42)],18,.8)
    for i in range(3):
        z = 892+17*i
        y = 10+i*13
        hull('Metatarsal lamella',red if i%2 else ruby,[(z,106+i*2,y,24+i,27),(z+8,107+i*2,y+4,27+i,28),
            (z+16,108+i*2,y+7,28+i,28)],14,.84)
        hull('Boot piping',gold if i!=2 else wine,[(z+14,108+i*2,y+7,29+i,29),
            (z+18,108+i*2,y+8,29+i,29)],14,.84)
    for j in [-1,1]:
        blade('Heel spur',iron,[((109+j*25,2,959),(109+j*26,13,936)),
            ((106+j*28,-32,941),(106+j*25,-22,918)),
            ((104+j*24,-60,890),(104+j*24,-59,889))],4,6,(j,0,0))
        line('Spur edge',gold,[(110+j*30,15,943),(106+j*31,-20,921),(104+j*24,-59,889)],[4,2.6,.5])
    jewel('Heel guard',(107,-39,941),14,32,6,gold,-1)
    jewel('Toe guard',(115,104,955),10,12,4,gold)


def rig():
    section('00   Rig • articulation')
    data = bpy.data.armatures.new('Falcon')
    ob = bpy.data.objects.new('Falcon',data)
    group.objects.link(ob)
    ob.show_in_front = True
    data.display_type = 'STICK'
    bpy.context.view_layer.objects.active=ob
    bpy.ops.object.mode_set(mode='EDIT')
    names = {}
    def joint(idx,name,head,tail,parent=None):
        b = data.edit_bones.new(name)
        names[idx] = name
        b.head = (head[0]*S,0,(980-head[1])*S)
        b.tail = (tail[0]*S,0,(980-tail[1])*S)
        if parent is not None:
            b.parent = data.edit_bones[names[parent]]
    joint(-1,'Root',(0,980),(0,900))
    joint(0,'Body',(0,435),(0,132),-1)
    joint(1,'Head',(0,132),(0,30),0)
    for s,end,k in [(1,'.R',2),(-1,'.L',6)]:
        joint(k,'Arm'+end,(106*s,201),(134*s,316),0)
        joint(k+1,'Elbow'+end,(134*s,316),(170*s,435),k)
        joint(10 if s>0 else 11,'Hand'+end,(170*s,435),(175*s,508),k+1)
        joint(k+2,'Hip'+end,(47*s,433),(73*s,641),-1)
        joint(k+3,'Knee'+end,(73*s,641),(104*s,900),k+2)
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.update()
    for part in parts:
        name = names[part['joint']]
        bone = data.bones[name]
        part.parent=ob
        part.parent_type='BONE'
        part.parent_bone=name
        transform=bone.matrix_local.copy()
        transform.translation=bone.tail_local
        part.matrix_parent_inverse=transform.inverted()
        if part.data.materials[0] in (red,pearl,gold,iron,silver,wine) and not part.data.polygons[0].use_smooth:
            bevel=part.modifiers.new('Edge radius', 'BEVEL')
            bevel.width=.00085
            bevel.segments=3
            bevel.harden_normals=True
    bpy.context.view_layer.update()
    assert all(p.matrix_world.translation.length<.0001 for p in parts)


def studio():
    section('15   Studio • camera and softboxes')
    def place(name, data, xyz, focus):
        ob = bpy.data.objects.new(name,data)
        group.objects.link(ob)
        ob.location = xyz
        ob.rotation_euler = (Vector(focus)-Vector(xyz)).to_track_quat('-Z','Y').to_euler()
        ob.hide_set(True)
        return ob
    cam = bpy.data.cameras.new('Portrait')
    cam.type, cam.ortho_scale = 'ORTHO', 2.07
    scene.camera = place('Portrait',cam,(2.28,5,1.43),(0,0,.91))
    for label, xyz, size, energy, color in [
        ('Ivory key',(-2,2,3.5),2,170,(1,.86,.74)),
        ('Sky fill',(2,1,1.9),2,78,(.62,.76,1)),
        ('Amber rim',(-1,-2,2.8),1.6,205,(1,.36,.15)),
        ('Cool rim',(1,-1,2.6),1,140,(.74,.84,1))]:
        area=bpy.data.lights.new(label,'AREA')
        area.energy, area.size, area.color = energy, size, color
        place(label,area,xyz,(0,0,1))
    # Soft floor and a curved cyclorama for the portrait. Excluded from the game mesh.
    floor = bpy.data.meshes.new('Backdrop')
    profile=[(3,-.001),(0,-.001),(-1,-.001)]
    for j in range(1,17):
        a=j*pi/32
        profile.append((-1-sin(a),1-cos(a)))
    profile.append((-2,4))
    floor.from_pydata([(x,y,z) for y,z in profile for x in (-6,6)],[],
                      [(j,j+2,j+3,j+1) for j in range(0,len(profile)*2-2,2)])
    for f in floor.polygons:
        f.use_smooth=True
    floor.materials.append(finish('Studio • slate','202b3e',.42,.13))
    backdrop=bpy.data.objects.new('Cyclorama',floor)
    group.objects.link(backdrop)
    backdrop.hide_set(True)
    scene.world = bpy.data.worlds.new('Blue hour')
    scene.world.color = (.021,.032,.06)
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 32
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 1080, 1800
    scene.render.resolution_percentage = 100
    scene.view_settings.look = 'AgX - Medium High Contrast'
    ref = bpy.data.images.load(str(ROOT/'docs/turnarounds/falcon.png'))
    ref.pack()
    ref.use_fake_user = True
    for area in bpy.context.screen.areas:
        if area.type != 'VIEW_3D':
            continue
        sp = area.spaces.active
        sp.region_3d.view_location=(0,0,.92)
        sp.region_3d.view_distance=3.2
        sp.region_3d.view_rotation=scene.camera.rotation_euler.to_quaternion()
        sp.region_3d.view_perspective='ORTHO'
        sp.overlay.show_overlays=False
        sp.shading.color_type='MATERIAL'
        sp.shading.show_cavity=True
        sp.shading.cavity_type='BOTH'


def export():
    # Collapse independent edit meshes into one primitive. Each component
    # retains its own normals and skin region, including the split coat.
    pts, faces, normals, values, bones, surface, smooth = [], [], [], [], [], [], []
    for ob in parts:
        data = ob.data
        start = len(pts)
        mat = data.materials[0]
        for v in data.vertices:
            pts.append(v.co.copy())
            normals.append(v.normal.copy())
            values.append(tuple(mat.diffuse_color))
            bones.append(ob['joint'])
            surface.append(palette[mat])
        for f in data.polygons:
            faces.append([i+start for i in f.vertices])
            smooth.append(f.use_smooth)
    data = bpy.data.meshes.new('falcon')
    data.from_pydata(pts,[],faces)
    for f,flag in zip(data.polygons,smooth):
        f.use_smooth=flag
    data.update()
    data.attributes.new('_JOINT_ID','FLOAT','POINT').data.foreach_set('value',bones)
    data.attributes.new('_SURFACE','FLOAT_VECTOR','POINT').data.foreach_set('vector',[c for v in surface for c in v])
    print('Baking contact shading',len(parts),'objects,',len(pts),'vertices',flush=True)
    colors = data.color_attributes.new(name='Tints',type='FLOAT_COLOR',domain='POINT')
    tree = bvhtree.BVHTree.FromPolygons(pts,faces)
    rays = []
    for j in range(16):
        r = sqrt((j+.5)/16)
        a = j*2.399963
        rays.append(Vector((cos(a)*r,sin(a)*r,sqrt(1-r*r))))
    for i,p in enumerate(pts):
        n = normals[i]
        c = values[i]
        if n.length>.5 and surface[i][2]==0:
            q = n.to_track_quat('Z','Y')
            origin = p + n*.001
            shadow = 0
            for ray in rays:
                dist=tree.ray_cast(origin,q@ray,.105)[3]
                if dist is not None:
                    shadow += 1-dist/.105
            occlusion = 1-.72*shadow/len(rays)
            c = (*(v*occlusion for v in c[:3]),1)
        colors.data[i].color = c
    ob=bpy.data.objects.new('falcon',data)
    scene.collection.objects.link(ob)
    ob.select_set(True)
    bpy.context.view_layer.objects.active=ob
    bpy.ops.export_scene.gltf(filepath=str(ROOT/'client/public/assets/forge/falcon.glb'),
        export_format='GLB',use_selection=True,export_animations=False,export_attributes=True,
        export_vertex_color='ACTIVE',export_materials='NONE')


helmet()
body()
belt()
for sign in [-1,1]:
    shoulders(sign)
    arm(sign)
    skirt(sign)
    leg(sign)
tailoring()
rig()
studio()
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'art/blender/Falcon.blend'), compress=True)
if '--portrait' in sys.argv:
    scene.render.filepath = str(ROOT/'docs/turnarounds/renders/falcon-portrait.png')
    bpy.ops.render.render(write_still=True)
export()

