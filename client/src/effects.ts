// 各种一闪而过的特效：弹道、火花、血、弹孔、枪口闪光。
// 都用"对象池"：开局一次性建好固定数量，用的时候轮流拿，不在战斗中途反复创建和销毁。
import * as THREE from 'three'
import {dragon} from './dragon'

const TRACER_COUNT = 48
const PARTICLE_COUNT = 600
const DECAL_COUNT = 90
const TRACER_SPEED = 260
const TRACER_LEN = 7

interface Tracer {
  mesh: THREE.Mesh
  ox: number; oy: number; oz: number
  dx: number; dy: number; dz: number
  dist: number
  traveled: number
  active: boolean
}

class ParticleSystem {
  readonly points: THREE.Points
  private pos: Float32Array
  private col: Float32Array
  private vel = new Float32Array(PARTICLE_COUNT * 3)
  private life = new Float32Array(PARTICLE_COUNT)
  private maxLife = new Float32Array(PARTICLE_COUNT)
  private base = new Float32Array(PARTICLE_COUNT * 3)
  private next = 0

  constructor(size: number, additive: boolean, private gravity: number) {
    const geo = new THREE.BufferGeometry()
    this.pos = new Float32Array(PARTICLE_COUNT * 3).fill(-9999)
    this.col = new Float32Array(PARTICLE_COUNT * 3)
    geo.setAttribute('position', new THREE.BufferAttribute(this.pos, 3))
    geo.setAttribute('color', new THREE.BufferAttribute(this.col, 3))
    const mat = new THREE.PointsMaterial({
      size, vertexColors: true, transparent: true, depthWrite: false, map: dotTexture(), alphaTest: 0.05,
      blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending, sizeAttenuation: true,
    })
    this.points = new THREE.Points(geo, mat)
    this.points.frustumCulled = false
  }

  clear(): void {
    this.life.fill(0)
    this.pos.fill(-9999)
    this.points.geometry.attributes.position.needsUpdate = true
  }

  emit(x: number, y: number, z: number, vx: number, vy: number, vz: number, life: number, color: THREE.Color): void {
    const i = this.next
    this.next = (this.next + 1) % PARTICLE_COUNT
    this.pos[i * 3] = x; this.pos[i * 3 + 1] = y; this.pos[i * 3 + 2] = z
    this.vel[i * 3] = vx; this.vel[i * 3 + 1] = vy; this.vel[i * 3 + 2] = vz
    this.base[i * 3] = color.r; this.base[i * 3 + 1] = color.g; this.base[i * 3 + 2] = color.b
    this.life[i] = this.maxLife[i] = life
  }

  update(dt: number): void {
    for (let i = 0; i < PARTICLE_COUNT; i++) {
      if (this.life[i] <= 0) continue
      this.life[i] -= dt
      const k = i * 3
      if (this.life[i] <= 0) {
        this.pos[k + 1] = -9999
        continue
      }
      this.vel[k + 1] -= this.gravity * dt
      this.pos[k] += this.vel[k] * dt
      this.pos[k + 1] += this.vel[k + 1] * dt
      this.pos[k + 2] += this.vel[k + 2] * dt
      const fade = this.life[i] / this.maxLife[i]
      this.col[k] = this.base[k] * fade
      this.col[k + 1] = this.base[k + 1] * fade
      this.col[k + 2] = this.base[k + 2] * fade
    }
    this.points.geometry.attributes.position.needsUpdate = true
    this.points.geometry.attributes.color.needsUpdate = true
  }
}

export class Effects {
  private flights:Array<{mesh:THREE.Mesh,from:THREE.Vector3,to:THREE.Vector3,age:number,time:number}>=[]
  private tracers: Tracer[] = []
  private ropes: { line: THREE.Line; time: number; endpoints?: () => [THREE.Vector3, THREE.Vector3] | null }[] = []
  private sparks = new ParticleSystem(0.07, true, 9)
  private blood = new ParticleSystem(0.11, false, 12)
  private decals: THREE.Mesh[] = []
  private nextDecal = 0
  private flashes: { light: THREE.PointLight; life: number }[] = []
  private nextFlash = 0
  private tmpA = new THREE.Vector3()
  private tmpB = new THREE.Vector3()
  private color = new THREE.Color()

  private nova:THREE.Mesh<THREE.TorusGeometry,THREE.MeshBasicMaterial>[]=[]
  constructor(scene: THREE.Scene, private burstSound:(p:THREE.Vector3)=>void) {
    const wave=new THREE.TorusGeometry(1,.021,6,48)
    const wyvern=dragon('tianlong')
    const flight=new THREE.ShaderMaterial({
      vertexColors:true, uniforms:{time:{value:0}},
      vertexShader:`
        attribute float travel,glimmer;
        uniform float time;
        varying vec3 tint;
        void main(){
          float phase=time*23.-travel*14.;
          vec3 p=position;
          p.z-=travel;
          p.xy+=vec2(sin(phase),cos(phase*.65))*.036;
          tint=color*(1.45+glimmer)+vec3(.02,.16,.29);
          gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);
        }`,
      fragmentShader:`varying vec3 tint;
        void main(){
          gl_FragColor=vec4(tint,1.);
          #include <colorspace_fragment>
        }`
    })
    for(let i=0;i<10;i++){
      const mesh=new THREE.Mesh(wyvern.geometry,flight)
      mesh.visible=false
      mesh.frustumCulled=false
      const ring=new THREE.Mesh(wave,new THREE.MeshBasicMaterial({
        color:0x75deff,transparent:true,depthWrite:false,blending:THREE.AdditiveBlending
      }))
      ring.visible=false
      this.nova.push(ring)
      scene.add(mesh,ring)
      this.flights.push({mesh,from:new THREE.Vector3(),to:new THREE.Vector3(),age:0,time:0})
    }
    const ropeMaterial = new THREE.LineBasicMaterial({color:0x68fff4, blending:THREE.AdditiveBlending, transparent:true})
    for (let i=0; i<6; i++) {
      const geometry = new THREE.BufferGeometry()
      geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(25*3), 3))
      const line = new THREE.Line(geometry, ropeMaterial)
      line.frustumCulled = false
      line.visible = false
      this.ropes.push({ line, time:0 })
      scene.add(line)
    }
    const geo = new THREE.BoxGeometry(0.035, 0.035, 1)
    geo.translate(0, 0, 0.5) // 让盒子从原点往 +z 伸出去，方便"从 A 拉到 B"
    const mat = new THREE.MeshBasicMaterial({
      color: 0xffe2a0, transparent: true, opacity: 0.85, blending: THREE.AdditiveBlending, depthWrite: false, fog: false,
    })
    for (let i = 0; i < TRACER_COUNT; i++) {
      const mesh = new THREE.Mesh(geo, mat)
      mesh.visible = false
      mesh.frustumCulled = false
      scene.add(mesh)
      this.tracers.push({ mesh, ox: 0, oy: 0, oz: 0, dx: 0, dy: 0, dz: 1, dist: 0, traveled: 0, active: false })
    }
    scene.add(this.sparks.points, this.blood.points)

    const decalGeo = new THREE.PlaneGeometry(0.16, 0.16)
    const decalMat = new THREE.MeshBasicMaterial({
      map: bulletHoleTexture(), transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4,
    })
    for (let i = 0; i < DECAL_COUNT; i++) {
      const m = new THREE.Mesh(decalGeo, decalMat)
      m.visible = false
      scene.add(m)
      this.decals.push(m)
    }
    for (let i = 0; i < 3; i++) {
      const light = new THREE.PointLight(0xffc27a, 0, 14, 2)
      scene.add(light)
      this.flashes.push({ light, life: 0 })
    }
  }

  fly(from:THREE.Vector3,to:THREE.Vector3){
    const f=this.flights.find(x=>!x.mesh.visible)??this.flights[0]
    f.age=0
    f.time=THREE.MathUtils.clamp(from.distanceTo(to)/90,.13,.55)
    f.from.copy(from)
    f.to.copy(to)
    f.mesh.position.copy(from)
    f.mesh.lookAt(to)
    f.mesh.visible=true
  }

  magic(from:THREE.Vector3,to:THREE.Vector3,tint:number,heavy=false){
    this.color.setHex(tint)
    const count=heavy?32:14
    for(let i=0;i<count;i++){
      this.tmpA.lerpVectors(from,to,i/count)
      this.sparks.emit(this.tmpA.x,this.tmpA.y,this.tmpA.z,0,.55,0,.18,this.color)
      const a=i*Math.PI*2/count, v=heavy?6:2
      this.sparks.emit(to.x,to.y,to.z,v*Math.sin(a),Math.random()*2,v*Math.cos(a),.34,this.color)
    }
  }

  /** 瞬移轨迹两侧各展开三束羽迹，使用现有粒子池。 */
  blink(from: THREE.Vector3, to: THREE.Vector3): void {
    const dx = to.x - from.x, dz = to.z - from.z
    const length = Math.hypot(dx, dz) || 1
    for (const sign of [-1, 1]) {
      const nx = sign * dz / length, nz = -sign * dx / length
      for (let row = 0; row < 3; row++) {
        this.color.setHex(row === 0 ? 0xffce61 : 0xff253d)
        for (let i = 0; i < 12; i++) {
          const t = i / 11, wing = (.54 - row * .09) * (1 - t) + .18
          const p = this.tmpA.lerpVectors(from, to, t)
          this.sparks.emit(p.x + nx * wing, p.y + 1.12 + wing * .5 - row * .19, p.z + nz * wing,
            nx * wing, .5 + t, nz * wing, .15 + t * .14, this.color)
        }
      }
    }
  }

  /** 一条从 from 飞到 to 的曳光。 */
  tracer(from: THREE.Vector3, to: THREE.Vector3): void {
    const t = this.tracers.find((x) => !x.active) ?? this.tracers[0]
    const dx = to.x - from.x, dy = to.y - from.y, dz = to.z - from.z
    const dist = Math.hypot(dx, dy, dz)
    if (dist < 0.5) return
    t.ox = from.x; t.oy = from.y; t.oz = from.z
    t.dx = dx / dist; t.dy = dy / dist; t.dz = dz / dist
    t.dist = dist
    t.traveled = Math.min(2, dist)
    t.active = true
    t.mesh.visible = true
    t.mesh.position.copy(from)
    t.mesh.lookAt(to)
  }

  /** 子弹打在墙上：火花 + 弹孔。 */
  impact(pos: THREE.Vector3, nx: number, ny: number, nz: number): void {
    this.color.setRGB(1, 0.75, 0.35)
    for (let i = 0; i < 7; i++) {
      this.sparks.emit(pos.x, pos.y, pos.z,
        nx * 2.5 + (Math.random() - 0.5) * 3, ny * 2.5 + Math.random() * 2.5, nz * 2.5 + (Math.random() - 0.5) * 3,
        0.15 + Math.random() * 0.2, this.color)
    }
    const d = this.decals[this.nextDecal]
    this.nextDecal = (this.nextDecal + 1) % DECAL_COUNT
    d.position.set(pos.x + nx * 0.012, pos.y + ny * 0.012, pos.z + nz * 0.012)
    this.tmpA.set(pos.x + nx, pos.y + ny, pos.z + nz)
    d.lookAt(this.tmpA)
    d.rotateZ(Math.random() * 6.28)
    d.visible = true
  }

  /** 打中丧尸：喷一团血（丧尸的血发绿）。 */
  splat(pos: THREE.Vector3, dir: THREE.Vector3, count = 10, green = true): void {
    for (let i = 0; i < count; i++) {
      if (green) this.color.setRGB(0.25 + Math.random() * 0.15, 0.45 + Math.random() * 0.2, 0.08)
      else this.color.setRGB(0.6 + Math.random() * 0.2, 0.05, 0.05)
      this.blood.emit(pos.x, pos.y, pos.z,
        -dir.x * 1.5 + (Math.random() - 0.5) * 3.5, 1 + Math.random() * 3, -dir.z * 1.5 + (Math.random() - 0.5) * 3.5,
        0.35 + Math.random() * 0.35, this.color)
    }
  }

  /** 感染或技能发动时的一圈粒子。 */
  burst(pos: THREE.Vector3, color: number, count = 40): void {
    this.color.setHex(color)
    for (let i = 0; i < count; i++) {
      const a = Math.random() * 6.28, s = 1.5 + Math.random() * 3
      this.sparks.emit(pos.x, pos.y + Math.random() * 1.6, pos.z, Math.cos(a) * s, 1 + Math.random() * 3, Math.sin(a) * s,
        0.4 + Math.random() * 0.5, this.color)
    }
  }

  /** 枪口闪光：一盏只亮几十毫秒的灯。 */
  flash(pos: THREE.Vector3): void {
    const f = this.flashes[this.nextFlash]
    this.nextFlash = (this.nextFlash + 1) % this.flashes.length
    f.light.position.copy(pos)
    f.light.intensity = 26
    f.life = 0.05
  }

  chain(duration: number, endpoints: () => [THREE.Vector3, THREE.Vector3] | null): void {
    const rope = this.ropes.find(r => !r.endpoints) || this.ropes[0]
    rope.time = duration
    rope.endpoints = endpoints
  }

  update(dt: number): void {
    for (const r of this.ropes) {
      if (!r.endpoints) continue
      const pair = r.endpoints()
      if (!pair || (r.time -= dt) <= 0) {
        r.line.visible = false
        r.endpoints = undefined
        continue
      }
      const points = r.line.geometry.getAttribute('position')
      for (let k=0; k<points.count; k++) {
        const fraction = k/(points.count-1), radius = .05 * Math.sin(fraction*Math.PI), a = k*1.7 + r.time*28
        const v = this.tmpA.lerpVectors(pair[0],pair[1],fraction)
        points.setXYZ(k, v.x + radius*Math.cos(a), v.y + radius*Math.sin(a), v.z)
      }
      points.needsUpdate = true
      r.line.visible = true
    }
    for (const t of this.tracers) {
      if (!t.active) continue
      t.traveled += TRACER_SPEED * dt
      const tail = Math.max(0, t.traveled - TRACER_LEN)
      const head = Math.min(t.dist, t.traveled)
      if (tail >= t.dist) {
        t.active = false
        t.mesh.visible = false
        continue
      }
      t.mesh.position.set(t.ox + t.dx * tail, t.oy + t.dy * tail, t.oz + t.dz * tail)
      t.mesh.scale.z = Math.max(0.01, head - tail)
    }
    for(const ring of this.nova)if(ring.visible){
      ring.material.opacity=Math.max(0,ring.material.opacity-dt*2.8)
      ring.scale.setScalar(.22+(1-ring.material.opacity)*2.18)
      ring.visible=ring.material.opacity>0
    }
    for(const f of this.flights)if(f.mesh.visible){
      f.age+=dt
      const k=Math.min(1,f.age/f.time)
      f.mesh.position.lerpVectors(f.from,f.to,k)
      f.mesh.scale.setScalar(Math.min(5,k*f.from.distanceTo(f.to)*1.36))
      if(k===1){
        f.mesh.visible=false
        const ring=this.nova.find(x=>!x.visible)??this.nova[0]
        ring.quaternion.copy(f.mesh.quaternion)
        ring.position.copy(f.to).lerp(f.from,.015)
        ring.material.opacity=1
        ring.scale.setScalar(.22)
        ring.visible=true
        this.burstSound(f.to)
        this.magic(f.to,f.to,0x79eaff,true)
        this.flash(f.to)
      }
    }
    ;(this.flights[0].mesh.material as THREE.ShaderMaterial).uniforms.time.value+=dt
    this.sparks.update(dt)
    this.blood.update(dt)
    for (const f of this.flashes) {
      if (f.life > 0) {
        f.life -= dt
        if (f.life <= 0) f.light.intensity = 0
      }
    }
  }

  /** 换地图时把上一张图留下的弹孔清掉。 */
  clear(): void {
    for (const r of this.ropes) { r.line.visible = false; r.endpoints = undefined }
    for (const f of this.flashes) { f.life = f.light.intensity = 0 }
    for(const f of this.flights) f.mesh.visible=false
    for(const ring of this.nova)ring.visible=false
    this.sparks.clear()
    this.blood.clear()
    for (const d of this.decals) d.visible = false
    for (const t of this.tracers) { t.active = false; t.mesh.visible = false }
  }

  // 给外面复用的临时向量，省得到处 new
  get scratch(): [THREE.Vector3, THREE.Vector3] {
    return [this.tmpA, this.tmpB]
  }
}

let dot: THREE.Texture | null = null
/** 粒子用的小圆点（不然每个粒子是个方块）。 */
function dotTexture(): THREE.Texture {
  if (dot) return dot
  const c = document.createElement('canvas')
  c.width = c.height = 32
  const g = c.getContext('2d')!
  const grad = g.createRadialGradient(16, 16, 1, 16, 16, 15)
  grad.addColorStop(0, 'rgba(255,255,255,1)')
  grad.addColorStop(0.6, 'rgba(255,255,255,0.9)')
  grad.addColorStop(1, 'rgba(255,255,255,0)')
  g.fillStyle = grad
  g.fillRect(0, 0, 32, 32)
  dot = new THREE.CanvasTexture(c)
  return dot
}

function bulletHoleTexture(): THREE.Texture {
  const c = document.createElement('canvas')
  c.width = c.height = 64
  const g = c.getContext('2d')!
  const grad = g.createRadialGradient(32, 32, 2, 32, 32, 30)
  grad.addColorStop(0, 'rgba(0,0,0,0.95)')
  grad.addColorStop(0.3, 'rgba(15,12,10,0.85)')
  grad.addColorStop(0.6, 'rgba(40,36,32,0.35)')
  grad.addColorStop(1, 'rgba(40,36,32,0)')
  g.fillStyle = grad
  g.fillRect(0, 0, 64, 64)
  const tex = new THREE.CanvasTexture(c)
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}
