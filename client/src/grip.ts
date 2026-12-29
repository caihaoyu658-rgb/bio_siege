import * as T from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
import type { Swing } from './types'
import {chassis} from './forge'

export const isBlade=(id:string)=>id==='knife'||id==='longya'

type Point = [number, number, number]
// 每件模型按自己的侧视轮廓定位。length 为实物全长（米），其余位置为导出模型
// 的 Y/Z 坐标（千分之一全长）。左手原点在护木下缘，枪口取膛线中心。
interface Profile {
  length: number
  grip: [number, number]
  muzzle: number
  support?: [number, number]
  stock?: number
  width?: number
  tilt?: number
}
const profiles: Record<string, Profile> = {
  rifle:    { length:.64,  grip:[-112,  66], muzzle:  48, support:[ -54,-474], stock:  38, width:44 },
  smg:      { length:.54,  grip:[ -98, -10], muzzle:  40, support:[ -42,-490], stock:  33, width:34 },
  shotgun:  { length:.665, grip:[-112, 106], muzzle:  44, support:[-174,-394], stock:  36, width:50 },
  sniper:   { length:1.09, grip:[ -46,  36], muzzle:  23, support:[ -36,-308], stock:   0, width:36 },
  mg:       { length:.765, grip:[-110,  68], muzzle:  -4, support:[-129,-426], stock:   3, width:51 },
  carbine:  { length:.91,  grip:[ -45, -63], muzzle:  28, support:[ -15,-411], stock: -10, width:32 },
  pulse:    { length:.607, grip:[-116,   7], muzzle:   8, support:[-101,-422], stock:   5, width:44 },
  dmr:      { length:1.023,grip:[ -82,  -3], muzzle:  -6, support:[ -63,-352], stock: -46, width:27 },
  yanlong:  { length:.91,  grip:[ -66, -36], muzzle:  22, support:[ -17,-416], stock: -14, width:42 },
  tianlong: { length:1.148,grip:[ -51, -50], muzzle:  34, support:[  -5,-365], stock:   0, width:32 },
  pistol:   { length:.254, grip:[-109,  85], muzzle: 184, tilt:.28 },
  heavy:    { length:.28,  grip:[ -78, 129], muzzle:  76, tilt:.36 },
  auto:     { length:.28,  grip:[-112, -44], muzzle:  74 },
  knife:    { length:.354, grip:[  22,  43], muzzle:  42 },
}
const fitted = new Map<string,T.BufferGeometry>()

// 天龙沿用原画的云纹和握点。收低一体式短镜座，护木在托手前方收口，
// 留出独立瞄具与长枪管的位置。只修改拟合副本，保留原始模型和 UV。
function shapeTianlong(geometry:T.BufferGeometry,bore:number){
  const pos=geometry.attributes.position
  for(let i=0;i<pos.count;i++){
    const f=-pos.getZ(i), h=pos.getY(i)-bore
    const taper=T.MathUtils.smoothstep(f,.376,.423)
    const mag=T.MathUtils.smoothstep(f,.08,.12)*(1-T.MathUtils.smoothstep(f,.237,.272))
    const y=h>.027 ? .027+(h-.027)*.16 : h+Math.max(0,-h-.051)*mag*.47
    pos.setXYZ(i,pos.getX(i)*(1-.86*taper),bore+y*(1-.84*taper),-f)
  }
  geometry.computeVertexNormals()
}

/** 武器、双手和特效共享同一个以握把为原点的坐标系。 */
export function fitWeapon(group:T.Group, body:T.Mesh, id:string):void {
  const p=profiles[id], [y,z]=p.grip, unit=p.length/1000
  let geometry=fitted.get(id)
  if(!geometry){
    geometry=body.geometry.clone()
    geometry.translate(0,-y/1000,-z/1000).scale(p.length,p.length,p.length)
    if(id==='tianlong')shapeTianlong(geometry,(p.muzzle-y)*unit)
    // 轮廓投影曾把弹匣、机匣的宽度延伸到握把，收窄手指环握的区域。
    const pos=geometry.attributes.position
    if(id!=='knife')for(let i=0;i<pos.count;i++){
      const h=pos.getY(i), depth=pos.getZ(i)+h*(p.tilt??.45)
      const influence=(1-T.MathUtils.smoothstep(h,.018,.069)) *
        (1-T.MathUtils.smoothstep(Math.abs(depth),.046,.083))
      const x=pos.getX(i)
      pos.setX(i,T.MathUtils.lerp(x,.025*Math.tanh(x/.025),influence))
    }
    geometry.computeBoundingBox()
    geometry.computeBoundingSphere()
    fitted.set(id,geometry)
  }
  body.geometry=geometry
  const bounds=geometry.boundingBox!, data=group.userData
  data.weaponId=id
  data.front=-bounds.min.z
  data.muzzle=[0,(p.muzzle-y)*unit,bounds.min.z]
  data.sight=bounds.max.y+.009
  if(p.stock!==undefined)data.stock=[0,(p.stock-y)*unit,bounds.max.z]
  if(p.support)data.support=[0,(p.support[0]-y)*unit,(p.support[1]-z)*unit]
  group.add(body)
}

const seam=0x101723, leather=0x212c3a, pad=0x354457, plate=0x526375, trim=0x92a3ac, mint=0x48ebd2
const cloth=new T.MeshStandardMaterial({vertexColors:true,roughness:.68,metalness:.08})
const templates=new Map<string,T.Mesh>()
const up=new T.Vector3(0,1,0)

// 使用毫米绘制手掌、分节手指和指关节护垫。合批后同一副手套只需一次绘制。
class Glove {
  parts:T.BufferGeometry[]=[]
  add(shape:T.BufferGeometry,c:number,at:Point){
    const g=shape.index?shape.toNonIndexed():shape
    g.deleteAttribute('uv')
    g.translate(...at)
    const rgb=new T.Color(c), colors=new Float32Array(g.attributes.position.count*3)
    for(let i=0;i<colors.length;i+=3)rgb.toArray(colors,i)
    g.setAttribute('color',new T.BufferAttribute(colors,3))
    this.parts.push(g)
  }
  oval(c:number,p:Point,size:Point,angle=0){
    this.add(new T.SphereGeometry(1,10,7).scale(...size).rotateX(angle),c,p)
  }
  pad(c:number,p:Point,size:Point,angle=0){
    this.add(new RoundedBoxGeometry(...size,1,4).rotateX(angle),c,p)
  }
  finger(points:Point[],r:number){
    for(let j=1;j<points.length;j++){
      const a=new T.Vector3(...points[j-1]), b=new T.Vector3(...points[j]), dir=b.clone().sub(a)
      const radius=r*(1-.075*(j-1))
      const g=new T.CapsuleGeometry(radius,dir.length(),3,8)
      g.applyQuaternion(new T.Quaternion().setFromUnitVectors(up,dir.normalize()))
      this.add(g,j===1?pad:j===2?leather:seam,a.lerp(b,.5).toArray())
    }
  }
  bake(key:string){
    const g=mergeGeometries(this.parts)!.scale(.001,.001,.001)
    const mesh=new T.Mesh(g,cloth)
    mesh.castShadow=true
    templates.set(key,mesh)
    return mesh.clone()
  }
}

export const mainWrist:Point=[.026,-.021,.056], bladeWrist:Point=[.05,-.05,.01]
export const offWrist:Point=[-.047,-.047,.024]
function shootingHand(tilt:number){
  const key='trigger'+tilt
  if(templates.has(key))return templates.get(key)!.clone()
  const g=new Glove()
  g.oval(leather,[30,-6,14],[22,49,45],-tilt)
  g.oval(leather,[26,-20,51],[36,36,36])
  g.oval(leather,[10,-8,42],[34,38,23],-.36)
  g.pad(pad,[46,-7,12],[14,65,52],-tilt)
  g.pad(plate,[54,-5,12],[5,40,32],-tilt)
  // 食指与其余三指分开，拇指穿过虎口贴在机匣左侧。
  g.finger([[30,24,-6],[31,31,-37],[21,32,-60],[2,32,-55]],10)
  for(let i=0;i<3;i++){
    const h=10-i*22, z=-h*tilt
    g.finger([[32,h,1+z],[27,h,-32+z],[0,h,-43+z],[-23,h,-23+z],[-24,h,9+z]],11.4-i*.35)
    g.pad(plate,[41,h,-17+z],[11,15,22],-.22)
  }
  g.finger([[15,-5,47],[-14,15,35],[-27,25,9],[-25,25,-21]],15)
  g.oval(pad,[-17,10,30],[13,21,21],.4)
  g.pad(plate,[-27,9,29],[5,20,19],.44)
  return g.bake(key)
}

function wrapHand(w:number){
  const key='support'+w
  if(templates.has(key))return templates.get(key)!.clone()
  const g=new Glove(), s=-1, h=0
  g.oval(leather,[s*(w+10),h-10,0],[23,32,51])
  g.oval(leather,[s*43,-42,22],[34,32,37])
  g.oval(leather,[s*18,h-25,0],[35,19,42])
  g.pad(pad,[s*(w+25),h-11,0],[15,41,73],-.23)
  g.pad(plate,[s*(w+33),h-11,3],[7,23,55],-.23)
  g.pad(mint,[s*(w+37),h-11,1],[3,3,30],-.23)
  for(let i=0;i<4;i++){
    const z=-34+i*22, r=11-i*.45
    g.finger([[s*(w+7),h-14,z],[s*7,h-19,z],[-s*w,h-9,z],[-s*(w+8),h+16,z],[-s*(w+4),h+34,z]],r)
    g.pad(pad,[-s*(w+16),h+9,z],[6,18,15])
  }
  g.finger([[-w-6,-17,27],[-w-11,13,8],[-w-12,32,-24],[-w-9,33,-57]],14)
  return g.bake(key)
}

const accents:Record<string,number>={guardian:0xffb037,dash:0x68ecff,overdrive:0xf184ff,falcon:0xff5443}
// 从食指到小指沿握柄依次包覆，指尖向上回扣。拇指越过虎口，止于护手后方。
function knifeHand(hero:string){
  const key='knife:'+hero
  if(templates.has(key))return templates.get(key)!.clone()
  const g=new Glove(), accent=accents[hero]??mint
  g.oval(leather,[26,-9,2],[18,31,45],-.12)
  g.oval(leather,[5,-19,0],[25,14,41],-.08)
  g.oval(leather,[39,-24,8],[23,27,42],.24)
  g.oval(seam,[50,-50,10],[29,30,33])
  g.pad(pad,[45,-14,6],[14,40,60],.14)
  g.pad(plate,[51,-12,9],[6,23,42],.14)
  g.pad(accent,[55,-12,8],[3,3,34],.14)
  for(let i=0;i<4;i++){
    const z=-33+i*20, r=11.4-i*.46, h=hero?0:-Math.max(0,i-1)*1.2
    g.finger([[27,-8,z],[17,h-23,z+1],[-5,h-25,z+2],[-19,h-15,z+2],
      [-21,h+6,z+1],[-15,h+17-i*1.3,z]],r)
    g.pad(pad,[-25,h-7,z+2],[8,19,15],.03)
    g.pad(plate,[-29,h-7,z+2],[3,10,11])
    g.pad(pad,[12,h-29,z+1],[15,7,15])
  }
  g.oval(leather,[27,9,12],[17,17,30],.19)
  g.finger([[34,3,16],[20,22,5],[1,29,-12],[-17,24,-29]],12)
  g.pad(plate,[2,37,-8],[17,7,22],-.12)
  g.pad(accent,[1,41,-8],[11,2,4],-.12)
  return g.bake(key)
}

// 空闲手以手腕为局部原点，虎口朝内。指节逐渐收拢，小指比食指低。
function guardHand(hero:string){
  const key='guard:'+hero
  if(templates.has(key))return templates.get(key)!.clone()
  const g=new Glove(), accent=accents[hero]??mint
  g.oval(seam,[0,0,0],[32,25,29])
  g.oval(leather,[0,1,-36],[41,19,50],.07)
  g.pad(pad,[0,15,-36],[58,14,57],.12)
  g.pad(plate,[0,22,-37],[36,7,38],.12)
  g.pad(accent,[0,26,-37],[26,2,4],.12)
  for(let i=0;i<4;i++){
    const x=29-i*19, z=-72+Math.max(0,i-1)*5, s=1-i*.036
    g.finger([[x,1,z+13],[x,4-i,z],[x+x*.13,5-i*3,z-29*s],
      [x+x*.21,-3-i*5,z-52*s],[x+x*.25,-14-i*6,z-65*s+i*4]],10.2-i*.54)
    g.pad(plate,[x,12-i,z],[13,8,15],.06)
  }
  g.oval(leather,[30,-9,-31],[22,17,31],-.14)
  g.finger([[29,-8,-23],[48,-18,-38],[58,-27,-59],[59,-28,-76]],12.5)
  return g.bake(key)
}

// 手枪的副手扣在主手下方，拇指与枪身平行，滑套后方留空。
function braceHand(){
  if(templates.has('brace'))return templates.get('brace')!.clone()
  const g=new Glove()
  g.oval(leather,[-42,-23,7],[24,37,54],-.36)
  g.oval(leather,[-39,-50,37],[34,31,34])
  g.pad(pad,[-58,-23,4],[16,47,55],.45)
  for(let i=0;i<4;i++){
    const y=-3-19*i, z=-38+i*6
    g.finger([[-45,y,z+21],[-34,y,z],[-11,y,z-14],[16,y,z-12],[33,y,z+1]],10)
    g.pad(plate,[-49,y,z],[10,14,16],-.22)
  }
  g.finger([[-54,-13,1],[-47,13,-22],[-36,22,-60]],12)
  g.pad(plate,[-65,-26,6],[8,27,44],.44)
  g.pad(mint,[-70,-26,6],[3,3,26],.44)
  return g.bake('brace')
}

function sleeve(accent=mint){
  const key='sleeve'+accent
  if(templates.has(key))return templates.get(key)!.clone()
  const g=new Glove()
  const band=(y:number,h:number,a:number,b:number,c:number)=>
    g.add(new T.CylinderGeometry(b,a,h,16),c,[0,y+h/2,0])
  band(-16,80,34,48,leather)
  band(49,320,47,76,pad)
  band(18,49,48,53,seam)
  band(21,7,49,50,plate)
  band(48,5,53,54,accent)
  band(66,11,52,54,plate)
  band(84,85,51,61,leather)
  band(145,17,61,62,seam)
  band(161,5,62,62,trim)
  band(202,35,65,68,leather)
  return g.bake(key)
}

const sleeves=new WeakMap<T.Group,T.Mesh[]>()
const guards=new WeakMap<T.Group,T.Mesh>()
export function addHands(model:T.Group,id:string,withSleeves=true){
  const blade=isBlade(id), p=profiles[chassis(id)]
  const arms:T.Mesh[]=[]
  function attach(hand:T.Mesh,at:Point,wrist:Point){
    hand.position.fromArray(at)
    model.add(hand)
    if(withSleeves){
      const arm=sleeve(accents[hero])
      arm.position.fromArray(wrist).add(hand.position)
      model.add(arm)
      arms.push(arm)
    }
  }
  const hero=model.userData.heroId||''
  attach(blade?knifeHand(hero):shootingHand(p.tilt??.45),[0,0,0],blade?bladeWrist:mainWrist)
  if(blade){
    const guard=guardHand(hero)
    guard.name='GuardHand'
    guards.set(model,guard)
    attach(guard,[0,0,0],[0,0,0])
  }
  if(model.userData.support)attach(wrapHand(p.width!),model.userData.support,offWrist)
  else if(!blade && withSleeves)attach(braceHand(),[0,0,0],[-.039,-.064,.039])
  if(withSleeves)sleeves.set(model,arms)
}

export interface BladeMotion { draw:number; impact:number; follow:number; heavy:boolean }
export function bladeMotion(t:number,s:Swing,heavy:boolean):BladeMotion|undefined{
  if(t<0||t>=s.windup+s.active+s.recovery)return
  const ease=T.MathUtils.smootherstep
  const peak=s.windup+s.active*.5
  const end=s.windup+s.active
  const windup=ease(t,0,s.windup*.88)
  const hit=ease(t,s.windup*.88,peak)
  const slice=ease(t,peak,end+s.recovery*.15)
  return {draw:windup-hit,impact:hit-slice,follow:slice-ease(t,end+s.recovery*.15,end+s.recovery),heavy}
}

const elbow=new T.Vector3(), inverse=new T.Quaternion()
const guardRotation=new T.Euler(), guardTarget=new T.Vector3()
/** 在持刀手的父坐标系中设置左腕，挥刀时左手能独立回收。 */
export function poseGuard(model:T.Group,pivot:T.Group,at:T.Vector3,rx:number,ry:number,rz:number){
  const hand=guards.get(model)
  if(!hand)return
  inverse.copy(pivot.quaternion).invert()
  hand.position.copy(at).sub(pivot.position).applyQuaternion(inverse).divide(pivot.scale)
  hand.quaternion.setFromEuler(guardRotation.set(rx,ry,rz,'YXZ')).premultiply(inverse)
  const sleeve=sleeves.get(model)?.[1]
  if(sleeve)sleeve.position.copy(hand.position)
}
/** 手掌随握把运动，肘部留在镜头下方，挥刀、换弹时袖口始终连在手腕上。 */
export function poseSleeves(root:T.Group,model:T.Group,motion?:BladeMotion){
  const arms=sleeves.get(model)
  if(!arms)return
  if(isBlade(model.userData.weaponId)){
    const retreat=(motion?.impact??0)+(motion?.follow??0)
    const draw=motion?.draw??0
    guardTarget.set(-.222-.046*retreat,-.162-.082*retreat+.025*draw,-.385+.052*retreat-.043*draw)
    poseGuard(model,root,guardTarget,.37+draw*.18,-.59-.08*draw,-.31+retreat*.35)
  }
  inverse.copy(root.quaternion).invert()
  for(let i=0;i<arms.length;i++){
    const arm=arms[i]
    // 正握长柄刀时肘部下沉，为尾锤留出空隙。横切收势时肘部随手腕向内走。
    if(!i && isBlade(model.userData.weaponId)){
      elbow.set(.315-.109*(motion?.follow??0),-.528,-.185)
      arm.scale.x=arm.scale.z=.88
    }else elbow.set(i?-.32:.37,-.46,i?-.15:-.04)
    elbow.sub(root.position)
      .applyQuaternion(inverse).divideScalar(root.scale.x).sub(arm.position)
    arm.scale.y=elbow.length()/.36
    arm.quaternion.setFromUnitVectors(up,elbow.normalize())
  }
}

/** 试装和实战共用镜位，武器本身的轮廓决定瞄准线高度。 */
export function poseWeapon(root:T.Group,model:T.Group,zoom=0){
  const data=model.userData, blade=isBlade(data.weaponId), pistol=!blade&&!data.support
  if(blade){
    const hero=!!data.heroId||data.weaponId==='longya'
    root.position.set(hero?.264:.222,hero?-.136:-.125,hero?-.46:-.39)
    root.rotation.set(hero?.765:.857,hero?.886:1.08,-.23,'YXZ')
    root.scale.setScalar(hero?.91:1.08)
    return
  }
  const scale=pistol?1:.79
  const clearance=data.weaponId==='tianlong'?.052:.013
  const lift=pistol?.153:Math.max(.105+data.muzzle[1]*scale, data.sight*scale+clearance)
  const hipX=pistol?.159:.195
  const depth=pistol?.444:.398
  root.position.set(hipX*(1-zoom),-T.MathUtils.lerp(lift,data.sight*scale,zoom),-depth-.05*zoom)
  root.rotation.set(.031*(1-zoom),.212*(1-zoom),-.095*(1-zoom),'YXZ')
  root.scale.setScalar(scale)
}

/** 同一套主光、环境光与冷色轮廓光用于预览和战斗。 */
export function addWeaponLights(scene:T.Scene){
  const key=new T.DirectionalLight(0xfff1dc,1.6)
  key.position.set(-1,2,1.5)
  const rim=new T.DirectionalLight(0xb2dcff,1.9)
  rim.position.set(.3,.7,-1)
  scene.add(new T.HemisphereLight(0xfffaff,0x99afff,1.1),key,rim)
}
