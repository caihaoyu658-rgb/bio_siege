"""Read sheet measurements and UV correspondences. Does not rewrite the concept images."""
import cv2,numpy as np, sys
from scipy import ndimage as ndi
from silhouettes import actors,weapons,root,scan
out=root/'tools/preview/measurements'
out.mkdir(exist_ok=True,parents=True)

def measure(k):
    human=k in actors
    name=k if human or k in ['orb','glaive','sunshield'] else k+'-v2'
    if not (root/'docs/turnarounds'/f'{name}.png').exists():name=k
    m,bands=scan(name)
    if human:
        if k=='ripper': bands=[(12,436),(436,695)]+bands[1:]
    else:
        v=m.sum(1)
        runs=ndi.find_objects(ndi.label(v>6)[0])
        bands=[(s.start,s.stop) for s, in runs if s.stop-s.start>25]
        if len(bands)!=4:
            edges=[0]
            for i in [1,2,3]:
                a,b=int(len(v)*(i/4-.115)),int(len(v)*(i/4+.115))
                x=np.arange(a,b)
                edges.append(x[np.argmin(ndi.gaussian_filter1d(v.astype(float),2)[a:b]+abs(x-len(v)*i/4)*.13)])
            edges.append(len(v))
            bands=list(zip(edges,edges[1:]))
    # local axes: axial coordinate v down the body, or along a prop, u transverse.
    bounds=[]
    for a,b in bands:
        yy,xx=np.where(m[:,a:b] if human else m[a:b])
        if human: xx+=a
        else: yy+=a
        bounds.append([xx.min(),yy.min(),xx.max()+1,yy.max()+1])
    print(k,m.shape,bands,flush=True)
    if k=='sunshield':bounds=[bounds[i] for i in [1,0,3,2]]
    if k=='orb':bounds=[bounds[i] for i in [0,1,2,3]]
    n=202 if human else 250
    samples=[]
    for j,(x,y,r,b) in enumerate(bounds[:3]):
        tile=m[y:b,x:r]
        if not human:tile=tile.T
        w=round(n*tile.shape[1]/tile.shape[0])
        mask=ndi.map_coordinates(tile.astype(float),np.mgrid[0:tile.shape[0]-1:complex(n),0:tile.shape[1]-1:complex(w)],order=1)>.36
        if not human and j==1 and w>n*.39: print('CHECK width',k,w)
        samples.append(mask)
    # Atlas safety margin avoids sampling chroma key along silhouettes.
    safe=ndi.binary_erosion(m,iterations=4)
    ys,xs=ndi.distance_transform_edt(~safe,return_distances=False,return_indices=True)
    uvfix=np.stack([xs,ys],-1).astype(np.int16)
    np.savez(out/(k+'.npz'),front=samples[0],side=samples[1],back=samples[2],uvfix=uvfix,
             bounds=bounds,name=name,human=human)
for k in sys.argv[1:] or actors+weapons:
    measure(k)

