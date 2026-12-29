"""Measure turnaround silhouettes for Blender. Source atlas pixels remain unchanged."""
from pathlib import Path
import cv2,numpy as np
from scipy import ndimage as ndi
root=Path(__file__).resolve().parents[1]
actors='guardian dash overdrive falcon swat scout rescue research ripper hunter butcher shade hook brute'.split()
weapons='yanlong tianlong rifle smg shotgun pistol heavy auto mg pulse dmr sniper carbine knife sunshield glaive orb'.split()
def scan(name):
    path=root/'docs/turnarounds'/f'{name}.png'
    b,g,r=cv2.split(cv2.imread(str(path)))
    mask=~((r>182)&(b>171)&(g<88))
    person=name in actors
    horizontal=person or name in ('orb','sunshield')
    counts=mask.sum(axis=0 if horizontal else 1)
    runs=ndi.find_objects(ndi.label(counts>4)[0])
    spans=[(a.start,a.stop) for a, in runs if a.stop-a.start>12]
    return mask,spans
if __name__=='__main__':
    for key in actors+weapons:
        if (root/'docs/turnarounds'/f'{key}.png').exists():
            m,s=scan(key)
            print(key,m.shape,s)
