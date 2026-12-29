"""Blender 4.3 • volume intersection, surface nets, retopology, UV and GLB export."""
import bpy,bmesh,sys
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[1]
out=root/'client/public/assets/forge'
out.mkdir(exist_ok=True,parents=True)
project=root/'art/blender'
project.mkdir(exist_ok=True,parents=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version=0

def distance(mask):
    # boundary distance in the viewing plane, including narrow negative spaces
    field=mask.astype(np.float32)
    margin=np.pad(mask,1)
    for i in range(1,56):
        margin[1:-1,1:-1]=margin[1:-1,1:-1]&margin[1:-1,:-2]&margin[1:-1,2:]&margin[2:,1:-1]&margin[:-2,1:-1]
        field+=margin[1:-1,1:-1]
    return field

def hull(front,side,person,key):
    n,u=front.shape
    d=side.shape[1]
    # Rounded volume from independent viewing cones. Preserve thin tassels and relief.
    a=distance(front)
    b=distance(side)
    i,j=np.indices(front.shape)
    high=np.where(side,np.arange(d),-1).max(1)
    low=np.where(side,np.arange(d),d).min(1)
    if person:
        weights=np.hanning(13)
        def relax(values):
            smooth=np.convolve(np.pad(values,6,mode='edge'),weights/weights.sum(),'valid')
            return smooth
        low,high=relax(low),relax(high)
    z=np.arange(d)[None,None,:]
    l=low[:,None,None]
    h=high[:,None,None]
    rad=np.maximum((h-l)*.5,1)
    t=(z-(h+l)*.5)/rad
    f=(a[:,:,None]-.35)
    if person:
        height=i/n
        x=abs(j/u-.5)
        # Limbs occupy separate rounded volumes; recess the cloth behind the knees.
        ramp=lambda a:np.clip(a,0,1)
        arm=(ramp((height-.175)*15)*ramp((.56-height)*23)*ramp((x-.215)*10))[:,:,None]
        hip=.83 if key in ['shade','overdrive'] else .48
        legs=(ramp((height-hip)*11)*ramp((.425-x)*12))[:,:,None]
        depth=np.sqrt(np.clip(f/(rad*.82),0,1))
        dep=1-.23*legs-.43*arm
        target=.08*arm+.2*legs
        if key in ['rescue','research']:target+=.12
        # For slim profiles let the deepest point of each section touch the
        # profile contour. Separate fitted clothing from free-hanging capes.
        projected=depth*dep
        if key in ('hunter','ripper','hook','butcher','brute','scout','dash','swat','shade'):
            limit=projected.max(1,keepdims=True)
            projected=np.minimum(1.06,projected/np.maximum(.23,limit))
            target*=.18
            if key=='dash':
                crown=ramp((.18-height)*14)[:,:,None]
                projected=projected*(1-crown)+depth*dep*crown
        shell=(np.abs(t-target)<projected)&(f>0)
        cape=(height>.32)&(height<.90)&(x>.08)
        if key in ['guardian','dash','swat','rescue','research','overdrive','shade','brute']:
            cloth=-.63-.15*np.sin(18*j/u)[:,:,None]**2
            shell|=cape[:,:,None]&(t<cloth+.16)&(t>cloth-.26)&(f>0)
        volume=shell & (b[:,None,:]>0)
        # Smooth in three dimensions before contouring to merge narrow gaps.
        density=volume.astype(np.float32)
        for _ in range(2):
            for axis in (0,1,2):
                density=.5*density+.25*(np.roll(density,1,axis)+np.roll(density,-1,axis))
        cutoff=.138 if key in ('hunter','ripper','hook','brute','shade') else .29
        volume=(density>.405)|(volume&(density>cutoff))
    else:
        # The top view controls each station's side lobes, openwork and taper.
        volume=(f>0)&(b[:,None,:]>0)&(t*t+np.exp(-f/np.maximum(1,rad*.29))<1.07)
        density=volume.astype(np.float32)
        for axis in (0,1,2):
            density=.5*density+.25*(np.roll(density,1,axis)+np.roll(density,-1,axis))
        volume=(density>.45)|(volume&(density>.235))
    return np.pad(volume,2)

def surface(volume):
    # Dual grid. One vertex per mixed cell, connected around each crossing edge.
    s=np.array(volume.shape)
    addresses=np.arange(volume.size).reshape(volume.shape)
    strides=np.array([s[1]*s[2],s[2],1])
    polygons=[]
    for axis in range(3):
        ids=addresses.take(np.arange(s[axis]-1),axis=axis)[np.diff(volume,axis=axis)]
        da,db=strides[(axis+1)%3],strides[(axis+2)%3]
        polygons.append(ids[:,None]-np.array([0,da,da+db,db]))
    verts,faces=np.unique(np.vstack(polygons),return_inverse=True)
    points=np.stack(np.unravel_index(verts,volume.shape),1).astype(float)-1.5
    return points,faces.reshape(-1,4)

def build(key):
    with np.load(root/'tools/preview/measurements'/f'{key}.npz') as data:
        front,side,back=data['front'],data['side'],data['back']
        fix,bounds,human,name=data['uvfix'],data['bounds'],bool(data['human']),str(data['name'])
    n,u=front.shape
    d=side.shape[1]
    v,faces=surface(hull(front,side,human,key))
    if human:
        pts=np.stack([u/2-v[:,1],v[:,2]-d/2,n-v[:,0]],1)*1.86/n
    else:
        pts=np.stack([d/2-v[:,2],n*.73-v[:,0],u*.48-v[:,1]],1)/n
    mesh=bpy.data.meshes.new(key)
    mesh.from_pydata(pts.tolist(),[],faces.tolist())
    ob=bpy.data.objects.new(key,mesh)
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.objects.active=ob
    ob.select_set(True)
    bm=bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm,faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    smooth=ob.modifiers.new('Rounded contour','SMOOTH')
    smooth.factor=.78
    smooth.iterations=4 if human else 3
    bpy.ops.object.modifier_apply(modifier=smooth.name)
    mod=ob.modifiers.new('Adaptive topology','DECIMATE')
    budget=16000 if human else 13500 if key in ('yanlong','blackgold','tianlong','sunshield','glaive','orb') else 8500
    mod.ratio=min(1,budget/(2*len(mesh.polygons)))
    bpy.ops.object.modifier_apply(modifier=mod.name)
    mesh.validate(clean_customdata=True)
    mesh.update()
    uv=mesh.uv_layers.new(name='Turnaround')
    xyz=np.empty(len(mesh.vertices)*3,dtype=np.float32)
    mesh.vertices.foreach_get('co',xyz)
    x,y,z=xyz.reshape(-1,3).T*n/(1.86 if human else 1)
    if human:A,B,C=.5-x/u,1-z/n,.5+y/d
    else:A,B,C=.48-z/u,.73-y/n,.5-x/d
    if not len(mesh.polygons):
        raise ValueError(f'Empty volume for {key}')
    else:
        # Average adjacent normals before choosing UV islands on curved plates.
        vn=np.empty(len(mesh.vertices)*3,dtype=np.float32)
        mesh.vertices.foreach_get('normal',vn)
        indices=np.array([l.vertex_index for l in mesh.loops])
        starts=np.cumsum([0]+[p.loop_total for p in mesh.polygons][:-1])
        nx,ny,nz=np.add.reduceat(vn.reshape(-1,3)[indices],starts,axis=0).T
        if human:
            threshold=1.26 if key in ('hunter','ripper') else .84
            mode=np.where(abs(nx)>abs(ny)*threshold,1,np.where(ny<0,2,0))
        else:
            mode=np.where(abs(nz)>abs(nx)*1.12,1,np.where(nx>0,2,0))
    modes=np.repeat(mode,[p.loop_total for p in mesh.polygons])
    vert=np.array([l.vertex_index for l in mesh.loops])
    l,t,r,b=bounds[modes].T
    if human:
        X=np.where(modes==1,C[vert],np.where(modes==2,1-A[vert],A[vert]))
        Y=B[vert]
    else:
        # Select reversed opposite view by the better matching cross section.
        test=back[:,np.linspace(0,back.shape[1]-1,u).astype(int)]
        rev=(front==test[::-1]).sum()>(front==test).sum()
        X=np.where((modes==2)&rev,1-B[vert],B[vert])
        Y=np.where(modes==1,C[vert],A[vert])
    H,W=fix.shape[:2]
    px=(l+(r-l)*X).astype(int).clip(0,W-1)
    py=(t+(b-t)*Y).astype(int).clip(0,H-1)
    xx,yy=fix[py,px].T
    coords=np.stack([(xx+.5)/W,1-(yy+.5)/H],1).astype(np.float32)
    uv.data.foreach_set('uv',coords.ravel())
    mesh.polygons.foreach_set('use_smooth',np.ones(len(mesh.polygons),dtype=bool))
    mat=bpy.data.materials.new(key)
    mat.use_nodes=True
    tex=mat.node_tree.nodes.new('ShaderNodeTexImage')
    tex.image=bpy.data.images.load(str(root/'docs/turnarounds'/f'{name}.png'))
    tex.image.pack()
    mat.node_tree.links.new(tex.outputs[0],mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'])
    mesh.materials.append(mat)
    mesh.validate(clean_customdata=True)
    mesh.update()
    bpy.ops.export_scene.gltf(filepath=str(out/(key+'.glb')),export_format='GLB',use_selection=True,export_animations=False,export_image_format='AUTO')
    ob.select_set(False)
    print('BUILT',key,len(mesh.polygons),flush=True)
    return ob

if __name__=='__main__':
    args=sys.argv[sys.argv.index('--')+1:]
    for i,key in enumerate(args[1:]):
        obj=build(key)
        obj.location=(i%5*2, i//5*2,0)
    bpy.ops.wm.save_as_mainfile(filepath=str(project/(args[0]+'.blend')),compress=True)

