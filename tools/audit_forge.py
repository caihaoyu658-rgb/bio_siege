"""Render four genuine views of each Blender GLB, without equipment FX or poses."""
import json,subprocess,sys,base64
import numpy as np,cv2
from pathlib import Path
from playwright.sync_api import sync_playwright
from silhouettes import actors,weapons,root
dest=root/'docs/turnarounds/renders'
dest.mkdir(exist_ok=True)
subprocess.run(['node','-e',"""require('esbuild').buildSync({stdin:{contents:`
import * as T from 'three'
import {fetchArt,asset} from './src/forge'
const r=new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true})
r.setSize(1440,720)
document.body.append(r.domElement)
const scene=new T.Scene()
scene.background=new T.Color(0x122133)
const sun=new T.DirectionalLight(0xfff0e6,1.7)
sun.position.set(2,3,5)
scene.add(new T.HemisphereLight(0xfffcff,0xabb2de,1.25),sun)
window.inspect=async (k,person,mask=false)=>{
 scene.background.set(mask?0:0x122133)
 scene.overrideMaterial=mask?new T.MeshBasicMaterial({color:0xffffff,side:T.DoubleSide}):null
 await fetchArt([k])
 const mesh=asset(k)
 const b=new T.Box3().setFromObject(mesh)
 mesh.position.sub(b.getCenter(new T.Vector3()))
 const g=new T.Group()
 g.add(mesh);scene.add(g)
 const size=b.getSize(new T.Vector3())
 const h=person?Math.max(1.99,size.x*2.13):Math.max(.58,size.y*1.13,size.x*1.12)
 const w=person?h*.5:h*2
 const cam=new T.OrthographicCamera(-w/2,w/2,h/2,-h/2,.01,20)
 cam.position.set(0,0,4)
 r.setScissorTest(true)
 for(let i=0;i<4;i++){
   const rect=person?[360*i,0,360,720]:[720*(i%2),360*(1-Math.floor(i/2)),720,360]
   r.setScissor(...rect); r.setViewport(...rect)
   g.rotation.set(person?0:[0,Math.PI/2,0,.3][i],(person?[1,.5,0,.79]:[.5,.5,1.5,.68])[i]*Math.PI,0)
   r.render(scene,cam)
 }
 scene.remove(g)
 mesh.material.dispose()
 if(mask){
    scene.overrideMaterial.dispose()
    return r.domElement.toDataURL().split(',')[1]
 }
}
`,resolveDir:process.cwd()},outfile:'../tools/preview/audit.js',bundle:true})"""],cwd=root/'client',timeout=20,check=True)
def overlap(mask,reference):
    y,x=np.where(mask)
    tile=mask[y.min():y.max()+1,x.min():x.max()+1]
    ratio=tile.shape[0]/reference.shape[0]
    nh,nw=reference.shape
    # Scale along height (character) or length (prop), keeping the rendered aspect.
    w=max(1,round(tile.shape[1]/ratio))
    target=cv2.resize(tile.astype('uint8'),(w,nh),interpolation=cv2.INTER_AREA)>0
    def center(m):
        delta=max(w,nw)-m.shape[1]
        return np.pad(m,((0,0),(delta//2,delta-delta//2)))
    a,b=center(target),center(reference)
    def score(c):return np.count_nonzero(c&b)/np.count_nonzero(c|b)
    return round(max(score(a),score(a[:,::-1]),score(a[::-1]),score(a[::-1,::-1]))*100,1)

scores={}
with sync_playwright() as pw:
    b=pw.chromium.launch(channel='chrome',args=['--enable-unsafe-swiftshader'])
    p=b.new_page(viewport={'width':1440,'height':720})
    def route(r):
        if r.request.url.endswith('html'):
            r.fulfill(content_type='text/html',body='<body style="margin:0"></body>')
        else:r.fulfill(path=str(root/'client/public'/r.request.url.split('local.test/')[1]))
    p.route('**/*',route)
    p.goto('http://local.test/check.html')
    p.add_script_tag(path=str(root/'tools/preview/audit.js'))
    for k in sys.argv[1:] or actors+weapons:
        p.evaluate('args=>inspect(...args)',[k,k in actors])
        p.screenshot(path=str(dest/(k+'.jpg')),type='jpeg',quality=94)
        raw=p.evaluate('args=>inspect(...args)',[k,k in actors,True])
        mask=cv2.imdecode(np.frombuffer(base64.b64decode(raw),np.uint8),0)>127
        with np.load(root/'tools/preview/measurements'/(k+'.npz')) as data:
            scores[k]=[]
            for i,ref in enumerate(['front','side','back']):
                tile=mask[:,360*i:360*(i+1)] if k in actors else mask[360*(i//2):360*(i//2+1),720*(i%2):720*(i%2+1)].T
                scores[k].append(overlap(tile,data[ref]))
            print(k,scores[k])
    b.close()
if len(scores)==len(actors+weapons):
    (dest.parent/'outlines.js').write_text('const outlines = '+json.dumps(scores,indent=1),encoding='utf8')
