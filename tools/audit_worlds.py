"""Capture arena geometry and the Blender embellishments together in WebGL."""
from pathlib import Path
import subprocess,os
root=Path(__file__).resolve().parents[1]
os.chdir(root)
dest=root/'docs/turnarounds/renders'
dest.mkdir(exist_ok=True)
(root/'tools/preview').mkdir(exist_ok=True)
subprocess.run(['node','-e',"""const esbuild=require('esbuild')
esbuild.buildSync({stdin:{contents:`
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js'
import {World} from './src/world'
import {Assets} from './src/assets'
import {fetchArt} from './src/forge'
import * as T from 'three'
const scene=new T.Scene(),renderer=new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true}),camera=new T.PerspectiveCamera(65,800/450,.04,500)
renderer.setSize(1600,900)
renderer.toneMapping=T.ACESFilmicToneMapping
document.body.append(renderer.domElement)
const assets=new Assets()
let world
let envMap
window.preview=async d=>{
 if(world)world.dispose(scene)
 await fetchArt([d.id])
 await assets.load(d.mats,2,()=>{})
 if(d.id==='tideport' && !envMap){
   const probe=new T.PMREMGenerator(renderer)
   envMap=probe.fromScene(new RoomEnvironment(),.04).texture
   probe.dispose()
 }
 scene.environment=d.id==='tideport'?envMap:null
 scene.environmentIntensity=d.env.envIntensity??.16
 world=new World(d,assets,scene,renderer)
 world.update(2.1)
 camera.position.set(11,7,15)
 if(d.id==='solstice') camera.position.set(4,7,18)
 if(['forge','astral','crown'].includes(d.id))camera.position.set(6,8,22)
 camera.lookAt(0,4.6,0)
 renderer.shadowMap.enabled=!!d.env.shadows
 renderer.shadowMap.type=T.PCFSoftShadowMap
 const views=d.id==='tideport' ?
    [[-9.4,12,44.6],[-7,5.64,-4],[17.2,1.37,11.5],[-26,1.62,-11]] :
    [camera.position.toArray(),[-3,7,-20],[19,10,-7],[0,27,8]]
 const portAim=[[-3.2,12.5,0],[2,6,2],[16,2,-3],[-33,1.6,-.7]]
 renderer.setScissorTest(true)
 views.forEach(([x,y,z],i)=>{
   const rect=[800*(i%2),450*(1-Math.floor(i/2)),800,450]
   renderer.setViewport(...rect);renderer.setScissor(...rect)
   camera.position.set(x,y,z)
   camera.fov=d.id==='tideport' ? [58,76,76,75][i] : 65
   camera.updateProjectionMatrix()
   if(d.id==='tideport') camera.lookAt(...portAim[i])
   else camera.lookAt(0,i===3 ? 0 : 4.6,0)
   renderer.render(scene,camera)
 })
 return renderer.info.render.calls
}
`,resolveDir:process.cwd()},outfile:'../tools/preview/audit-world.js',bundle:true})"""],cwd=root/'client',timeout=20,check=True)
from playwright.sync_api import sync_playwright

import json, sys
with sync_playwright() as pw:
    b=pw.chromium.launch(channel='chrome',args=['--enable-unsafe-swiftshader'])
    p=b.new_page(viewport={'width':1600,'height':900})
    p.on("pageerror",lambda exc: print(exc))
    p.on("console",lambda msg:print(msg.text) if msg.type=='error' else None)
    def route(r):
        if r.request.url.endswith('html'):
            r.fulfill(content_type='text/html',body='<body style="margin:0"></body>')
        else:
            r.fulfill(path='client/public/'+r.request.url.split('local.test/')[1])
    p.route("**/*",route)
    p.goto('http://local.test/show.html')
    p.add_script_tag(path='tools/preview/audit-world.js')
    for key in sys.argv[1:] or json.loads((root/'shared/maps/index.json').read_text('utf8')):
        data=json.loads(Path("shared/maps/"+key+".json").read_text('utf8'))
        print(key,p.evaluate("async d=>preview(d)",data))
        p.screenshot(path=str(dest/(key+'.jpg')),type='jpeg',quality=95)
    b.close()
