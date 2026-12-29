// 人类手里的枪：开火节奏、散布、后坐力、换弹、开镜，以及第一人称看到的那把枪的动画。
//
// 这里只负责"手感"和画面。真正的伤害判定在服务端——开一枪时，这里做的事情只是
// 算出每颗子弹的方向，通过 hooks.fire 交给外面发给服务端，同时本地先把枪口火光和后坐力演出来。
import * as THREE from 'three'
import { animateEquipment } from './equipment'
import { opticName } from './optics'
import { addHands, bladeMotion, poseSleeves, poseWeapon } from './grip'
import { animateBlade, bladeNames, heroBlade } from './heroBlades'
import type { ModelFactory } from './actors'
import type { Controller } from './controller'
import type { Input } from './input'
import type { Rules, WeaponCfg, WeaponsFile } from './types'

export interface ArsenalHooks {
  fire(weapon: string, dirs: THREE.Vector3[], heavy?: boolean): void
  reload(weapon: string, duration: number): void
  switched(weapon: string): void
  empty(): void
}

const SWITCH_TIME = 0.32

export class Arsenal {
  readonly group = new THREE.Group()
  current: string
  private previous: string
  ammo: Record<string, { mag: number; res: number }> = {}
  private models: Record<string, THREE.Group> = {}
  private flash: THREE.Mesh<THREE.PlaneGeometry, THREE.MeshBasicMaterial>
  private hero = ''
  private ordinaryKnife: THREE.Group
  private readonly meleeId:string

  setHero(id:string):void {
    if (this.hero === id) return
    this.hero = id
    // 变身只替换外观，服务端仍按配装的近战 ID 接收攻击。
    this.group.remove(this.models[this.meleeId])
    const knife = Object.hasOwn(bladeNames,id) ? heroBlade(id) : this.ordinaryKnife
    if (knife !== this.ordinaryKnife) addHands(knife,'knife')
    knife.visible = false
    this.models[this.meleeId] = knife
    this.group.add(knife)
    this.cancelSwing()
    this.switchStart = -10
    this.aimLatched = this.flash.visible = false
    this.flashUntil = this.reloadEnd = this.zoomK = 0
    if (!this.hero) this.nextFire = 0
    this.recover = this.kickRot = this.kickZ = this.bloom = 0
    this.group.visible = true
    this.restore(this.hero ? this.meleeId : this.weapons.order[0])
    poseWeapon(this.group, this.models[this.current])
    poseSleeves(this.group, this.models[this.current])
  }

  private slashStart = -10
  private strike: 'light' | 'heavy' = 'light'
  private queued: 'light' | 'heavy' | null = null
  private nextFire = 0
  private reloadStart = 0
  private reloadEnd = 0
  private switchStart = -10
  private bloom = 0
  lastFire = -10
  /** 开镜进度 0~1 */
  private aimLatched = false
  zoomK = 0
  /** 还没回正的后坐力（弧度）。开枪时镜头上抬，之后慢慢落回来一部分 */
  private recover = 0
  private kickZ = 0
  private kickRot = 0
  private swayX = 0
  private swayY = 0
  private bobT = 0
  private flashUntil = 0
  infiniteReserve = false

  constructor(private weapons: WeaponsFile, factory: ModelFactory, private hooks: ArsenalHooks,
              private rules: Rules, skins: Record<string,string>) {
    this.current = weapons.order[0]
    this.previous = weapons.order[1] ?? this.current
    for (const id of weapons.order) {
      const model = factory.gun(id, skins[id])
      model.visible = false
      addHands(model,id)
      this.models[id] = model
      this.group.add(model)
    }
    this.meleeId=weapons.order.find(id=>weapons.weapons[id].slot==='melee')!
    this.ordinaryKnife = this.models[this.meleeId]
    this.flash = new THREE.Mesh(
      new THREE.PlaneGeometry(0.34, 0.34),
      new THREE.MeshBasicMaterial({
        map: flashTexture(), transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, depthTest: false,
      }),
    )
    this.flash.visible = false
    this.flash.renderOrder = 10
    this.group.add(this.flash)
    this.refill()
    this.models[this.current].visible = true
    poseWeapon(this.group,this.models[this.current])
    poseSleeves(this.group,this.models[this.current])
  }

  restore(id: string): void {
    if (!this.models[id] || (this.hero && id !== this.meleeId)) return
    this.zoomK = 0
    this.aimLatched = false
    this.models[this.current].visible = false
    this.current = id
    this.models[id].visible = true
    this.queued = null
  }

  cancelSwing(): void {
    this.slashStart = -10
    this.queued = null
  }

  restoreCooldown(now: number, attack: number, reload: number): void {
    this.nextFire = now + attack
    this.reloadEnd = 0
    if (reload > 0) {
      this.reloadEnd = now + reload
      this.reloadStart = this.reloadEnd - this.cfg.reload
    }
  }

  get cfg(): WeaponCfg {
    return this.weapons.weapons[this.current]
  }

  get reloading(): boolean {
    return this.reloadEnd > 0
  }

  dispose(): void {
    this.flash.geometry.dispose()
    this.flash.material.map?.dispose()
    this.flash.material.dispose()
  }

  refill(reset = false): void {
    for (const id of this.weapons.order) {
      const c = this.weapons.weapons[id]
      this.ammo[id] = { mag: c.mag, res: c.reserve }
    }
    this.reloadEnd = 0
    if (reset) {
      this.models[this.current].visible = false
      this.current = this.hero ? this.meleeId : this.weapons.order[0]
      this.previous = this.weapons.order[1] ?? this.current
      this.models[this.current].visible = true
      this.slashStart = this.lastFire = this.switchStart = -10
      this.queued = null
      this.aimLatched = false
      this.flashUntil = this.nextFire = this.zoomK = this.recover = this.bloom = 0
      this.kickRot = this.kickZ = 0
    }
  }

  /** 用服务端的数字校正本地弹药。刚开过枪或者正在换弹时不校正，免得数字来回跳。 */
  sync(weapon: string, mag: number, res: number, now: number): void {
    if (!this.weapons.order.includes(weapon)) return
    if (weapon === this.current && (now - this.lastFire < 0.45 || this.reloading)) return
    this.ammo[weapon].mag = mag
    this.ammo[weapon].res = res
  }

  reloadProgress(now: number): number | null {
    if (!this.reloading) return null
    return (now - this.reloadStart) / (this.reloadEnd - this.reloadStart)
  }

  /** 当前的散布角（弧度），准星的张开程度也用它。 */
  spread(ctrl: Controller): number {
    const c = this.cfg
    if (c.slot === 'melee') return 0
    const base = c.scope && this.zoomK < 0.9 ? c.hipSpread ?? c.spread : c.spread
    const move = Math.min(1, ctrl.horizontalSpeed / ctrl.speed)
    let s = base + c.spreadMove * move + this.bloom
    if (!ctrl.onGround) s += c.spreadMove * 1.2 + 0.02
    if (ctrl.crouching) s *= 0.7
    if (this.zoomK > 0.5 && !c.scope) s *= 0.75
    return Math.min(s, c.spreadMax + (c.hipSpread ?? 0))
  }

  switchTo(id: string, now: number): void {
    if (this.hero || id === this.current || !this.weapons.order.includes(id)) return
    this.models[this.current].visible = false
    this.queued = null
    this.previous = this.current
    this.current = id
    this.aimLatched = false
    this.models[id].visible = true
    this.reloadEnd = 0
    this.slashStart = -10
    this.flashUntil = this.kickRot = this.kickZ = this.zoomK = 0
    this.switchStart = now
    this.nextFire = Math.max(this.nextFire, now + SWITCH_TIME)
    this.bloom = 0
    this.hooks.switched(id)
  }

  private startReload(now: number): void {
    const c = this.cfg
    if (c.slot === 'melee') return
    const a = this.ammo[this.current]
    if (this.reloading || a.mag >= c.mag || (a.res <= 0 && !this.infiniteReserve) || now < this.switchStart + SWITCH_TIME) return
    this.reloadStart = now
    this.reloadEnd = now + c.reload
    this.hooks.reload(this.current, c.reload)
  }

  /**
   * 每帧调用。forward/right/up 是镜头此刻的三个方向。
   * 返回这一帧镜头要额外转动的角度 [pitch, yaw]（后坐力）。
   */
  update(dt: number, now: number, input: Input, ctrl: Controller, active: boolean,
         forward: THREE.Vector3, right: THREE.Vector3, up: THREE.Vector3, toggleAim: boolean): [number, number] {
    let addPitch = 0, addYaw = 0
    let shot: THREE.Vector3[] | undefined
    if (active && !this.hero) {
      // ---- 换枪：数字键、滚轮、Q 切回上一把 ----
      const order = this.weapons.order
      for (let i = 0; i < order.length; i++) if (input.hit('Digit' + (i + 1))) this.switchTo(order[i], now)
      if (input.wheel !== 0) {
        const i = order.indexOf(this.current)
        this.switchTo(order[(i + (input.wheel > 0 ? 1 : order.length - 1)) % order.length], now)
      }
      if (input.hit('KeyQ')) this.switchTo(this.previous, now)
      if (input.hit('KeyR')) this.startReload(now)
    }

    const c = this.cfg
    const a = this.ammo[this.current]
    const melee = c.slot === 'melee'

    // ---- 换弹完成 ----
    if (this.reloading && now >= this.reloadEnd) {
      const cur = this.ammo[this.current]
      const take = this.infiniteReserve ? this.cfg.mag - cur.mag : Math.min(this.cfg.mag - cur.mag, cur.res)
      cur.mag += take
      if (!this.infiniteReserve) cur.res -= take
      this.reloadEnd = 0
    }

    // ---- 开镜 ----
    const canZoom = active && !melee && c.zoom > 1 && !!opticName(this.current) && !this.reloading && now > this.switchStart + SWITCH_TIME
    if (!canZoom || !toggleAim) this.aimLatched = false
    else if (input.hit('Mouse2')) this.aimLatched = !this.aimLatched
    const wantZoom = canZoom && (input.held('KeyF') || (toggleAim ? this.aimLatched : input.held('Mouse2')))
    const rate = (c.scope ? 5.5 : 9) * dt
    this.zoomK = THREE.MathUtils.clamp(this.zoomK + (wantZoom ? rate : -rate * 1.4), 0, 1)

    // ---- 开火 ----
    const heavy = input.hit('Mouse2') || input.hit('KeyF')
    if (!active || !melee) this.queued = null
    else if (this.nextFire - now <= this.rules.knife.buffer && (heavy || input.hit('Mouse0'))) {
      this.queued = heavy ? 'heavy' : 'light'
    }
    const trigger = active && (this.queued || input.hit('Mouse0') || (c.auto && input.held('Mouse0')))
    if (trigger && now >= this.nextFire && !this.reloading) {
      if (melee) {
        this.strike = this.queued || 'light'
        this.queued = null
        const swing = this.rules.knife[this.strike]
        this.lastFire = this.slashStart = now
        this.nextFire = now + swing.windup + swing.active + swing.recovery
        this.hooks.fire(this.current, [forward.clone()], this.strike === 'heavy')
      } else if (a.mag > 0) {
        const spread = this.spread(ctrl)
        const dirs: THREE.Vector3[] = []
        for (let i = 0; i < c.pellets; i++) {
          // 在一个圆锥里均匀取方向：半径开方是为了让点在圆面上均匀分布，而不是挤在中心
          const r = spread * Math.sqrt(Math.random()), ang = Math.random() * Math.PI * 2
          dirs.push(new THREE.Vector3().copy(forward)
            .addScaledVector(right, Math.cos(ang) * r).addScaledVector(up, Math.sin(ang) * r).normalize())
        }
        a.mag -= 1
        this.lastFire = now
        // 不用 "now + 间隔" 而是在上一次的基础上加，连发时射速才不会被帧率拖慢
        this.nextFire = Math.max(this.nextFire, now - 0.05) + 60 / c.rpm
        this.bloom = Math.min(c.spreadMax, this.bloom + c.spreadBloom)
        const ease = (this.zoomK > 0.5 ? 0.75 : 1) * (ctrl.crouching ? 0.8 : 1)
        addPitch = c.recoilPitch * ease
        addYaw = (Math.random() - 0.5) * 2 * c.recoilYaw * ease
        this.recover += addPitch * 0.62
        this.kickZ += c.pellets > 1 || c.scope ? 0.11 : 0.045
        this.kickRot += c.pellets > 1 || c.scope ? 0.16 : 0.05
        this.flashUntil = now + 0.045
        this.flash.rotation.z = Math.random() * 6.28
        this.flash.scale.setScalar(0.8 + Math.random() * 0.6)
        shot = dirs
        if (c.scope) this.zoomK = Math.min(this.zoomK, 0.25) // 狙击枪开完一枪退镜拉栓
      } else if (input.hit('Mouse0') || c.auto) {
        if (a.res > 0 || this.infiniteReserve) this.startReload(now)
        else if (input.hit('Mouse0')) this.hooks.empty()
        this.nextFire = now + 0.25
      }
    }
    if (active && !melee && a.mag === 0 && !this.reloading && now - this.lastFire > 0.25 && (a.res > 0 || this.infiniteReserve)) {
      this.startReload(now) // 打空了自动换弹
    }

    // ---- 后坐力回正、散布收拢 ----
    if (this.recover > 0) {
      const r = Math.min(this.recover, dt * (0.12 + this.recover * 6))
      this.recover -= r
      addPitch -= r
    }
    this.bloom = Math.max(0, this.bloom - dt * (c.spreadMax / Math.max(.01, c.spreadRecovery ?? .32)))

    this.animate(dt, now, input, ctrl)
    if (shot) this.hooks.fire(this.current, shot)
    return [addPitch, addYaw]
  }

  private animate(dt: number, now: number, input: Input, ctrl: Controller): void {
    const c = this.cfg
    const g = this.group
    const z = this.zoomK
    const blade = c.slot === 'melee'
    const model = this.models[this.current]
    poseWeapon(g,model,z * .36)
    // 轻微呼吸起伏，开镜时稳定。
    g.position.y += Math.sin(now * 2.6) * 0.003 * (1 - z)

    // 走路时的晃动
    const speedK = ctrl.onGround ? Math.min(1, ctrl.horizontalSpeed / 5) : 0
    this.bobT += dt * (6 + speedK * 6)
    const bob = speedK * (1 - z * 0.85)
    g.position.x += Math.cos(this.bobT * 0.5) * 0.009 * bob
    g.position.y += Math.abs(Math.sin(this.bobT * 0.5)) * -0.009 * bob

    // 转视角时枪稍微滞后一点
    const k = Math.min(1, dt * 10)
    this.swayX += (THREE.MathUtils.clamp(-input.mouseDX * 0.0006, -0.04, 0.04) - this.swayX) * k
    this.swayY += (THREE.MathUtils.clamp(input.mouseDY * 0.0006, -0.04, 0.04) - this.swayY) * k
    g.position.x += this.swayX * (1 - z * 0.87)
    g.position.y += this.swayY * (1 - z * 0.87)
    g.rotation.y += this.swayX * 1.2 * (1 - z)

    // 开枪的后坐：枪往后顶、枪口上抬，然后弹回来
    this.kickZ *= Math.exp(-dt * 16)
    this.kickRot *= Math.exp(-dt * 13)
    g.position.z += this.kickZ * (1 - z * 0.4)
    g.rotation.x += this.kickRot * (1 - z * 0.5)

    if (this.hero) animateBlade(now)
    const motion = blade ? bladeMotion(now - this.slashStart, this.rules.knife[this.strike], this.strike === 'heavy') : undefined
    if (motion) {
      // 轻击由右向左切过，重击抬腕突刺。有效命中期过后有独立的随动与回收。
      const {draw,impact,follow,heavy} = motion
      g.position.x += .057*draw - .144*impact - (heavy ? .191 : .341)*follow
      g.position.y += (heavy ? .112 : .048)*draw + .078*impact + (heavy ? .033 : .012)*follow
      g.position.z += .048*draw - (heavy ? .241 : .16)*impact - (heavy ? .182 : .069)*follow
      g.rotation.x += (heavy ? .18 : -.19)*draw - (g.rotation.x-.14)*impact - (heavy ? .68 : .81)*follow
      g.rotation.y += (heavy ? -.38 : -.78)*draw - (g.rotation.y-(heavy ? .23 : .53))*impact + (heavy ? -.55 : .23)*follow
      g.rotation.z += .51*draw - (heavy ? .18 : .73)*impact - (heavy ? .59 : 1.08)*follow
    }

    // 换弹：枪往下沉、歪到一边
    const rp = this.reloadProgress(now)
    if (rp !== null) {
      const dip = Math.sin(Math.min(1, rp) * Math.PI)
      g.position.y -= 0.074 * dip
      g.position.x -= 0.067 * dip
      g.rotation.y += 0.52 * dip
      g.rotation.z += 0.82 * dip
      g.rotation.x += 0.26 * dip
    }
    // 换枪：从屏幕下面抬上来
    const sw = (now - this.switchStart) / SWITCH_TIME
    if (sw < 1) {
      const e = 1 - sw
      g.position.y -= 0.3 * e * e
      g.rotation.x -= 0.8 * e * e
    }
    // 带瞄准镜的枪开镜后不显示枪身，由界面上的瞄准镜画面代替
    g.visible = !this.scoped

    poseSleeves(g,model,motion)
    animateEquipment(model, now, this.zoomK)
    this.flash.visible = !blade && now < this.flashUntil
    this.flash.position.fromArray(model.userData.muzzle)
    this.flash.position.z -= .012
  }

  /** 将手持模型的枪口投到世界相机的同一屏幕位置，保留当前枪口深度。 */
  muzzle(out: THREE.Vector3, view: THREE.PerspectiveCamera, world: THREE.PerspectiveCamera): THREE.Vector3 {
    this.group.updateMatrix()
    out.fromArray(this.models[this.current].userData.muzzle).applyMatrix4(this.group.matrix)
    const handProjection = view.projectionMatrix.elements
    const sceneProjection = world.projectionMatrix.elements
    out.x *= handProjection[0] / sceneProjection[0]
    out.y *= handProjection[5] / sceneProjection[5]
    return world.localToWorld(out)
  }

  get scoped(): boolean {
    return this.zoomK > .8 && !!opticName(this.current)
  }

  /** 当前视野要缩小多少倍。 */
  get zoomFactor(): number {
    return 1 + (this.cfg.zoom - 1) * this.zoomK * this.zoomK
  }
}

function flashTexture(): THREE.Texture {
  const c = document.createElement('canvas')
  c.width = c.height = 128
  const g = c.getContext('2d')!
  const grad = g.createRadialGradient(64, 64, 2, 64, 64, 60)
  grad.addColorStop(0, 'rgba(255,255,235,1)')
  grad.addColorStop(0.25, 'rgba(255,214,120,0.9)')
  grad.addColorStop(0.6, 'rgba(255,140,40,0.35)')
  grad.addColorStop(1, 'rgba(255,120,20,0)')
  g.fillStyle = grad
  g.fillRect(0, 0, 128, 128)
  // 几道放射状的火舌
  g.globalCompositeOperation = 'lighter'
  g.strokeStyle = 'rgba(255,220,150,0.8)'
  g.lineWidth = 5
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * Math.PI * 2 + 0.3
    g.beginPath()
    g.moveTo(64, 64)
    g.lineTo(64 + Math.cos(a) * 58, 64 + Math.sin(a) * 58)
    g.stroke()
  }
  const tex = new THREE.CanvasTexture(c)
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}
