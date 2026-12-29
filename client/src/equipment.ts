// 大厅、第一人称和场上其他玩家共用一套原创科幻装备。
// 零件先在侧视图上拼好，最后按材质合并。每件装备只有两次绘制，切换时复用几何。
import * as THREE from 'three'
import { finishes } from './paint'
import { dragon } from './dragon'
import {fantasyGear,hasProfile} from './fantasyGear'

import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'

type P = [number, number]
type P3 = [number, number, number]

const ink = 0x15202d, seam = 0x080f1c, graphite = 0x344252, steel = 0x647589
const pearl = 0xd3ddd9, chrome = 0xa9bdc8, acid = 0xaaff39
const shell = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.39, metalness: 0.31 })
const light = new THREE.MeshBasicMaterial({ vertexColors: true, toneMapped: false })

// 本地坐标为前方、高度、右侧。相机中前方是 -Z。
class Parts {
  private opaque: THREE.BufferGeometry[] = []
  private lit: THREE.BufferGeometry[] = []

  add(geometry: THREE.BufferGeometry, color: number, glow = false): void {
    const geo = geometry.index ? geometry.toNonIndexed() : geometry
    geo.deleteAttribute('uv')
    const c = new THREE.Color(color)
    const rgb = new Float32Array(geo.getAttribute('position').count * 3)
    for (let i = 0; i < rgb.length; i += 3) c.toArray(rgb, i)
    geo.setAttribute('color', new THREE.BufferAttribute(rgb, 3))
    const batch = glow ? this.lit : this.opaque
    batch.push(geo)
  }

  panel(color: number, width: number, shape: P[], side = 0, bevel = 2, glow = false): void {
    const geo = new THREE.ExtrudeGeometry(new THREE.Shape(shape.map(([x, y]) => new THREE.Vector2(x, y))), {
      depth: width, bevelEnabled: bevel !== 0, bevelSegments: 1, bevelSize: bevel, bevelThickness: bevel,
    })
    this.add(geo.translate(0, 0, side - width * 0.5), color, glow)
  }

  box(color: number, center: P3, size: P3, angle = 0, glow = false): void {
    this.add(new THREE.BoxGeometry(...size).rotateZ(angle).translate(...center), color, glow)
  }

  ring(color: number, center: P3, radius: number, len: number, glow = false, side = false): void {
    const geo = new THREE.CylinderGeometry(radius, radius, len, 12)
    if (side) geo.rotateX(Math.PI / 2)
    else geo.rotateZ(Math.PI / 2)
    this.add(geo.translate(...center), color, glow)
  }

  joint(color: number, a: P3, b: P3, ra: number, rb: number, sides = 8): void {
    const delta = new THREE.Vector3(...b).sub(new THREE.Vector3(...a))
    const center = delta.clone().multiplyScalar(0.5).add(new THREE.Vector3(...a))
    const geo = new THREE.CylinderGeometry(rb, ra, delta.length(), sides, 1)
    geo.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), delta.normalize()))
    this.add(geo.translate(center.x, center.y, center.z), color)
  }

  build(): THREE.Group {
    const group = new THREE.Group()
    for (const batch of [this.opaque, this.lit]) {
      if (!batch.length) continue
      const geo = mergeGeometries(batch)!
      geo.rotateY(Math.PI / 2).scale(0.001, 0.001, 0.001)
      const mesh = new THREE.Mesh(geo, batch === this.lit ? light : shell)
      mesh.castShadow = batch === this.opaque
      group.add(mesh)
    }
    return group
  }
}

interface Style {
  front: number
  rear: number
  paint: number
  trim: number
  glow: number
}

const styles: Record<string, Style> = {
  rifle:   { front: 580, rear: 280, paint: pearl, trim: 0xff6536, glow: 0x54f9ff },
  smg:     { front: 395, rear: 225, paint: 0x189c9e, trim: pearl, glow: acid },
  shotgun: { front: 680, rear: 300, paint: 0xb92b36, trim: pearl, glow: 0xff9241 },
  sniper:  { front: 902, rear: 318, paint: chrome, trim: 0x1970a4, glow: 0x5bfcff },
  mg:      { front: 736, rear: 314, paint: 0xe69f19, trim: ink, glow: 0xffdf38 },
  carbine: { front: 480, rear: 248, paint: 0x2a6bc7, trim: pearl, glow: 0x5cffff },
  pulse:   { front: 500, rear: 196, paint: 0x7a4dca, trim: pearl, glow: 0xff66ff },
  dmr:     { front: 741, rear: 265, paint: 0x408971, trim: 0xffb64b, glow: 0x73ffc4 },
  pistol:  { front: 218, rear: 59, paint: pearl, trim: 0x2671b6, glow: 0x52ffbd },
  heavy:   { front: 288, rear: 65, paint: 0xdb7424, trim: pearl, glow: 0xffcd44 },
  auto:    { front: 250, rear: 66, paint: 0x228296, trim: pearl, glow: 0x20faff },
}

function primary(p: Parts, id: string, style: Style): void {
  const { front: f, rear: r, paint, trim, glow } = style
  const scoped = id === 'sniper' || id === 'dmr'
  const compact = id === 'smg' || id === 'pulse'
  const wide = id === 'mg' || id === 'shotgun'
  const end = scoped ? f - 238 : wide ? f - 155 : f - 72
  const w = wide ? 94 : 78

  // 轮廓、包边和尾部负空间
  p.panel(ink, 55, [[-r, 23], [-r + 35, 48], [-66, 49], [-25, 0], [-107, -4], [-r + 48, -81], [-r, -84]], 0, 5)
  p.panel(graphite, 67, [[-r - 1, -83], [-r, 22], [-r + 29, 41], [-r + 32, -83]])
  p.panel(paint, 69, [[-r + 36, 29], [-r + 61, 59], [-69, 57], [-48, 6], [-r + 24, 6]])
  p.box(trim, [-r + 61, 32, 0], [18, 54, 76], -0.33)
  p.box(ink, [-r + 37, 15, 0], [8, 23, 78], -0.33)
  p.box(graphite, [-r + 113, 60, 0], [76, 7, 43])
  p.box(seam, [-r + 113, 64, 0], [54, 3, 29])
  for (let i = 0; i < 3; i++) p.box(glow, [-r + 96 + i * 16, 66, 0], [10, 2, 18], 0, true)
  for (let x = -r + 166; x < -76; x += 13) p.box(steel, [x, 62, 0], [7, 5, 57])
  p.panel(graphite, 54, [[-15, -15], [42, -25], [11, -156], [-48, -156]], 0, 4)
  p.box(trim, [-16, -152, 0], [67, 11, 56])
  for (let i = 0; i < 4; i++) p.box(ink, [1 - i * 4, -80 - i * 16, 0], [57, 6, 64], 0.12)
  p.panel(ink, w - 2, [[-78, 27], [-43, 54], [end - 18, 54], [end, 33], [end, -25], [120, -61], [-31, -55]], 0, 5)

  // 中段的能量匣，各型的剪影相互区分
  if (id === 'mg') {
    p.panel(graphite, 149, [[79, -45], [250, -45], [227, -182], [92, -182]], 0, 7)
    p.box(ink, [159, -152, 0], [146, 22, 167])
    p.ring(paint, [156, -115, 0], 51, 168, false, true)
    p.ring(ink, [156, -115, 0], 41, 171, false, true)
    p.ring(glow, [156, -115, 0], 18, 173, true, true)
  } else if (id === 'shotgun') {
    p.panel(graphite, 90, [[117, -39], [201, -97], [456, -97], [526, -27]], 0, 6)
    for (let i = 0; i < 7; i++) p.box(ink, [255 + 26 * i, -72, 0], [13, 45, 108], 0.48)
    p.box(trim, [123, -40, 0], [54, 17, 100], -0.54)
  } else if (id === 'pulse') {
    p.panel(graphite, 62, [[22, -34], [27, -102], [168, -127], [288, -23], [252, -24], [144, -89], [72, -82], [73, -24]])
    p.ring(glow, [151, -44, 0], 29, 69, true, true)
  } else {
    const x = compact ? 92 : 146
    const h = scoped ? -127 : compact ? -202 : -177
    p.panel(graphite, 66, [[x - 44, -27], [x - 26, h], [x + 53, h + 9], [x + 32, -27]], 0, 4)
    p.box(ink, [x + 13, h + 10, 0], [87, 19, 84], 0.12)
    p.box(paint, [x + 13, h + 27, 0], [84, 7, 78], 0.12)
    p.box(seam, [x + 4, -82, 0], [46, 49, 78], 0.13)
    p.box(glow, [x + 4, -82, 0], [10, 33, 80], 0.13, true)
  }

  // 侧面陶瓷护层，能量指示条，铆点和斜切识别纹
  p.panel(paint, w + 4, [[-80, 9], [-56, 49], [167, 49], [122, -29], [3, -30], [-12, -7], [-72, -7]], 0, 5)
  p.panel(ink, w + 18, [[-17, -12], [17, 30], [119, 30], [92, -13]], 0, 1)
  p.box(glow, [49, 7, 0], [56, 7, w + 23], 0, true)
  p.box(trim, [-44, 26, 0], [17, 47, w + 16], -0.53)
  p.ring(steel, [-11, 22, 0], 6, w + 17, false, true)
  p.ring(steel, [127, 34, 0], 5, w + 17, false, true)
  p.panel(id === 'pulse' ? trim : paint, w + 5,
    [[146, -37], [195, 51], [end - 19, 51], [end - 1, 32], [end - 1, -22], [end - 26, -41]], 0, 4)
  p.box(trim, [181, 6, 0], [21, 97, w + 16], -0.51)
  if (id === 'pulse') {
    p.panel(ink, w + 15, [[189, -30], [222, 31], [403, 31], [372, -31]])
    for (let i = 0; i < 5; i++) p.box(glow, [235 + i * 32, 0, 0], [14, 49, w + 23], -0.5, true)
  } else {
    for (let i = 0; i < (compact ? 3 : 5); i++) {
      p.box(ink, [end - 44 - 24 * i, 8, 0], [13, 37, w + 15], -0.52)
    }
    p.box(graphite, [(end + 228) / 2, -17, 0], [end - 254, 10, w + 17])
    p.box(glow, [end - 72, -17, 0], [49, 4, w + 21], 0, true)
  }
  p.box(steel, [(end + 162) / 2, 57, 0], [end - 185, 10, 43])
  for (let i = 180; i < end - 14; i += 22) p.box(ink, [i, 63, 0], [14, 7, 49])
  if (id === 'shotgun') {
    for (const v of [-21, 26]) p.ring(steel, [(end + f) / 2, v, 0], 24, f - end)
  } else {
    p.ring(graphite, [(end + f) / 2 - 6, 7, 0], 23, f - end + 8)
  }
  const r0 = wide ? 53 : compact ? 37 : 33
  p.ring(ink, [f - 32, 7, 0], r0, 64)
  p.ring(trim, [f - 55, 7, 0], r0 + 3, 11)
  p.ring(glow, [f - 13, 7, 0], r0 + 1, 5, true)
  p.ring(seam, [f + 1, 7, 0], r0 * 0.72, 4)
  p.ring(glow, [f + 3.5, 7, 0], r0 * 0.46, 2, true)

  if (scoped) {
    p.box(ink, [52, 73, 0], [201, 46, 52])
    p.ring(graphite, [64, 108, 0], 32, 281)
    for (const x of [-63, 197]) {
      p.ring(ink, [x, 108, 0], 47, 72)
      p.ring(paint, [x, 108, 0], 50, 37)
      p.ring(trim, [x - 24, 108, 0], 49, 6)
    }
    p.ring(0x073a4c, [-100, 108, 0], 36, 3)
    p.ring(glow, [-102, 116, 9], 6, 2, true)
  } else {
    // 开口式全息窗，以便视野中心始终保持通透
    p.panel(ink, 82, [[-22, 50], [-4, 77], [92, 77], [122, 52]])
    for (const s of [-1, 1]) {
      p.panel(graphite, 11, [[7, 65], [24, 112], [65, 112], [66, 62]], s * 34)
      p.box(glow, [8, 83, s * 34], [4, 14, 8], -0.36, true)
      p.box(trim, [43, 91, s * 42], [11, 29, 3], -0.32)
    }
    p.box(ink, [44, 115, 0], [45, 9, 77])
    p.box(steel, [45, 120, 0], [37, 3, 57])
    p.box(glow, [-15, 62, 0], [4, 6, 16], -0.6, true)
  }
}

function sidearm(p: Parts, id: string, style: Style): void {
  const { front: f, rear: r, glow, paint, trim } = style
  const heavy = id === 'heavy'
  const w = heavy ? 76 : 58
  const h = heavy ? 54 : 37
  const bottom = id === 'auto' ? -203 : -152
  p.panel(ink, 46, [[-9, -16], [49, -17], [5, bottom], [-57, bottom]], 0, 4)
  p.box(trim, [-26, bottom + 12, 0], [70, 16, 62])
  p.box(graphite, [-26, bottom + 3, 0], [77, 10, 67])
  for (let i = 0; i < 4; i++) p.box(steel, [4 - 5 * i, -64 - i * 17, 0], [44, 6, 57], 0.1)
  p.panel(graphite, w - 5, [[-32, 6], [f - 13, 7], [f - 38, -40], [119, -40], [98, -82], [17, -82],
    [19, -73], [88, -73], [96, -39], [-20, -41]], 0, 4)
  p.panel(paint, w, [[-r, -5], [-r + 15, h], [f - 28, h], [f - 8, h - 19], [f - 8, -15], [-22, -15]], 0, 4)
  p.ring(ink, [f - 9, 9, 0], w / 2, 27)
  p.ring(glow, [f - 4, 9, 0], w / 2 + 1, 5, true)
  p.ring(seam, [f + 6, 9, 0], w / 3, 4)
  p.panel(ink, w + 11, [[-r + 1, -7], [-r + 16, h + 1], [24, h + 1], [-8, -12]])
  for (let i = 0; i < 3; i++) p.box(steel, [-r + 15 + i * 12, h / 2 - 3, 0], [6, h - 6, w + 17], -0.37)
  p.box(trim, [30, h * 0.45, 0], [14, h + 9, w + 10], -0.46)
  p.box(ink, [f - 71, 12, 0], [61, 21, w + 12])
  p.box(glow, [f - 71, 12, 0], [49, 6, w + 16], 0, true)
  p.box(ink, [-r + 29, h + 7, 0], [39, 12, w - 2])
  // 后侧的小块发光面板在第一人称中同样可见。
  p.panel(graphite, w - 12, [[-r - 9, 1], [-r + 5, h], [-r + 27, h], [-r + 5, -6]], 0, 2)
  const tilt = -Math.atan2(14, h - 1)
  p.box(seam, [-r - 3, h / 2, 0], [8, h * 0.61, w - 23], tilt)
  p.box(glow, [-r - 8, h / 2 + 3, 0], [4, 4, w - 39], tilt, true)
  p.box(steel, [18, h + 5, 0], [61, 6, w - 15])
  for (let i = 0; i < 3; i++) p.box(ink, [i * 16, h + 8, 0], [8, 4, w - 20])
  p.box(ink, [f - 42, h + 8, 0], [24, 19, 12])
  p.box(glow, [f - 55, h + 12, 0], [5, 8, 9], 0, true)
  for (const s of [-1, 1]) p.box(glow, [-r + 9, h + 8, s * 17], [4, 6, 9], 0, true)
  if (heavy) {
    p.ring(ink, [88, 6, 0], 44, 94, false, true)
    p.ring(steel, [88, 6, 0], 35, 98, false, true)
    p.ring(seam, [88, 6, 0], 29, 101, false, true)
    p.ring(glow, [88, 6, 0], 14, 103, true, true)
    p.panel(ink, 74, [[121, -12], [f - 19, -11], [f - 74, -58], [134, -58]])
  } else if (id === 'auto') {
    p.panel(ink, 68, [[115, -25], [219, -25], [176, -101], [133, -101]])
    for (let i = 0; i < 3; i++) p.box(trim, [138 + i * 15, -57, 0], [8, 41, 75], -0.37)
    p.box(graphite, [107, h + 9, 0], [128, 12, 29])
    for (let i = 0; i < 6; i++) p.box(ink, [54 + i * 20, h + 15, 0], [13, 7, 32])
  }
}

function blade(p: Parts, {paint,trim,glow}:Style): void {
  p.panel(ink, 32, [[-95, -16], [-74, 18], [72, 22], [84, -18], [-62, -26]], 0, 4)
  for (let i = 0; i < 6; i++) p.box(graphite, [-67 + i * 21, -2, 0], [12, 44, 43], -0.32)
  p.ring(steel, [-83, -1, 0], 26, 41, false, true)
  p.ring(seam, [-83, -1, 0], 14, 46, false, true)
  p.ring(trim, [-83, -1, 0], 9, 47, true, true)
  p.panel(graphite, 40, [[52, -53], [60, -12], [51, 37], [67, 42], [94, 8], [72, -49]])
  p.panel(glow, 5, [[79, -18], [200, -39], [247, -36], [361, 31], [200, -22]], 0, 1, true)
  p.panel(steel, 9, [[76, 20], [141, 34], [178, 25], [351, 31], [235, -26], [188, -31], [77, -16]])
  p.panel(paint, 13, [[88, 15], [135, 28], [189, 18], [341, 30], [218, -3], [125, -12], [92, -7]], 0, 1)
  p.panel(ink, 17, [[117, 10], [155, 15], [187, 10], [249, 14], [180, -1], [121, 0]], 0, 1)
  p.box(glow, [159, 7, 0], [56, 4, 22], 0, true)
  p.ring(ink, [74, 0, 0], 21, 46, false, true)
  p.ring(trim, [74, 0, 0], 12, 48, true, true)
}

const cache = new Map<string, THREE.Group>()

/** 以手心为挂点的装备。不包含第一人称手臂。 */
function engraving(parts:Parts,id:string,style:Style,skin:string,legend:boolean):void {
  const {trim,glow}=style
  const blade=id==='knife',small=style.front<300
  const width=blade?12:small?(id==='heavy'?53:35):id==='mg'||id==='shotgun'?60:52
  const center=blade?194:small?73:56
  if(skin==='mg_1'){
    for(let i=0;i<5;i++) parts.box(trim,[256+i*46,8,0],[21,68,114],-.53)
  }
  if(skin==='heavy_1'||skin==='heavy_2'){
    parts.ring(trim,[88,6,0],35,108,false,true)
    parts.ring(ink,[88,6,0],29,111,false,true)
    parts.ring(glow,[88,6,0],13,114,true,true)
    for(const d of [-1,1]) for(let j=0;j<8;j++){
      const a=j*Math.PI/4
      parts.box(trim,[88+24*Math.cos(a),6+24*Math.sin(a),57*d],[8,5,4],a)
    }
    return
  }
  for(const d of [-1,1]){
    const side=d*width
    if(legend){
      // 叠鳞护板，脊线和金色尾翎
      for(let i=0;i<9;i++){
        const a=i*28+205
        parts.panel(i%2?trim:style.paint,5,[[a-12,42],[a+22,27],[a+36,-11],[a+3,5]],side*.98,1)
        parts.box(glow,[a+18,15,side*1.05],[3,29,2],.48,true)
      }
      for(let i=0;i<3;i++){
        const a=-style.rear+34+i*29
        parts.panel(trim,4,[[a,73-i*6],[a+59,39],[a+64,8],[a+18,27]],d*40,1)
      }
    }
    if(skin.endsWith('_2')){
      for(let i=-2;i<=2;i++){
        const x=center+i*(blade?22:16)
        const y=blade?10+i:small?14:10
        const h=blade?8:14
        parts.panel(trim,3,[[x-6,y],[x+3,y+h],[x+9,y],[x-2,y-h]],side,1)
        parts.box(glow,[x+1,y,side+d*3],[3,h*.9,2],-.26,true)
      }
    }else{
      for(let i=0;i<3;i++){
        const x=center-30+i*24, y=blade?8:small?14:10
        const h=blade?6:16
        parts.panel(i===1?glow:trim,3,[[x-11,y+h],[x+10,y],[x-9,y-h],[x,y-h],[x+20,y],[x,y+h]],side,0,i===1)
      }
    }
  }
}

export function equipment(id:string,skin=''):THREE.Group {
  const key=id+'|'+skin
  let prototype=cache.get(key)
  if(!prototype && hasProfile(id)){
    prototype=fantasyGear(id,skin)
    cache.set(key,prototype)
  }
  if(!prototype){
    const parts=new Parts()
    const base=id==='yanlong'?'rifle':id==='tianlong'?'sniper':id
    const legend=base!==id
    const original=styles[base] || {front:361,rear:95,paint:pearl,trim:acid,glow:0x58ffdc}
    const palette=finishes[skin]||finishes[id]
    const style=palette?{...original,paint:palette[0],trim:palette[1],glow:palette[2]}:original
    if(base==='knife') blade(parts,style)
    else if(style.front<300) sidearm(parts,base,style)
    else primary(parts,base,style)
    if(palette) engraving(parts,base,style,skin,legend)
    prototype=parts.build()
    prototype.userData.front=style.front*.001
    if(legend){
      prototype.userData.orbit=prototype.children.length
      prototype.add(dragon(id))
    }
    cache.set(key,prototype)
  }
  return prototype.clone()
}

export function animateEquipment(model:THREE.Group,now:number,zoom=0,distance=0):void{
  const index=model.userData.orbit
  if(index===undefined) return
  const serpent=model.children[index] as THREE.Mesh<THREE.BufferGeometry,THREE.ShaderMaterial>
  serpent.visible=zoom<.25 && distance<12
  if(model.userData.gold) serpent.material.uniforms.clock.value=now
  else if(serpent.visible) serpent.material.uniforms.clock.value=(now*1.45)%(Math.PI*2)
}
