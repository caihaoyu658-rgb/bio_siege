"""离线加载真实 GLB，检查不同角色、姿势和视角下的握点与枪口。"""
from pathlib import Path
import subprocess

from playwright.sync_api import sync_playwright

CLIENT = Path(__file__).resolve().parents[1] / 'client'
CHECK = """
import * as T from 'three'
import {fetchArt} from './src/forge'
import {Actor, ModelFactory} from './src/actors'
import {Arsenal} from './src/arsenal'
import {sight} from './src/optics'
import {Assets} from './src/assets'
import {mainWrist, bladeWrist, offWrist} from './src/grip'
import {bladeNames} from './src/heroBlades'
import {HUMAN, ZOMBIE, F_CROUCH, F_GROUND, F_RELOAD} from './src/types'
import weapons from '../shared/weapons.json'
import zombies from '../shared/zombies.json'
import rules from '../shared/rules.json'

const factory = new ModelFactory(new Assets(), weapons)
const heroes = Object.keys(rules.heroes.classes)
const humans = ['swat', 'scout', 'research', 'rescue', ...heroes]

function checkProjection() {
  const arsenal = new Arsenal(weapons, factory, {}, rules, {})
  const view = new T.PerspectiveCamera(56, 1.6, .01, 10)
  const camera = new T.PerspectiveCamera(80, 1.6, .06, 500)
  camera.position.set(6, 5, -2)
  camera.rotation.set(-.21, .77, -.04, 'YXZ')
  camera.updateMatrixWorld()
  view.add(arsenal.group)
  let count = 0
  for (const id of weapons.order) {
    if (weapons.weapons[id].slot === 'melee') continue
    arsenal.restore(id)
    const model = arsenal.models[id]
    for (const zoom of [0, .45, 1]) {
      arsenal.zoomK = zoom
      camera.fov = 80 / arsenal.zoomFactor
      camera.updateProjectionMatrix()
      arsenal.animate(1/60, .71, {mouseDX:11,mouseDY:-3}, {onGround:true,horizontalSpeed:3})
      const actual = arsenal.muzzle(new T.Vector3(), view, camera).project(camera)
      const anchor = new T.Vector3().fromArray(model.userData.muzzle)
      const expected = model.localToWorld(anchor).project(view)
      if (!(Math.hypot(actual.x-expected.x, actual.y-expected.y) < 1e-6))
        throw Error('枪口投影不一致 ' + id + ' ' + zoom)
      count++
    }
  }
  arsenal.dispose()
  return count
}

function checkOptics(){
  const arsenal = new Arsenal(weapons, factory, {}, rules, {})
  const scoped = ['yanlong','leilong','tianlong','dmr','carbine','sniper']
  const sights = new Set()
  const v = new T.Vector3()
  const ctrl = {onGround:true,horizontalSpeed:0}
  for(const id of weapons.order){
    if(weapons.weapons[id].slot==='melee') continue
    const expect = scoped.includes(id)
    for(const [key,toggle] of [['KeyF',false],['Mouse2',false],['Mouse2',true]]){
      arsenal.restore(id)
      for(let i=0; i<34; i++){
        const input={wheel:0,mouseDX:0,mouseDY:0,held:k=>k===key && i<16,hit:k=>k===key && i===0}
        arsenal.update(1/60,i/60+1,input,ctrl,i<24,v,v,v,toggle)
        if(i===15 || (toggle && i===23)){
          if (arsenal.scoped!==expect || arsenal.group.visible===expect || (arsenal.zoomFactor>1)!==expect)
            throw Error('开镜状态错误 '+id+'/'+key)
        }
      }
      if(arsenal.zoomFactor!==1 || !arsenal.group.visible) throw Error('退镜失败 '+id)
    }
    if(expect){
      const svg=sight(id,weapons.weapons[id].zoom)
      if(!svg.includes('<svg'))throw Error('瞄具未绘制 '+id)
      sights.add(svg)
    }
  }
  if(sights.size!==scoped.length)throw Error('缺少独立镜面')
  arsenal.dispose()
  return sights.size
}

function checkBlades(melee) {
  const kit = {...weapons, order:['leilong','chilong',melee]}
  const arsenal = new Arsenal(kit, factory, {}, rules, {[melee]:melee+'_1'})
  const camera = new T.PerspectiveCamera(56, 16/9, .01, 10)
  camera.add(arsenal.group)
  const standard = arsenal.models[melee]
  const meshes = new Set()
  const p = new T.Vector3()
  let smallestGap = Infinity
  for (const id of ['', ...heroes]) {
    arsenal.setHero(id)
    if (id) {
      arsenal.switchTo('leilong', 0)
      arsenal.restore('chilong')
      arsenal.refill(true)
    } else arsenal.restore(melee)
    const knife = arsenal.models[melee]
    if (arsenal.current !== melee || !knife.visible || (knife.userData.heroId || '') !== id)
      throw Error('第一人称切刀失败 ' + id)
    if (id && (knife.name !== bladeNames[id] || !knife.name))
      throw Error('英雄刀名错误 ' + id)
    if (Object.values(arsenal.models).some(m => m.visible && m !== knife))
      throw Error('出现了额外的武器 ' + id)
    const metal = knife.children[0]
    meshes.add(metal.geometry)
    arsenal.animate(1/60, 0, {mouseDX:0,mouseDY:0}, {onGround:true,horizontalSpeed:0})
    camera.updateMatrixWorld()
    const pos = metal.geometry.attributes.position
    for (let i=0; i<pos.count; i++) {
      p.fromBufferAttribute(pos,i).applyMatrix4(metal.matrixWorld).project(camera)
      const gap = Math.hypot(p.x,p.y)
      if (!(gap > .065 && p.z > -1 && p.z < 1)) throw Error('刀身遮挡准星或超出深度范围 ' + id)
      smallestGap = Math.min(smallestGap,gap)
    }
  }
  if (meshes.size !== heroes.length + 1) throw Error('英雄共用了刀身几何')
  arsenal.setHero('')
  arsenal.restore(melee)
  if (arsenal.models[melee] !== standard || !standard.visible) throw Error('变身结束后普通刀未恢复')
  arsenal.dispose()
  return {blades:meshes.size, minCrosshairGap:smallestGap}
}

function checkActor(human, style, w) {
  const hero = heroes.includes(human)
  // 故意给英雄一个过时的当前武器字段，第三人称仍应显示短刀。
  const info = {team:HUMAN, id:100, name:'A', hero, heroId:hero?human:'', human,
    w:hero?'rifle':w, zc:'', style, side:'', alive:true}
  const actor = new Actor(info, factory, zombies, rules)
  actor.resetTo(0, 1, 2, -3, .7)
  actor.push(.2, 1, 2, -4, .1, .93, F_GROUND|F_RELOAD)
  actor.push(.4, 1, 2, -5, -.7, -.85, F_GROUND|F_CROUCH)
  actor.push(.7, 1, 2, -6, -1, -.1, F_GROUND)
  const melee = weapons.weapons[w].slot === 'melee'
  if (melee) actor.playAttack(0, style === 'fine' ? 'heavy' : 'light')
  const gun = actor.gun
  const data = gun.userData
  if (data.weaponId !== w || (data.heroId || '') !== info.heroId)
    throw Error('持械错误 ' + human + ' ' + w)
  for (let k = 1; k <= 45; k++) {
    actor.update(k/60, k/60, 1/60, ZOMBIE, new T.Vector3(), false)
    actor.group.updateMatrixWorld(true)
    for (const b of data.support ? [1,3] : [1]) {
      const offset = b === 3 ? offWrist : melee ? bladeWrist : mainWrist
      const hand = new T.Vector3().fromArray(offset)
      if (b === 3) hand.add(new T.Vector3().fromArray(data.support))
      const wrist = actor.body.carry.joints[b].localToWorld(new T.Vector3(0,-.30,0))
      const error = gun.localToWorld(hand).distanceTo(wrist)
      if (!(error < .001)) throw Error([human, style, w, k, b, error].join(' '))
    }
    if (melee) {
      const hand = gun.getObjectByName('GuardHand').getWorldPosition(new T.Vector3())
      const wrist = actor.body.carry.joints[3].localToWorld(new T.Vector3(0,-.30,0))
      if (!(hand.distanceTo(wrist) < .001)) throw Error('持刀时左手脱离前臂 ' + human)
    }
    if (!melee && k === 35) {
      const expected = gun.localToWorld(new T.Vector3().fromArray(data.muzzle))
      const actual = new T.Vector3()
      if (!actor.muzzle(actual) || !(actual.distanceTo(expected) < 1e-5))
        throw Error('第三人称枪口不一致 ' + human + ' ' + w)
    }
  }
  actor.dispose()
  return 45
}

window.check = async () => {
  await fetchArt([...humans, ...weapons.order])
  let frames = 0
  for (const human of humans)
    for (const style of ['fine', 'cute'])
      for (const w of heroes.includes(human) ? ['knife'] : weapons.order)
        frames += checkActor(human, style, w)
  return {frames, projections: checkProjection(), optics:checkOptics(), ...checkBlades('knife'), longya:checkBlades('longya')}
}
"""


def serve(route):
    url = route.request.url
    if url == 'http://local.test/':
        route.fulfill(content_type='text/html', body='<body></body>')
    elif url.startswith('http://local.test/assets/forge/') and url.endswith('.glb'):
        route.fulfill(path=CLIENT / 'public/assets/forge' / url.rsplit('/', 1)[1])
    else:
        route.abort()


if __name__ == '__main__':
    result = subprocess.run(
        ['node', '-e', """
        const stdin = {contents: require('fs').readFileSync(0, 'utf8'), resolveDir: process.cwd()}
        process.stdout.write(require('esbuild').buildSync({stdin, bundle:true, write:false}).outputFiles[0].text)
        """], cwd=CLIENT, input=CHECK.encode(), stdout=subprocess.PIPE, timeout=20, check=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome')
        try:
            page = browser.new_page()
            page.route('**/*', serve)
            page.goto('http://local.test/')
            page.add_script_tag(content=result.stdout.decode())
            page.evaluate("window.check().then(r => window.result = r, e => window.error = String(e)); void 0")
            page.wait_for_function('window.result || window.error', timeout=30000)
            assert not page.evaluate('window.error'), page.evaluate('window.error')
            print(page.evaluate('window.result'))
        finally:
            browser.close()
