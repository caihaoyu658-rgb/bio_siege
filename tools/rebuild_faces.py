"""Rebuild the seven playable human heads on top of the exported Blender meshes.

Uses the untouched turnaround already embedded in each GLB. Run after
measure_views.py and blender_forge.py. --out can target a review directory.
"""
import argparse
import json
import struct
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator, CubicSpline

ROOT = Path(__file__).resolve().parents[1]
FORGE = ROOT / 'client/public/assets/forge'
MEASUREMENTS = ROOT / 'tools/preview/measurements'

# Atlas pixels. Each head has its own centre, eye line/spacing, mouth line,
# collar cut and horizontal sections (height, half width, front depth, nape,
# extra depth on the bridge/tip of the nose). Depth follows the profile sheet.
HEADS = {
    'guardian': ((257, 1062, 56, 12, 80, 101), [
        (11, 1, 642, 640, 0), (15, 13, 656, 625, 0), (21, 24, 671, 611, 0),
        (30, 32, 682, 602, 0), (42, 37, 683, 596, 0), (50, 37, 680, 594, 0),
        (56, 36, 678, 595, 2), (64, 33, 677, 598, 5), (71, 32, 677, 600, 9),
        (74, 31, 677, 602, 4), (77, 29, 678, 604, 1), (82, 28, 677, 608, 0),
        (88, 26, 678, 610, 0), (97, 21, 680, 610, 0), (102, 18, 676, 610, 0),
        (106, 17, 654, 610, 0), (118, 18, 651, 609, 0)]),
    'dash': ((264, 1031, 92, 16, 115, 129), [
        (37, 4, 652, 644, 0), (40, 21, 669, 622, 0), (48, 34, 685, 608, 0),
        (60, 43, 693, 600, 0), (74, 47, 696, 598, 0), (83, 46, 694, 599, 0),
        (90, 43, 690, 602, 0), (95, 41, 687, 605, 1), (102, 38, 687, 610, 4),
        (107, 36, 687, 616, 8), (110, 34, 687, 620, 2), (115, 31, 686, 623, 0),
        (122, 25, 684, 625, 0), (129, 19, 682, 626, 0), (133, 17, 662, 626, 0),
        (143, 17, 658, 625, 0)]),
    'overdrive': ((259, 1071, 65, 14, 89, 109), [
        (14, 2, 647, 641, 0), (17, 14, 664, 624, 0), (28, 29, 680, 607, 0),
        (42, 37, 686, 600, 0), (52, 39, 684, 599, 0), (60, 38, 680, 600, 0),
        (65, 37, 678, 601, 2), (72, 35, 678, 603, 5), (78, 34, 678, 605, 8),
        (82, 33, 677, 605, 2), (89, 32, 676, 603, 0), (96, 32, 673, 601, 0),
        (102, 33, 671, 599, 0), (107, 34, 661, 596, 0), (119, 39, 667, 588, 0)]),
    'swat': ((278, 1052, 77, 14, 105, 119), [
        (12, 2, 665, 662, 0), (20, 13, 678, 643, 0), (27, 25, 688, 627, 0),
        (35, 33, 694, 614, 0), (49, 43, 704, 605, 0), (60, 47, 708, 602, 0),
        (70, 46, 705, 604, 0), (77, 41, 698, 608, 1), (82, 38, 699, 611, 3),
        (87, 36, 701, 615, 6), (94, 34, 699, 620, 6), (105, 29, 696, 625, 6),
        (114, 25, 693, 626, 5), (120, 21, 690, 625, 4), (126, 20, 669, 623, 0),
        (134, 21, 667, 620, 0)]),
    'scout': ((218, 920, 141, 20, 170, 181), [
        (65, 2, 582, 577, 0), (70, 25, 615, 553, 0), (78, 39, 638, 540, 0),
        (90, 49, 648, 530, 0), (100, 55, 655, 526, 0), (107, 56, 654, 525, 0),
        (114, 54, 648, 526, 0), (129, 50, 644, 531, 0), (140, 47, 637, 536, 1),
        (146, 45, 636, 541, 3), (155, 43, 637, 547, 8), (159, 41, 637, 550, 2),
        (169, 36, 635, 556, 0), (177, 29, 632, 559, 0), (184, 21, 628, 561, 0),
        (189, 18, 608, 561, 0), (197, 19, 608, 560, 0)]),
    'rescue': ((247, 1081, 94, 17, 119, 132), [
        (34, 2, 675, 670, 0), (38, 19, 700, 646, 0), (46, 33, 715, 630, 0),
        (57, 43, 730, 618, 0), (72, 48, 735, 614, 0), (82, 47, 733, 615, 0),
        (89, 45, 729, 617, 0), (95, 43, 725, 620, 1), (100, 41, 724, 624, 3),
        (108, 39, 724, 629, 8), (112, 37, 724, 632, 2), (120, 33, 722, 638, 0),
        (127, 29, 720, 642, 0), (134, 23, 718, 643, 0), (139, 20, 691, 643, 0),
        (148, 21, 688, 642, 0)]),
    'research': ((247, 1075, 104, 19, 131, 145), [
        (23, 3, 684, 677, 0), (27, 23, 706, 649, 0), (39, 41, 730, 628, 0),
        (49, 50, 735, 617, 0), (56, 53, 730, 612, 0), (68, 57, 724, 608, 0),
        (82, 58, 723, 608, 0), (97, 54, 721, 611, 0), (104, 49, 718, 616, 1),
        (110, 46, 717, 621, 3), (118, 43, 718, 625, 7), (121, 41, 718, 625, 1),
        (129, 38, 716, 627, 0), (137, 32, 714, 627, 0), (146, 27, 711, 628, 0),
        (151, 22, 692, 627, 0), (160, 22, 690, 625, 0)]),
}

# Separate swept volumes keep the tail from controlling the depth of the jaw.
# (profile x, height, lateral offset, width radius, thickness)
TAILS = {
    'dash': [(617, 56, 0, 4, 4), (603, 53, 0, 16, 14), (585, 39, 0, 22, 21),
             (564, 40, 0, 31, 25), (544, 54, 0, 35, 24), (533, 77, 0, 31, 17),
             (528, 99, 0, 19, 10), (520, 115, 0, 2, 1)],
    'scout': [(565, 96, -8, 9, 9), (540, 89, -20, 24, 19), (513, 63, -34, 30, 30),
              (483, 64, -42, 40, 38), (461, 89, -46, 43, 34), (446, 119, -49, 33, 25),
              (438, 148, -52, 21, 13), (448, 174, -55, 3, 2)],
    'rescue': [(642, 65, -6, 6, 6), (622, 55, -10, 15, 16), (598, 41, -12, 26, 28),
               (569, 47, -11, 37, 29), (551, 67, -9, 42, 26), (540, 99, -7, 38, 22),
               (532, 122, -7, 29, 16), (523, 146, -8, 13, 8), (517, 156, -8, 1, 1)],
}


class Portrait:
    def __init__(self, key):
        self.key = key
        self.hints, self.rows = HEADS[key]
        with np.load(MEASUREMENTS / (key + '.npz')) as data:
            self.fix = data['uvfix']
            # Match the exporter's rounded silhouette width, including its
            # sub-pixel difference from the source aspect ratio.
            l, t, r, b = data['bounds'][0]
            L, _, R, _ = data['bounds'][1]
            self.origin = np.array([(r+l)/2, b, (L+R)/2])
            self.scale = -1.86 * np.array([data['front'].shape[1]/(202*(r-l)),
                                           1/(b-t), data['side'].shape[1]/(202*(R-L))])
        self.parts = []

    def grid(self, xyz, uv):
        # One smooth closed surface. Duplicate only UV island boundaries.
        rows, cols, _ = xyz.shape
        points = ((xyz-self.origin)*self.scale).reshape(-1, 3)
        index = np.arange(rows*cols).reshape(rows, cols)
        quads = np.stack([index[:-1], np.roll(index, -1, 1)[:-1],
                          np.roll(index, -1, 1)[1:], index[1:]], -1)
        tri = quads[:, :, [[0, 1, 2], [0, 2, 3]]].reshape(-1, 3)
        tri = tri[:, ::-1]
        # Close the crown, lower neck and both ends of swept locks.
        fan = np.array([[0, i, i+1] for i in range(1, cols-1)])
        tri = np.vstack([tri, fan, fan[:, ::-1]+(rows-1)*cols])
        normals = np.zeros_like(points)
        a, b, c = points[tri].transpose(1, 0, 2)
        cross = np.cross(b-a, c-a)
        for i in range(3):
            np.add.at(normals, tri[:, i], cross)
        normals /= np.maximum(1e-10, np.linalg.norm(normals, axis=1)[:, None])
        angular = np.arange(cols)
        mode, tex = uv(angular)
        islands = np.r_[np.tile(mode, rows-1).repeat(2), np.zeros(2*len(fan), dtype=int)]
        flat = tri + islands[:, None]*len(points)
        ids, remap = np.unique(flat, return_inverse=True)
        coords = tex.reshape(-1, 2)[ids]
        tx, ty = np.round(coords).astype(int).T
        h, w, _ = self.fix.shape
        inside = self.fix[ty, tx]
        # Avoid integer-quantised UVs except at the outer chroma-key border.
        edge = np.any(inside != np.stack([tx, ty], 1), axis=1)
        coords = np.where(edge[:, None], inside, coords)
        self.parts.append((points[ids % len(points)], normals[ids % len(points)],
                           (coords+.5)/[w, h], remap.reshape(-1, 3)))

    def head(self):
        cx, bx, eye, gap, mouth, _ = self.hints
        sections = np.array(self.rows)
        y = np.unique(np.r_[sections[:, 0], np.arange(sections[0, 0], sections[-1, 0], 4)])[:, None]
        radius, front, rear, nose = np.moveaxis(PchipInterpolator(sections[:, 0], sections[:, 1:])(y), 2, 0)
        angle = np.arange(48) * (2*np.pi/48)
        s, c = np.sin(angle), np.cos(angle)
        x = radius*s
        def bell(mx, my, sx, sy):
            return np.exp(-((np.abs(x)-mx)/sx)**2-((y-my)/sy)**2)
        # Continuous cheeks, inset sockets, brow, bridge, lips and chin.
        relief = .79*nose*np.exp(-(x/(gap*.39))**2)
        relief += 1.8*bell(gap, eye-8, 10, 6) - 1.4*bell(gap, eye, 9, 6)
        relief += 1.4*bell(gap+3, eye+13, 11, 10)
        if self.key != 'swat':
            relief += .8*bell(0, mouth, 9, 2.2) + .7*bell(0, mouth+5, 7, 2.1)
        # Layered bangs stop at the brows. Keep the face itself symmetric.
        if self.key not in ('guardian', 'research'):
            fringe = np.clip((eye-y)/14, 0, 1) * np.clip((y-y.min())/24, 0, 1)
            fringe = fringe * (.07*np.cos(9*angle+y*.061)+.04*np.cos(13*angle-y*.05))
            x *= 1+fringe
            relief += fringe*radius
        depth = (front+rear)/2 + (front-rear)*c/2 + np.maximum(c, 0)*relief
        x_mid = self.origin[0]
        xyz = np.stack([x_mid+x, np.broadcast_to(y, x.shape), depth], 2)
        def uv(i):
            # All face features lie inside a single contiguous island.
            zone = np.select([(i<8)|(i>=40), (i>=17)&(i<31)], [0, 2], 1)
            side = rear+(front-rear)*(.47 + c*.42)
            front_y = y+np.zeros_like(x)
            if self.key == 'research':
                # Curve the lower edge of the transparent visor around the
                # cheeks while keeping both eyes and the smile in place.
                front_y -= 4*bell(29, 116, 15, 8)
            layers = [np.stack((cx+x, front_y), 2), np.stack((side, y+np.zeros_like(x)), 2),
                      np.stack((bx-x, y+np.zeros_like(x)), 2)]
            return zone, np.stack(layers)
        self.grid(xyz, uv)

    def ponytail(self):
        controls = np.array(TAILS[self.key])
        path = CubicSpline(np.arange(len(controls)), controls, bc_type='natural')
        angle = np.arange(24) * (2*np.pi/24)
        # Use the long continuous locks on the back panel for the full sweep.
        # The side panel would bake the crossed ribbons into the hair.
        root_x, root_y, width_uv, height_uv, tie_x, tie_y = {
            'dash': (1031, 24, 21, 81, 584, 52),
            'scout': (968, 55, 32, 95, 545, 82),
            'rescue': (1083, 27, 28, 95, 642, 45),
        }[self.key]

        def sweep(t, band):
            z, y, x, width, radius = np.moveaxis(path(t), 2, 0)
            dz, dy = np.moveaxis(path.derivative()(t)[:, :, :2], 2, 0)
            length = np.maximum(.001, np.hypot(dz, dy))
            if band:
                width, radius = width+2, radius+2
                ridges = 1
            else:
                ridges = 1+.074*np.cos(7*angle+.32*t)+.045*np.sin(5*angle-.24*t)
            arc = np.cos(angle)*radius*ridges
            px = x+np.sin(angle)*width*ridges
            py = y-arc*dz/length
            pz = z+arc*dy/length

            def uv(i):
                if band:
                    u = tie_x+np.cos(angle)*2
                    v = tie_y+(t-1)*3
                else:
                    u = root_x+width_uv*np.cos(angle)
                    v = root_y+height_uv*t/(len(controls)-1)
                strip = np.stack(np.broadcast_arrays(u, v), 2)
                return np.zeros_like(i), strip[None, ...]
            self.grid(np.stack([self.origin[0]+px, py, pz], 2), uv)

        sweep(np.linspace(0, len(controls)-1, 3*len(controls))[:, None], False)
        sweep(np.array([.61, .86, 1.08])[:, None], True)

    def collar(self, points, normals, texture, faces):
        x, y, z = (points/self.scale+self.origin).T
        # Keep shoulder armour and straps outside the neck opening.
        span = {'guardian': 60, 'dash': 59, 'swat': 62}.get(self.key, np.inf)
        cut = self.hints[-1]
        old = (y < cut) & (abs(x-self.origin[0]) < span)
        if self.key == 'scout':
            # Remove the lower arc of the old ponytail behind the scarf.
            old |= (z < 506) & (y < 245)
        # Leave the scarf on the shoulders. Cut any bridges to the old tail.
        keep = faces[~old[faces].all(axis=1)]
        # Fold the exposed rim inward, underneath the new neck.
        edge = np.intersect1d(np.flatnonzero(old), keep)
        points = points.copy()
        px, _, pz = points[edge].copy().T
        neck_depth = (self.rows[-1][2]+self.rows[-1][3])*.5
        neck_z = self.scale[2]*(neck_depth-self.origin[2])
        radius = np.hypot(px, pz-neck_z)
        taper = np.minimum(1, .034 / np.maximum(.001, radius))
        if self.key in ('guardian', 'dash', 'swat'):
            # A blade of shoulder armour ending above the collar retains
            # its own silhouette, independently of the neck opening.
            taper = np.where(abs(px) > .104, .95, taper)
        # Keep the medic's backpack separate from the collar at the rear.
        if self.key == 'rescue':
            taper = np.where(z[edge] < 615, .97, taper)
        points[edge, 0] = px*taper
        points[edge, 1] = (cut-4+np.abs(px)*26-self.origin[1])*self.scale[1]
        points[edge, 2] = neck_z+(pz-neck_z)*taper
        if self.key == 'research':
            # Round the strap into the shoulder instead of flattening it.
            points[edge, 1] += np.minimum(.019, (pz-neck_z)**2*.42)
        # The old profile camera projected the face onto both pauldrons.
        # Localise each spike to the actual shoulder in the profile view.
        if self.key == 'guardian':
            h, w = self.fix.shape[:2]
            u = texture[keep, 0].mean(1)*w
            region = (u > 520) & (u < 755) & (y[keep].mean(1) < 123)
            region &= np.abs(x[keep].mean(1)-self.origin[0]) > 56
            ids, local = np.unique(keep[region], return_inverse=True)
            keep[region] = local.reshape(-1, 3)+len(points)
            sy = np.interp(y[ids], [34, 76, 123], [68, 88, 123])
            sx = 587 + (sy-68)*(.17+np.clip((z[ids]-637)/170, -.36, .31))
            tex = self.fix[sy.astype(int), sx.astype(int)]
            texture = np.vstack([texture, (tex+.5)/[w, h]])
            points = np.vstack([points, points[ids]])
            normals = np.vstack([normals, normals[ids]])
        used, remap = np.unique(keep, return_inverse=True)
        return points[used], normals[used], texture[used], remap.reshape(-1, 3)

    def rebuild(self, body):
        self.parts.append(body)
        self.head()
        if self.key in TAILS:
            self.ponytail()
        offsets = np.r_[0, np.cumsum([len(p[0]) for p in self.parts])]
        arrays = [np.vstack([p[k] for p in self.parts]).astype('<f4') for k in range(3)]
        indices = np.vstack([part[3]+off for part, off in zip(self.parts, offsets)])
        assert indices.max() < 65535 and all(np.isfinite(a).all() for a in arrays)
        assert np.allclose(np.linalg.norm(arrays[1][len(body[0]):], axis=1), 1)
        assert np.all((arrays[2] >= 0) & (arrays[2] <= 1))
        return (*arrays, indices.astype('<u2').reshape(-1))


def rebuild(key, dest):
    source = (FORGE / (key+'.glb')).read_bytes()
    size = struct.unpack_from('<I', source, 12)[0]
    gltf = json.loads(source[20:20+size])
    buf = memoryview(source)[size+28:]
    views = gltf['bufferViews']
    def read(index):
        view = views[index]
        start = view['byteOffset']
        return buf[start:start+view['byteLength']]
    prim = gltf['meshes'][0]['primitives'][0]
    assert (prim['attributes'], prim['indices']) == ({'POSITION': 0, 'NORMAL': 1, 'TEXCOORD_0': 2}, 3)
    assert [a['componentType'] for a in gltf['accessors']] == [5126, 5126, 5126, 5123]
    counts = gltf['accessors']
    # Save the boundary so another pass replaces only the generated part.
    extra = gltf['asset'].setdefault('extras', {})
    previous = extra.get('bodyCounts')
    original = previous or [counts[0]['count'], counts[3]['count']]
    attrs = [np.frombuffer(read(i), '<f4').reshape(-1, n)[:original[0]] for i,n in enumerate((3,3,2))]
    indices = np.frombuffer(read(3), '<u2')[:original[1]].reshape(-1, 3)
    portrait = Portrait(key)
    body = (*attrs, indices) if previous else portrait.collar(*attrs, indices)
    extra['bodyCounts'] = [len(body[0]), body[3].size]
    rebuilt = portrait.rebuild(body)
    image = read(gltf['images'][0]['bufferView'])
    data = bytearray()
    for i, array in enumerate(rebuilt):
        views[i].update(byteOffset=len(data), byteLength=array.nbytes)
        counts[i]['count'] = len(array)
        data.extend(array.tobytes())
        data.extend(bytes(-len(data) % 4))
    counts[0].update(min=rebuilt[0].min(0).tolist(), max=rebuilt[0].max(0).tolist())
    views[4]['byteOffset'] = len(data)
    data.extend(image)
    gltf['buffers'][0]['byteLength'] = len(data)
    data.extend(bytes(-len(data) % 4))
    meta = json.dumps(gltf, separators=(',', ':')).encode()
    meta += b' ' * (-len(meta) % 4)
    head = struct.pack('<4sIII4s', b'glTF', 2, 28+len(data)+len(meta), len(meta), b'JSON')
    (dest / (key+'.glb')).write_bytes(head + meta + struct.pack('<I4s', len(data), b'BIN\0') + data)
    print(key, len(rebuilt[0]), len(rebuilt[3])//3)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=FORGE)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name in HEADS:
        rebuild(name, args.out)
