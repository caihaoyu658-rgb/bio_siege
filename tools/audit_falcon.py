"""Render the actual dressed Falcon, including the carry solver and the melee blade."""
import subprocess

from playwright.sync_api import sync_playwright
from smoke_grips import CLIENT, serve

PREVIEW = """
import * as T from 'three'
import {fetchArt} from './src/forge'
import {ModelFactory, updateCarry, disposeCharacter} from './src/actors'
import {Assets} from './src/assets'
import {HUMAN} from './src/types'
import {addWeaponLights, bladeMotion} from './src/grip'
import weapons from '../shared/weapons.json'
import zombies from '../shared/zombies.json'
import rules from '../shared/rules.json'
const factory = new ModelFactory(new Assets(), weapons)
const r = new T.WebGLRenderer({antialias:true, preserveDrawingBuffer:true})
r.toneMapping=T.ACESFilmicToneMapping
document.body.style.margin='0'
document.body.append(r.domElement)
const camera=new T.PerspectiveCamera(24,.75,.1,50)
const scene=new T.Scene()
scene.background=new T.Color(0x112237)
addWeaponLights(scene)
window.preview = async (style, angle, action, time, zoom) => {
  await fetchArt(['falcon'])
  const body=factory.dressed({team:HUMAN,hero:true,heroId:'falcon',human:'swat',style,side:'',id:1},zombies)
  const gun=factory.gun('knife','','falcon')
  const group = new T.Group()
  group.add(body.root,gun)
  scene.add(group)
  body.actions[action ? 'run' : 'idle'].play()
  body.mixer.update(time)
  const swing=action ? bladeMotion(time,rules.knife[action],action==='heavy') : undefined
  if(!updateCarry(body,gun,gun,0,0,swing)) throw Error('missing carry rig')
  group.rotation.y=Math.PI+angle
  camera.position.set(0,zoom?1.45:.94,zoom?2.31:5.03)
  group.updateMatrixWorld(true)
  const [upper,lower]=body.carry.joints
  if (upper.localToWorld(new T.Vector3(0,-.30,0)).distanceTo(lower.getWorldPosition(new T.Vector3()))>.001)
    throw Error('elbow gap')
  r.setSize(900,1200)
  r.render(scene,camera)
  scene.remove(group)
  disposeCharacter(body)
}
"""


def render():
    js = subprocess.run(['node', '-e', """
        const stdin={contents:require('fs').readFileSync(0,'utf8'),resolveDir:process.cwd()}
        process.stdout.write(require('esbuild').buildSync({stdin,bundle:true,write:false}).outputFiles[0].text)
        """], cwd=CLIENT, input=PREVIEW.encode(), stdout=subprocess.PIPE, timeout=20, check=True)
    out = CLIENT.parent/'tools/preview'
    out.mkdir(exist_ok=True)
    gallery = CLIENT.parent/'docs/concepts/renders'
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', args=['--enable-unsafe-swiftshader'])
        page = browser.new_page(viewport={'width':900,'height':1200})
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('console', lambda msg: errors.append(msg.text) if msg.type == 'error' else None)
        page.route('**/*', serve)
        page.goto('http://local.test/')
        page.add_script_tag(content=js.stdout.decode())
        for name,style,angle,action,t,zoom in [
            ('fine','fine',-.32,'',0,False), ('cute','cute',-.32,'',0,False),
            ('close','fine',.43,'',0,True), ('reverse','fine',2.48,'',0,False),
            ('strike','fine',.96,'heavy',.36,False), ('run','fine',-1.05,'light',.23,False)]:
            page.evaluate('args=>preview(...args)',[style,angle,action,t,zoom])
            dest = gallery/f'model-falcon-{name}.png' if name==style else out/f'falcon-{name}.jpg'
            page.screenshot(path=str(dest))
        browser.close()
    if errors:
        raise AssertionError(errors)
    print('Falcon: 6 WebGL poses OK')


if __name__ == '__main__':
    render()

