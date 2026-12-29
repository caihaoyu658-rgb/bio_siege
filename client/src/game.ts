// 一局游戏的总调度：连服务器、搭场景、每帧把输入 → 移动 → 开火 → 画面 → 界面 串起来。
import {fetchArt} from './forge'
import * as THREE from 'three'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { Actor, ModelFactory } from './actors'
import { addWeaponLights } from './grip'
import { Arsenal } from './arsenal'
import { Assets } from './assets'
import { Sound } from './audio'
import { Claws } from './claws'
import { Controller, type Body } from './controller'
import { Effects } from './effects'
import { HeroEffects } from './heroEffects'
import { bladeNames } from './heroBlades'
import { Hud, type MedalKind } from './hud'
import { MatchHud, playerLabel } from './matchHud'
import { Input } from './input'
import { Net } from './net'
import { PerformanceLog } from './performance'
import type { LagReporter } from './lagReports'
import { Radar } from './radar'
import { armorSpecs, type Protection } from './protection'
import { Beacon, objectiveHint, outcome } from './defuse'
import {
  F_CROUCH, F_DEAD, F_GROUND, HUMAN, ZOMBIE, infectionLineups,
  type JoinOptions, type RoomInfo, type RoomCommand, type RoomPreview,
  type MeMsg, type PlayerInfo, type RoundMsg, type Rules, type WeaponsFile, type WelcomeMsg, type ZombiesFile,
} from './types'
import { World } from './world'

const BASE_FOV = 74
const SEND_INTERVAL = 1 / 30

export interface Settings {
  smooth: boolean
  toggleAim: boolean
  crouchKey: 'KeyC' | 'KeyX' | 'KeyV'
  sens: number
  volume: number
}

export interface GameCallbacks {
  lagReporter: LagReporter
  onLoading(ratio: number, tip: string): void
  onReady(): void
  onPause(paused: boolean): void
  onGear?(zombies: string[], selected: string): void
  onRoom(room: RoomInfo, waiting: boolean, id: number, members: PlayerInfo[], map: string, mapId: string): void
  onPreview(preview: RoomPreview, respond: (join: boolean) => void): void
  onRoomNotice(message: string): void
  onExit(message: string): void
}

export class Game {
  performanceLog?: PerformanceLog
  readonly renderer: THREE.WebGLRenderer
  private scene = new THREE.Scene()
  private camera = new THREE.PerspectiveCamera(BASE_FOV, 1, 0.06, 500)
  private viewScene = new THREE.Scene()
  private viewCamera = new THREE.PerspectiveCamera(56, 1, 0.01, 10)
  readonly input: Input
  readonly sound = new Sound()
  private assets = new Assets()
  private hud = new Hud()
  private match = new MatchHud()
  private gearKey = ''
  private abilityEnd = 0
  private swingFeedback = 0
  private readyAt = 0
  private effects: Effects
  private heroEffects = new HeroEffects(this.scene)
  private beacon?: Beacon
  private net: Net | null = null

  private world: World | null = null
  private ctrl!: Controller
  private arsenal!: Arsenal
  private claws!: Claws
  private factory!: ModelFactory
  private rules!: Rules
  private weapons!: WeaponsFile
  private zombies!: ZombiesFile

  private myId = 0
  private seq = 0
  private infos = new Map<number, PlayerInfo>()
  private actors = new Map<number, Actor>()
  private bodies: Body[] = []
  private me: MeMsg = { hp: 100, maxHp: 100, w: '', mag: 0, res: 0, reload: 0, abl: 0, ablOn: 0, respawn: 0 }
  private round!: RoundMsg
  private room!: RoomInfo
  private radar = new Radar()
  private markAt = 0
  private preferredClass = ''

  private running = false
  private raf = 0
  private last = 0
  private sendAcc = 0
  private stride = 0
  private slowUntil = 0
  private frenzyUntil = 0
  private respawnAt = 0
  private spectating?: Actor
  private lastBeep = -1
  private fps = 60
  private growlAt = 0
  private fwd = new THREE.Vector3()
  private right = new THREE.Vector3()
  private up = new THREE.Vector3()
  private v1 = new THREE.Vector3()
  private v2 = new THREE.Vector3()
  private eye = new THREE.Vector3()

  constructor(canvas: HTMLCanvasElement, public settings: Settings, private cb: GameCallbacks) {
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' })
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping
    this.renderer.outputColorSpace = THREE.SRGBColorSpace
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap
    this.renderer.autoClear = false
    this.renderer.info.autoReset = false  // 汇总场景与第一人称两次绘制
    this.camera.rotation.order = 'YXZ'
    this.scene.add(this.camera)
    // 第一人称的枪和手单独一个场景、最后画：这样它永远盖在最上面，不会插进墙里
    addWeaponLights(this.viewScene)
    this.viewScene.add(this.viewCamera)
    // 环境反射：金属材质（枪、集装箱、特警的装备）本身几乎不反射漫射光，
    // 没有一张"周围环境"的图给它反射的话就是一片黑。这里用 three.js 自带的一个虚拟摄影棚。
    const pmrem = new THREE.PMREMGenerator(this.renderer)
    const envMap = pmrem.fromScene(new RoomEnvironment(), 0.04).texture
    pmrem.dispose()
    this.scene.environment = envMap
    this.viewScene.environment = envMap
    this.viewScene.environmentIntensity = 0.35
    this.effects = new Effects(this.scene,p=>this.sound.dragonBurst(p))
    this.input = new Input(canvas)
    this.input.onCancel = () => {
      if (!this.running) return
      this.arsenal.cancelSwing()
      this.claws.cancelSwing()
      this.net?.send({ t: 'cancel' })
    }
    this.input.onLockChange = (locked) => {
      if (!locked) this.performanceLog?.pause()
      if (this.running) this.cb.onPause(!locked)
    }
    this.sound.setVolume(settings.volume)
    window.addEventListener('resize', () => this.resize())
    this.resize()
  }

  resize(): void {
    const w = window.innerWidth, h = Math.max(1,window.innerHeight)
    const full = Math.min(window.devicePixelRatio,1.5)
    const ratio = this.settings.smooth ? Math.min(full*.8, Math.sqrt(1600*900/Math.max(1,w*h))) : full
    this.renderer.setDrawingBufferSize(w,h,ratio)
    this.camera.aspect = this.viewCamera.aspect = w / h
    this.camera.updateProjectionMatrix()
    this.viewCamera.updateProjectionMatrix()
  }

  // ===============================================================
  // 进入 / 离开
  // ===============================================================

  async start(options: JoinOptions): Promise<void> {
    void this.sound.ready()
    this.cb.onLoading(0, '连接服务器…')
    const net = new Net()
    this.net = net
    await net.connect()
    const welcome = await new Promise<WelcomeMsg>((resolve, reject) => {
      let timeout = 0
      const fail = (reason: string) => {
        clearTimeout(timeout)
        reject(new Error(reason))
      }
      const hello = (previewActive: boolean) => {
        timeout = window.setTimeout(() => fail('房间响应超时，请重试'), 10000)
        net.send({ t: 'hello', ...options, previewActive })
      }
      net.on('roomPreview', (preview: RoomPreview) => {
        // 已开战的私房先让玩家决定是否中途加入，阅读预览期间不占用席位。
        clearTimeout(timeout)
        this.cb.onPreview(preview, join => {
          if (this.net !== net) return
          if (!join) return fail('')
          this.cb.onLoading(0, '正在加入房间…')
          hello(false)
        })
      })
      net.on('welcome', m => { clearTimeout(timeout); resolve(m) })
      net.on('err', (m: { text: string }) => fail(m.text))
      net.onClose = () => fail('连接断开了')
      hello(options.action === 'join')
    })
    net.roughSync(welcome.time)
    let disconnected = false
    net.onClose = () => { disconnected = true }
    // 加载素材期间服务端的消息不能丢（尤其是"谁变成丧尸了"），先存起来，加载完再按顺序处理
    const backlog: { type: string; msg: any }[] = []
    const types = ['s', 'pi', 'left', 'me', 'room', 'round', 'spawn', 'tp', 'config', 'gear', 'result']
    for (const type of types) net.on(type, (msg) => backlog.push({ type, msg }))

    this.rules = welcome.rules
    this.room = welcome.room
    const own = welcome.players.find(p => p.id === welcome.id)!
    this.preferredClass = welcome.preferredClass ?? options.zclass
    this.weapons = { ...welcome.weapons, order: welcome.loadout }
    this.zombies = welcome.zombies
    this.myId = welcome.id
    await Promise.all([fetchArt(),fetchArt([welcome.map.id])])
    await this.assets.load(welcome.map.mats, this.renderer.capabilities.getMaxAnisotropy(),
      (r) => { if (net === this.net) this.cb.onLoading(r * 0.8, `加载素材 ${Math.round(r * 100)}%`) })
    if (this.net !== net) return
    if (disconnected) throw new Error('加载期间连接中断，请重新进入')
    this.hud.reset()
    this.match.reset()
    this.match.owned = welcome.ownedHeroes
    this.match.sources = welcome.heroSources
    this.cb.onGear?.(welcome.ownedZombies, this.preferredClass)
    this.swingFeedback = this.readyAt = this.abilityEnd = 0
    this.gearKey = ''
    this.radar.init(welcome.map)
    this.respawnAt = this.frenzyUntil = this.slowUntil = this.markAt = 0
    this.lastBeep = -1
    this.debugCam = null

    this.factory = new ModelFactory(this.assets, this.weapons)
    this.renderer.shadowMap.enabled = !!welcome.map.env.shadows
    this.world = new World(welcome.map, this.assets, this.scene, this.renderer)
    if (this.room.mode === 'defuse') this.beacon = new Beacon(this.scene)
    this.scene.environmentIntensity = welcome.map.env.envIntensity ?? 0.16
    this.ctrl = new Controller(this.world, this.rules)
    this.setupArsenal(welcome.loadout, own.skins)
    this.initKit(welcome.queued || welcome.loadout, welcome)
    this.claws = new Claws(this.zombies, {
      attack: () => {
        this.net?.send({ t: 'atk', d: [this.fwd.x, this.fwd.y, this.fwd.z] })
        this.sound.claw()
      },
      ability: () => this.net?.send({ t: 'abl', d: this.fwd.toArray() }),
    })
    this.viewCamera.add(this.claws.group)

    for (const info of welcome.players) this.onInfo(info)
    this.round = welcome.round
    this.match.phase(this.round, this.room.mode === 'infection')
    this.arsenal.restore(own.w)
    this.arsenal.setHero(own.heroId)
    this.arsenal.infiniteReserve = this.round.survivor === this.myId
    const sp = welcome.spawn
    this.seq = sp[5]
    this.applyTeam()
    this.ctrl.teleport(sp[1], sp[2], sp[3], sp[4])
    if (welcome.stance) {
      this.ctrl.pitch = welcome.stance.pitch
      this.ctrl.crouching = welcome.stance.crouch
      this.ctrl.onGround = welcome.stance.ground
      if (welcome.stance.crouch) this.ctrl.eyeHeight = this.rules.player.crouchEye
    }

    // 在加载页完成编译。首轮转身、变异、隐身、切换第一人称模型时不再临时等待驱动。
    this.cb.onLoading(0.85, '准备场景与角色光影…')
    const variants = this.factory.prepareVariants(this.zombies)
    await Promise.all([
      this.renderer.compileAsync(this.scene, this.camera),
      this.renderer.compileAsync(variants, this.camera, this.scene),
      this.renderer.compileAsync(this.viewScene, this.viewCamera),
    ])
    if (this.net !== net) return
    if (disconnected) throw new Error('加载期间连接中断，请重新进入')
    this.cb.onLoading(0.98, '准备首帧…')
    this.camera.position.set(this.ctrl.x, this.ctrl.eyeY, this.ctrl.z)
    this.camera.rotation.set(0, this.ctrl.yaw, 0)
    // 部分驱动会推迟到首次绘制才编译。在加载层下实际绘制常用变体。
    variants.position.copy(this.camera.position).addScaledVector(this.camera.getWorldDirection(this.fwd), 5)
    variants.position.y -= 1
    this.scene.add(variants)
    this.arsenal.group.visible = this.claws.group.visible = true
    try {
      this.renderer.clear()
      this.renderer.render(this.scene, this.camera)
      this.renderer.clearDepth()
      this.renderer.render(this.viewScene, this.viewCamera)
    } finally {
      this.scene.remove(variants)
      this.arsenal.group.visible = this.team === HUMAN
      this.claws.group.visible = this.team === ZOMBIE
      this.renderer.clear()
    }

    const handlers: Record<string, (m: any) => void> = {
      s: (m) => this.onSnapshot(m),
      perf: (m) => this.performanceLog?.serverTick(m),
      pong: (m) => this.performanceLog?.pong(m.c * 1000),
      pi: (m) => {
        for (const info of m.players as PlayerInfo[]) this.onInfo(info)
        if (this.staging) this.publishRoom()
      },
      left: (m) => { this.onLeft(m.id); this.publishRoom() },
      room: (m) => { this.room = m; this.publishRoom() },
      config: (m) => {
        Object.assign(this.rules, m.rules)
        Object.assign(this.zombies, m.zombies)
        this.weapons.weapons = m.weapons.weapons
        this.applyTeam() // 同阵营跨场也要刷新跳跃速度、体型和技能配置
        this.room = m.room
        this.gearKey = ''
        this.publishRoom()
      },
      kit: m=>{
        for(const node of document.querySelectorAll<HTMLElement>('.room-kit output'))node.textContent=m.text
        if(m.loadout)this.initKit(m.loadout,m,m.text)
      },
      gear: (m) => {
        this.match.owned = m.ownedHeroes
        this.match.sources = m.heroSources
        this.preferredClass = m.zc
        this.cb.onGear?.(m.ownedZombies, m.zc)
        this.setupArsenal(m.loadout, m.skins)
      },
      result: (m) => this.match.result(m, this.rules),
      notice: (m) => {
        if (this.staging) {
          if (m.startRejected) this.input.unlock()
          this.cb.onRoomNotice(m.text)
        } else this.hud.showBanner('提示', m.text, '', 1.5, Net.localNow())
      },
      swingResult: (m) => {
        const gain = m.kind === 'claw' ? this.zombies.attack.feedback :
          m.kind === 'heavy' ? this.rules.knife.heavy.feedback : this.rules.knife.light.feedback
        const force = THREE.MathUtils.clamp(gain, 0, 2)
        if (force > 0) this.sound.swing(m.hit, m.kind === 'heavy', force)
        if (m.hit) this.swingFeedback = .013 * force
        if (m.hit && m.kind === 'claw') this.hud.hitmarker(false, Net.localNow())
      },
      heroDown: (m) => {
        this.hud.feed(playerLabel(this.infos.get(m.by)), ZOMBIE, '击败英雄', playerLabel(this.infos.get(m.victim)), HUMAN)
        if (m.by === this.myId) this.awardMedal(Net.localNow(), 'hero')
        if (m.victim === this.myId) this.respawnAt = 0
      },
      chain: (m) => this.onChain(m),
      blink: (m) => this.onBlink(m),
      mark: (m) => {
        if (this.blind) return
        this.radar.mark(m.p, Net.localNow(), this.infos.get(m.id)?.name ?? '')
        this.sound.beep()
      },
      down: (m) => {
        this.hud.feed(playerLabel(this.infos.get(m.by)), ZOMBIE, '击倒', playerLabel(this.infos.get(m.victim)), HUMAN)
        if (m.victim === this.myId) this.respawnAt = Net.localNow() + this.respawnDelay
      },
      me: (m) => this.onMe(m),
      round: (m) => this.onRound(m),
      shot: (m) => this.onShot(m),
      hit: (m) => {
        this.onHit(m)
        if (m.armorBroken) this.hud.protectionHit('armor', true, m.absorbed, true)
      },
      hurt: (m) => {
        this.onHurt(m)
        if (m.absorbed || m.armorBroken) this.hud.protectionHit('armor', m.armorBroken, m.absorbed, false)
      },
      bioBlock: (m) => this.hud.protectionHit('bio', true, 0, m.by === this.myId),
      infect: (m) => this.onInfect(m),
      kill: (m) => this.onKill(m),
      atk: (m) => this.onAttack(m.id, m.kind),
      abl: (m) => this.onAbility(m),
      shieldHit: (m) => this.heroEffects.shieldHit(m.id, m.broken, Net.localNow()),
      spawn: (m) => this.onSpawn(m.list),
      tp: (m) => {
        if (!m.motion) this.performanceLog?.corrected()
        const [x, y, z] = m.p
        if (m.f === undefined) this.ctrl.teleport(x, y, z, this.ctrl.yaw)
        else this.ctrl.correct(x, y, z, !!(m.f & F_GROUND), !!(m.f & F_CROUCH), m.blink)
        this.seq = m.q
      },
      err: (m) => this.exit(m.text),
    }
    for (const [type, fn] of Object.entries(handlers)) net.on(type, fn)
    net.onClose = () => this.exit('和服务器的连接断开了')
    // 补上加载期间攒下的消息。只补"状态"类的；枪声、特效这些过去了就过去了。
    for (const { type, msg } of backlog) handlers[type](msg)

    this.performanceLog = new PerformanceLog(this.renderer, welcome, this.cb.lagReporter, this.settings)
    this.running = true
    this.last = Net.localNow()
    this.input.endFrame()
    this.frames = 0
    this.sampleStart = this.last
    this.cb.onReady()
    this.publishRoom()
    this.cb.onPause(!this.input.locked)
    this.raf = requestAnimationFrame(() => this.frame())
  }

  private get staging(): boolean {
    return !!this.room.code && this.round.state === 'waiting'
  }

  private publishRoom(): void {
    if (!this.running) return
    this.hud.show(!this.staging)
    this.cb.onRoom(this.room, this.staging, this.myId,
      [...this.infos.values()].filter(p => !p.bot), this.world!.data.name, this.world!.data.id)
  }

  roomCommand(command: RoomCommand): void {
    if (this.running && this.staging) this.net?.send(command)
  }

  startRound(): void {
    if (this.staging && this.room.host === this.myId) this.net?.send({ t: 'start' })
  }

  private exit(message: string): void {
    if (!this.running && !this.net) return
    this.stop()
    this.cb.onExit(message)
  }

  stop(): void {
    this.sound.cancelReload()
    this.performanceLog?.dispose()
    this.performanceLog = undefined
    this.running = false
    cancelAnimationFrame(this.raf)
    this.net?.close()
    this.net = null
    this.input.leaveRoom()
    for (const a of this.actors.values()) {
      this.scene.remove(a.group)
      a.dispose()
    }
    this.actors.clear()
    this.bodies.length = 0
    this.spectating = undefined
    this.infos.clear()
    this.beacon?.dispose()
    this.beacon = undefined
    if (this.world) {
      this.factory?.dispose()
      this.world.dispose(this.scene)
      this.world = null
      if (this.arsenal) {
        this.viewCamera.remove(this.arsenal.group)
        this.arsenal.dispose()
      }
      if (this.claws) {
        this.viewCamera.remove(this.claws.group)
        this.claws.dispose()
      }
    }
    this.effects.clear()
    this.heroEffects.clear()
    this.hud.show(false)
    this.match.reset()
    this.renderer.clear()
  }

  // ===============================================================
  // 我自己的状态
  // ===============================================================

  private initKit(chosen:string[], choice: Protection, text='准备期立即换装，开战后预选，仅本房有效'){
    const pvp = this.room.mode === 'tdm' || this.room.mode === 'defuse'
    for(const id of ['pause','waiting']){
      const host=document.getElementById(id)!.querySelector('.box')!
      let panel=host.querySelector<HTMLFormElement>('form.room-kit')
      if(!panel){
        panel=document.createElement('form')
        panel.className='room-kit'
        if (id === 'pause') host.querySelector('#btn-resume')!.after(panel)
        else host.querySelector('#waiting-kit')!.append(panel)
      }
      const fields=['primary','secondary','melee'].map((slot,i)=>{
        const s=document.createElement('select')
        s.setAttribute('aria-label',['主武器','副武器','近战'][i])
        for(const [key,w] of Object.entries(this.weapons.weapons)){
          if(w.slot===slot && (!this.availableKit || this.availableKit.includes(key)))s.add(new Option(w.name,key,false,key===chosen[i]))
        }
        return s
      })
      const guard = document.createElement('select')
      guard.className = 'kit-guard'
      guard.setAttribute('aria-label', pvp ? '护甲' : '防化服')
      if (pvp) {
        for (const [key, spec] of Object.entries(armorSpecs)) {
          const label = spec.points ? `${spec.name} ${spec.points} · 减伤 ${spec.reduction}%` +
            (spec.speedPenalty ? ` · 移速 −${spec.speedPenalty}%` : '') : spec.name
          guard.add(new Option(label, key, false, key === choice.armor))
        }
      } else {
        const refill = this.room.mode === 'coop' ? '每波' : '每小局'
        guard.add(new Option(`防化服 · ${refill}挡 1 次爪击`, 'on', false, choice.bioSuit))
        guard.add(new Option('不穿防化服', 'off', false, !choice.bioSuit))
      }
      const button=document.createElement('button'), status=document.createElement('output')
      button.textContent='确认配装'
      status.textContent=text
      panel.replaceChildren(...fields,guard,button,status)
      panel.onsubmit=e=>{
        e.preventDefault()
        this.net?.send({t:'kit',loadout:fields.map(f=>f.value),
          ...(pvp ? {armor:guard.value} : {bioSuit:guard.value === 'on'})})
      }
    }
  }
  availableKit?:string[]
  private setupArsenal(loadout: string[], skins: Record<string,string>): void {
    const key = JSON.stringify([loadout, skins])
    if (this.gearKey === key) return
    if (this.arsenal && this.arsenal.group.parent) {
      this.viewCamera.remove(this.arsenal.group)
      this.arsenal.dispose()
    }
    this.gearKey = key
    this.hud.invalidateSlots()
    this.weapons.order = loadout
    this.arsenal = new Arsenal(this.weapons, this.factory, {
      fire: (w, dirs, heavy) => this.onFire(w, dirs, heavy),
      reload: (_w, dur) => { this.net?.send({ t: 'reload' }); this.sound.reload(dur) },
      switched: (w) => { this.net?.send({ t: 'sw', w }); this.sound.switchWeapon() },
      empty: () => this.sound.empty(),
    }, this.rules, skins)
    this.arsenal.setHero(this.myInfo?.heroId ?? '')
    this.arsenal.group.visible = this.team === HUMAN
    this.viewCamera.add(this.arsenal.group)
  }

  private get blind(): boolean {
    return this.team === ZOMBIE && this.myInfo?.zc === 'brute' && this.alive &&
      this.round?.state === 'playing' && Net.localNow() < this.abilityEnd
  }

  private get myInfo(): PlayerInfo | undefined {
    return this.infos.get(this.myId)
  }

  private get team(): number {
    return this.myInfo?.team ?? HUMAN
  }

  private get alive(): boolean {
    return this.myInfo?.alive ?? true
  }

  /** 阵营或丧尸类型变了：换手里的东西、换移动参数。 */
  private applyTeam(): void {
    const info = this.myInfo
    if (!info) return
    const zombie = info.team === ZOMBIE
    this.radar.clear()
    this.hud.setTeam(info.team)
    this.arsenal.group.visible = !zombie
    this.claws.group.visible = zombie
    if (zombie) {
      const zc = this.zombies.classes[info.zc]
      this.claws.setClass(info.zc, info.mother)
      this.ctrl.scale = zc.scale * (info.mother ? this.zombies.mother.scale : 1)
      this.ctrl.jumpSpeed = this.rules.player.jumpSpeed * zc.jumpMul
    } else {
      this.ctrl.scale = 1
      this.ctrl.jumpSpeed = this.rules.player.jumpSpeed
    }
  }

  private currentSpeed(now: number): number {
    const info = this.myInfo
    if (info?.hero) return this.rules.player.speed * this.rules.heroes.classes[info.heroId].speedMul
    if (!info || info.team === HUMAN) {
      const penalty = this.me.armorPoints && this.me.armor ? armorSpecs[this.me.armor].speedPenalty : 0
      return this.rules.player.speed * this.arsenal.cfg.speedMul * (1 - penalty / 100)
    }
    const zc = this.zombies.classes[info.zc]
    let v = zc.speed * (info.mother ? this.zombies.mother.speedMul : 1)
    if (now < this.frenzyUntil || this.blind) v *= zc.ability.speedMul ?? 1
    if (now < this.slowUntil) v *= 0.55
    return v
  }

  // ===============================================================
  // 服务端消息
  // ===============================================================

  private onInfo(info: PlayerInfo): void {
    const prev = this.infos.get(info.id)
    this.infos.set(info.id, info)
    if (!info.alive || info.heroId !== prev?.heroId) this.heroEffects.stop(info.id)
    if(info.id===this.myId && this.arsenal)this.arsenal.setHero(info.heroId)
    if (prev && !prev.hero && info.hero) {
      const hero = this.rules.heroes.classes[info.heroId]
      this.hud.feed(playerLabel(info), HUMAN, '晋升', hero.name, HUMAN)
      if (info.id === this.myId) {
        this.performanceLog?.mark('hero')
        this.sound.horn()
        const tip = hero.blinkEvery
          ? `每 ${hero.blinkEvery} 次轻击沿移动方向瞬移 · E ${hero.ability.name} 提高轻击伤害`
          : bladeNames[info.heroId]+' · E '+hero.ability.name
        this.hud.showBanner(hero.name, tip, 'gold', 3, Net.localNow())
      }
    }
    if (info.id === this.myId) {
      if (prev && (prev.team !== info.team || (prev.alive && !info.alive))) {
        this.hud.clearMedal()
        this.sound.cancelReload()
      }
      if (prev && !prev.hero && info.hero) this.sound.cancelReload()
      if (!prev || prev.team !== info.team || prev.zc !== info.zc || prev.mother !== info.mother) {
        if (this.arsenal) this.applyTeam()
      }
      if (prev && prev.alive !== info.alive) {
        this.abilityEnd = this.frenzyUntil = this.slowUntil = 0
        if (info.alive) this.respawnAt = 0
      }
      if (prev && prev.level < info.level && info.team === ZOMBIE) {
        this.hud.showBanner('感染等级 Lv.' + info.level, '生命上限提升至 ' + info.maxHp, 'red', 2.5, Net.localNow())
      }
      return
    }
    let actor = this.actors.get(info.id)
    if (!actor) {
      if (!this.factory) return
      actor = new Actor(info, this.factory, this.zombies, this.rules)
      this.actors.set(info.id, actor)
      this.scene.add(actor.group)
    } else {
      actor.setInfo(info)
    }
  }

  private onLeft(id: number): void {
    this.heroEffects.stop(id)
    const actor = this.actors.get(id)
    if (actor) {
      this.scene.remove(actor.group)
      actor.dispose()
      this.actors.delete(id)
    }
    this.infos.delete(id)
  }

  private onSnapshot(m: { time: number; p: number[][] }): void {
    this.performanceLog?.snapshot(m.time)
    for (const row of m.p) {
      if (row[0] === this.myId) continue
      this.actors.get(row[0])?.push(m.time, row[1], row[2], row[3], row[4], row[5], row[6])
    }
  }

  private onMe(m: MeMsg): void {
    const now = Net.localNow()
    this.me = m
    this.readyAt = now + m.abl
    this.abilityEnd = now + m.ablOn
    if (this.team === ZOMBIE && this.myInfo?.zc === 'ripper') this.frenzyUntil = this.abilityEnd
    if (this.team === HUMAN) {
      if (m.ammo) {
        for (const [id, [mag, res]] of Object.entries(m.ammo)) this.arsenal.sync(id, mag, res, now)
      } else this.arsenal.sync(m.w, m.mag, m.res, now)
    } else this.claws.abilityReadyAt = now + m.abl
    if (!this.running) {
      if (this.team === HUMAN) this.arsenal.restoreCooldown(now, m.attack ?? 0, m.reload)
      else this.claws.restoreCooldown(now, m.attack ?? 0)
      const hero = this.myInfo?.heroId
      if (hero && this.alive && m.ablOn > 0) {
        const span = this.rules.heroes.classes[hero].ability.duration
        this.heroEffects.cast(this.myId, hero, this.ctrl, now + m.ablOn - span, span)
      }
    }
    if (m.respawn > 0) this.respawnAt = now + m.respawn
  }

  private onSpawn(list: number[][]): void {
    const t = this.net!.serverNow()
    for (const [id, x, y, z, yaw, seq] of list) {
      if (id === this.myId) {
        this.performanceLog?.mark('respawn')
        this.ctrl.teleport(x, y, z, yaw)
        this.seq = seq
        if (this.room.mode === 'tdm' || this.room.mode === 'defuse' || (this.room.mode === 'coop' && this.round.state === 'playing')) this.arsenal.refill(true)
        this.respawnAt = 0
        this.claws?.reset(Net.localNow())
      } else {
        this.actors.get(id)?.resetTo(t, x, y, z, yaw)
      }
    }
  }

  private gunfightPhase(m: RoundMsg, now: number): void {
    const blue = this.myInfo?.side === 'blue'
    if (m.state === 'prep') {
      this.radar.clear()
      this.effects.clear()
      this.arsenal.infiniteReserve = false
      if (m.bomb) this.hud.showBanner(blue ? '蓝队 · 防守' : '红队 · 进攻',
        blue ? '守住 A / B 点 · 按住 E 拆除' : '到 A / B 点按住 E 安放装置',blue?'blue':'red',4,now)
      else this.hud.showBanner(blue ? '你是蓝队' : '你是红队',
        `先得 ${this.rules.tdm.scoreLimit} 分获胜 · 无友伤`, blue ? 'blue' : 'red', 4, now)
    } else if (m.state === 'playing') {
      this.sound.horn()
    } else if (m.state === 'ended') {
      const draw = m.winner === 'draw'
      if (!draw) this.sound.jingle(m.winner === this.myInfo?.side)
      this.hud.showBanner(draw ? '平局' : m.winner === 'blue' ? '蓝队胜利' : '红队胜利',
        m.bomb ? outcome[m.bomb.reason] : `蓝队  ${m.scores?.blue}  ∶  ${m.scores?.red}  红队`, draw ? '' : m.winner === 'blue' ? 'blue' : 'red', 5, now)
      if (m.bomb?.site && m.bomb.reason==='exploded') {
        const point = this.v1.fromArray(m.bomb.sites[m.bomb.site])
        point.y += .34
        this.effects.burst(point,0xff7029,96)
        this.sound.dragonBurst(point)
      }
    } else {
      if (this.staging) this.input.unlock()
      this.hud.showBanner('等待对手', '需要至少两名真人', '', 3, now)
    }
  }

  private onRound(m: RoundMsg): void {
    const prev = this.round
    this.round = m
    this.match.phase(m, this.room.mode === 'infection')
    this.arsenal.infiniteReserve = m.survivor === this.myId
    if (this.staging) this.input.unlock()
    const now = Net.localNow()
    const coop = this.room.mode === 'coop'
    if (m.state !== prev.state) {
      this.heroEffects.clear()
      if (m.state !== 'playing') this.sound.cancelReload()
      if (m.state === 'prep' || m.state === 'waiting') this.hud.clearMedal()
      this.performanceLog?.mark('round')
      this.publishRoom()
      if (this.room.mode === 'tdm' || this.room.mode === 'defuse') {
        this.gunfightPhase(m, now)
        return
      }
      if (m.state === 'prep') {
        if (this.myInfo?.zc !== this.preferredClass) this.setZClass(this.preferredClass)
        this.radar.clear()
        this.arsenal.refill(true)
        this.arsenal.infiniteReserve = false
        this.effects.clear()
        this.abilityEnd = this.readyAt = this.slowUntil = this.frenzyUntil = 0
        this.hud.showBanner(`第 ${m.n} 局`, coop ? `守住 ${m.waves} 波进攻 · 真人全员倒下即失败` : '倒计时后随机选择初始感染体，寻找防守点', 'green', 4, now)
      } else if (m.state === 'playing') {
        this.sound.horn()
        if (coop) {
          this.arsenal.refill()
          this.hud.showBanner('第 1 波', '与队友汇合 · 每波开始恢复生命与弹药', 'blue', 3, now)
        } else if (this.team === ZOMBIE) {
          this.hud.showBanner(this.myInfo?.mother ? '你是母体' : '你是普通感染体', '去感染所有人类', 'red', 4, now)
        } else this.hud.showBanner('感染体出现了', m.heroLimit ? `坚持到最后 ${m.heroTrigger} 人按 H 选择英雄` : '活到倒计时结束', 'red', 3.5, now)
      } else if (m.state === 'ended') {
        const humanWin = m.winner === 'human'
        const iWin = (this.team === HUMAN) === humanWin
        this.sound.jingle(iWin)
        this.hud.showBanner(humanWin ? '人类胜利' : '感染体胜利', m.cleared ? '感染体已全部出局' : humanWin ? '幸存者撑到了最后' : coop ? '小队全员倒下' : '人类已全部失守',
          humanWin ? 'blue' : 'red', 6, now)
      } else if (m.state === 'waiting') {
        this.hud.showBanner('等待玩家', '至少需要两个人才能开始', '', 3, now)
      }
    } else if (m.state==='playing' && m.bomb?.site && !prev.bomb?.site) {
      this.lastBeep = -1
      this.hud.showBanner(m.bomb.site+' 点已安放',this.myInfo?.side==='red'?'掩护装置直至引爆':'赶往目标 · 按住 E 拆除','gold',2,now)
    } else if (coop && m.state === 'playing' && m.wave > prev.wave) {
      this.arsenal.refill()
      this.sound.horn()
      this.hud.showBanner(`第 ${m.wave} 波`, m.wave === m.waves ? '母体来袭 · 最后防线' : '已恢复生命与弹药', 'red', 3, now)
    }
    if (m.survivor && m.survivor !== prev.survivor) {
      const name = playerLabel(this.infos.get(m.survivor))
      const tip = this.myInfo?.hero ? bladeNames[this.myInfo.heroId]+' · 击杀即淘汰' : this.myInfo?.canTransform ? '备弹无限 · 按 H 选择变身' : '备弹无限'
      this.hud.showBanner('最后的幸存者', m.survivor === this.myId ? tip : name, 'gold', 3, now)
    }
  }

  private onShot(m: { heavy?:boolean; id: number; w: string; o: number[]; e: number[][] }): void {
    const actor = this.actors.get(m.id)
    const from = this.v1.set(m.o[0], m.o[1] - 0.14, m.o[2])
    if (actor && !actor.muzzle(from)) {
      // 弹道从枪口附近出发，而不是从对方眼睛里射出来
      from.x += -Math.sin(actor.yaw) * 0.7
      from.z += -Math.cos(actor.yaw) * 0.7
    }
    if(!this.weapons.weapons[m.w])return
    if(m.id!==this.myId)this.sound.shot(m.w, from)
    else if (this.arsenal.current === m.w) this.arsenal.muzzle(from, this.viewCamera, this.camera)
    if (this.blind) return
    if (this.weapons.weapons[m.w].slot === 'melee') {
      actor?.playAttack(Net.localNow(), m.heavy ? 'heavy' : 'light')
      return
    }
    this.effects.flash(from)
    for (const e of m.e) {
      const to = this.v2.set(e[0], e[1], e[2])
      if(m.w==='tianlong')this.effects.fly(from,to)
      else this.effects.tracer(from, to)
      this.remoteImpact(m.o, to)
    }
  }

  /** 别人的子弹打在哪了：再从他的枪口打一条射线，落点是墙就画弹孔，否则就是打中了丧尸。 */
  private remoteImpact(o: number[], to: THREE.Vector3): void {
    const dx = to.x - o[0], dy = to.y - o[1], dz = to.z - o[2]
    const dist = Math.hypot(dx, dy, dz)
    if (dist < 0.01 || !this.world) return
    const hit = this.world.raycast(o[0], o[1], o[2], dx / dist, dy / dist, dz / dist, dist + 0.4)
    if (hit && Math.abs(hit.t - dist) < 0.3) this.effects.impact(to, hit.nx, hit.ny, hit.nz)
    else if (dist < 149 && to.distanceTo(this.eye) > 1.8) {
      // 打在我自己身上的那几枪不画血花：粒子贴在镜头前面会糊住整个屏幕
      const dir = new THREE.Vector3(dx / dist, dy / dist, dz / dist)
      this.effects.splat(to, dir, 6)
    }
  }

  private awardMedal(now: number, kind: MedalKind, head = false, eliminated = false): void {
    const chain = this.hud.medal(now, kind, head, eliminated)
    this.sound.medal(kind, head, chain)
  }

  private onHit(m: { eliminated?: boolean; target: number; dmg: number; head: boolean; kill: boolean; p: number[] }): void {
    const now = Net.localNow()
    this.hud.hitmarker(m.head, now)
    // hit 仅发给攻击者，随后全房的 kill 广播只做战报和场景反馈。
    if (m.kill) this.awardMedal(now, this.myInfo?.side ? 'human' : 'mutant', m.head, m.eliminated)
    else this.sound.hitmarker(m.head)
    this.actors.get(m.target)?.hitFlash(now)
    const p = this.v1.set(m.p[0], m.p[1], m.p[2]).project(this.camera)
    if (p.z < 1) {
      this.hud.damageNumber((p.x * 0.5 + 0.5) * window.innerWidth, (-p.y * 0.5 + 0.5) * window.innerHeight, m.dmg, m.head)
    }
  }

  private onHurt(m: { by: number; dmg: number; kb: number[]; slow: number }): void {
    this.performanceLog?.mark('hurt')
    const now = Net.localNow()
    this.ctrl.impulse(m.kb[0], 0, m.kb[1], now)
    this.slowUntil = Math.max(this.slowUntil, now + m.slow)
    const attacker = this.actors.get(m.by)
    const heading = attacker ? Math.atan2(attacker.x-this.eye.x, this.eye.z-attacker.z) : undefined
    this.hud.hurtFlash(Math.min(0.6, 0.24 + m.dmg / 600), heading)
    this.sound.hurt()
  }

  private onInfect(m: { victim: number; by: number; mother?: boolean }): void {
    if (m.victim === this.myId) this.performanceLog?.mark('infected')
    const now = Net.localNow()
    const victim = this.infos.get(m.victim)
    const by = this.infos.get(m.by)
    const actor = this.actors.get(m.victim)
    const pos = actor ? this.v1.set(actor.x, actor.y, actor.z) : null
    if (pos && !this.blind) this.effects.burst(pos, 0x7dff5a, 50)
    // 同时变异时只播放母体的音效，普通感染不受影响。
    if (m.by !== 0 || m.mother !== false) this.sound.infect(m.victim === this.myId ? null : pos)
    if (m.by !== 0 && m.by === this.myId) this.awardMedal(now, 'infect')
    if (m.by === 0) {
      if (victim) this.hud.feed(playerLabel(victim), ZOMBIE, '变异为', m.mother === false ? '普通感染体' : '母体', ZOMBIE)
    } else if (victim && by) {
      this.hud.feed(playerLabel(by), ZOMBIE, '感染了', playerLabel(victim), HUMAN)
    }
    if (m.victim === this.myId && m.by !== 0) {
      this.hud.showBanner('你被感染了', '去抓剩下的人类 · 右键或 E 使用技能', 'red', 3.5, now)
      this.hud.hurtFlash(1)
    }
    if (m.victim === this.myId) this.claws.reset(now)
  }

  private get respawnDelay(): number {
    return this.room.mode === 'tdm' ? this.rules.tdm.respawn : this.rules.zombieRespawn
  }

  private onKill(m: { victim: number; by: number; w: string; head: boolean; eliminated: boolean }): void {
    const victim = this.infos.get(m.victim)
    const by = this.infos.get(m.by)
    if (victim && by) {
      const gun = by.hero && this.weapons.weapons[m.w]?.slot === 'melee' ? bladeNames[by.heroId] : this.weapons.weapons[m.w]?.name ?? ''
      this.hud.feed(playerLabel(by), by.side === 'red' ? ZOMBIE : HUMAN, `${gun}${m.head ? ' 爆头' : ''}${m.eliminated ? ' 淘汰' : ''}`, playerLabel(victim), victim.side === 'blue' ? HUMAN : ZOMBIE)
    }
    const actor = this.actors.get(m.victim)
    if (actor && actor.info.team === ZOMBIE) this.sound.fall(this.v1.set(actor.x, actor.y + 1, actor.z))
    if (m.victim === this.myId) this.respawnAt = m.eliminated ? 0 : Net.localNow() + this.respawnDelay
  }

  private onAttack(id: number, kind?: 'light' | 'heavy'): void {
    const actor = this.actors.get(id)
    if (!actor) return
    actor.playAttack(Net.localNow(), kind)
    const pos = this.v1.set(actor.x, actor.y + 1.2, actor.z)
    if (actor.info.team === HUMAN) this.sound.shot('knife', pos)
    else this.sound.claw(pos)
  }

  private onChain(m: {id:number; target:number; dur:number}): void {
    const point = (id: number) => {
      if (id === this.myId) return this.eye.clone().addScaledVector(this.up, -.24).addScaledVector(this.right, .18)
      const actor = this.actors.get(id)
      return actor ? new THREE.Vector3(actor.x, actor.y + 1.2, actor.z) : null
    }
    this.effects.chain(m.dur, () => {
      const from = this.infos.get(m.id), target = this.infos.get(m.target)
      if (this.blind || this.round.state !== 'playing' || !from?.alive || !target?.alive || target.team !== HUMAN) return null
      const a = point(m.id), b = point(m.target)
      return a && b ? [a, b] : null
    })
  }

  private onBlink(m: {id: number; time: number; from: number[]; p: number[]}): void {
    const from = this.v1.fromArray(m.from), to = this.v2.fromArray(m.p)
    const local = m.id === this.myId
    const actor = this.actors.get(m.id)
    if (actor) {
      // 在普通快照之间插入紧挨的两个位置，避免远端角色滑到落点。
      actor.push(m.time - .001, from.x, from.y, from.z, actor.yaw, actor.pitch, actor.flags)
      actor.push(m.time, to.x, to.y, to.z, actor.yaw, actor.pitch, actor.flags)
    }
    this.sound.ability('blink', local ? null : to)
    if (this.blind) return
    if (local || (actor && actor === this.spectating)) this.heroEffects.blink(m.id, Net.localNow())
    else this.effects.blink(from, to)
  }

  private onAbility(m: { id: number; a: string; dur: number }): void {
    const now = Net.localNow()
    if (m.id === this.myId) {
      const info = this.myInfo
      if (info?.hero) this.heroEffects.cast(m.id, m.a, this.ctrl, now, m.dur)
      const ab = info?.team === ZOMBIE ? this.zombies.classes[info.zc].ability : null
      this.abilityEnd = now + m.dur
      if (m.a === 'brute') {
        this.effects.clear()
        this.heroEffects.clear()
        this.radar.clear()
      }
      this.sound.ability(m.a)
      if (ab) this.claws.abilityReadyAt = now + ab.cooldown
      if (m.a === 'frenzy') this.frenzyUntil = now + m.dur
      if (m.a === 'leap' && ab) {
        // 飞扑：朝准星的水平方向猛冲出去，带一点向上的速度
        const len = Math.hypot(this.fwd.x, this.fwd.z) || 1
        this.ctrl.vx = this.fwd.x / len * (ab.forward ?? 12)
        this.ctrl.vz = this.fwd.z / len * (ab.forward ?? 12)
        this.ctrl.impulse(0, ab.up ?? 6, 0, now, m.dur)
      }
      return
    }
    const actor = this.actors.get(m.id)
    if (!actor) return
    const pos = this.v1.set(actor.x, actor.y, actor.z)
    this.sound.ability(m.a, pos)
    if (this.blind || m.a === 'cloak') return
    if (actor.info.hero) this.heroEffects.cast(m.id, m.a, actor, now, m.dur)
    else this.effects.burst(pos, m.a === 'ironhide' ? 0x6fb6ff : 0xff7a3a, 24)
  }

  // ===============================================================
  // 开枪（本地这一侧）
  // ===============================================================

  private onFire(weapon: string, dirs: THREE.Vector3[], heavy = false): void {
    const net = this.net!
    const o = this.eye
    net.send({
      t: 'fire', w: weapon, heavy,
      o: [+o.x.toFixed(3), +o.y.toFixed(3), +o.z.toFixed(3)],
      d: dirs.map((d) => [+d.x.toFixed(4), +d.y.toFixed(4), +d.z.toFixed(4)]),
      // 告诉服务端"我开枪时看到的是哪一刻的世界"，它会把靶子倒带回那个时刻再判定
      rt: +(net.serverNow() - this.rules.interpDelay).toFixed(3),
    })
    this.sound.shot(weapon)
    if(weapon==='tianlong')return
    if (this.arsenal.cfg.slot === 'melee') return
    const muzzle = this.arsenal.muzzle(this.v1, this.viewCamera, this.camera)
    if (!this.arsenal.scoped) this.effects.flash(muzzle)
    const range = this.weapons.weapons[weapon].range
    // 下面全是"演出"：弹道、弹孔、血花先在本地画出来，不等服务端。伤害以服务端回的 hit 消息为准。
    for (const d of dirs) {
      const wall = this.world!.raycast(o.x, o.y, o.z, d.x, d.y, d.z, range)
      let best = wall ? wall.t : range
      let hitActor = false
      for (const a of this.actors.values()) {
        if (!a.alive || (a.info.side ? a.info.side === this.myInfo?.side || a.info.shieldUntil > net.serverNow() : a.info.team !== ZOMBIE)) continue
        const h = a.rayHit(o.x, o.y, o.z, d.x, d.y, d.z)
        if (h && h[0] < best) {
          best = h[0]
          hitActor = true
        }
      }
      const end = this.v2.copy(o).addScaledVector(d, best)
      this.effects.tracer(muzzle, end)
      if (hitActor) this.effects.splat(end, d, 9)
      else if (wall) this.effects.impact(end, wall.nx, wall.ny, wall.nz)
    }
  }

  // ===============================================================
  // 每一帧
  // ===============================================================

  private frame(): void {
    if (!this.running) return
    this.raf = requestAnimationFrame(() => this.frame())
    // 准备房只用房间消息更新界面。场景已经预热，等房主开局再恢复渲染。
    if (this.staging) {
      this.last = this.sampleStart = Net.localNow()
      this.frames = 0
      this.input.endFrame()
      return
    }
    this.tick()
  }

  private frames = 0
  private sampleStart = 0

  /** 淘汰后只跟随存活的队友，不改变本人的服务器位置。 */
  private spectatorTarget(): Actor | undefined {
    if (!this.myInfo?.eliminated || this.round.state !== 'playing') return
    const current = this.spectating
    const cycle = this.input.locked && this.input.hit('Space')
    const ally = (a:Actor) => a.alive && a.info.team === this.team && a.info.side === this.myInfo?.side
    if (!cycle && current && ally(current) && this.actors.has(current.info.id)) return current
    const choices = [...this.actors.values()].filter(ally)
    if (!choices.length) return
    const index = current ? choices.indexOf(current) : -1
    return choices[(index + 1) % choices.length]
  }

  private tick(): void {
    const now = Net.localNow()
    const dt = Math.min(0.05, Math.max(0.0001, now - this.last))
    this.last = now
    this.frames++
    if (now - this.sampleStart >= 0.6) {
      this.fps = this.frames / (now - this.sampleStart)
      this.frames = 0
      this.sampleStart = now
    }
    const net = this.net!
    const input = this.input
    const ctrl = this.ctrl
    const alive = this.alive
    const active = input.locked && alive && !this.staging && this.round.state !== 'ended'
      && (!this.myInfo?.side || this.round.state === 'playing')
    this.performanceLog?.begin(now * 1000, input.locked && !this.staging, !!(input.mouseDX || input.mouseDY),
      this.infos.size, this.round.state, net.rtt)
    const human = this.team === HUMAN

    // ---- 视角 ----
    if (input.locked) {
      const k = 0.0022 * this.settings.sens / (human ? this.arsenal.zoomFactor : 1)
      ctrl.yaw -= input.mouseDX * k
      ctrl.pitch = THREE.MathUtils.clamp(ctrl.pitch - input.mouseDY * k, -1.54, 1.54)
    }

    // ---- 移动 ----
    ctrl.speed = this.currentSpeed(now)
    if (alive) {
      this.bodies.length = 0
      for (const actor of this.actors.values()) {
        const body = actor.collisionBody
        if (body) this.bodies.push(body)
      }
      ctrl.update(dt, {
        forward: active ? (input.held('KeyW') ? 1 : 0) - (input.held('KeyS') ? 1 : 0) : 0,
        right: active ? (input.held('KeyD') ? 1 : 0) - (input.held('KeyA') ? 1 : 0) : 0,
        // 即使两帧之间已经松开，短按仍应送到固定步长的物理缓冲。
        jump: active && (input.hit('Space') || input.held('Space')),
        crouch: active && input.held(this.settings.crouchKey),
      }, now, this.bodies)
      if (ctrl.landed > 5) this.sound.land(ctrl.landed)
      if (ctrl.onGround && ctrl.horizontalSpeed > 2) {
        this.stride += ctrl.horizontalSpeed * dt
        if (this.stride > 2.4) {
          this.stride = 0
          this.sound.step(!human)
        }
      }
    }

    // ---- 镜头 ----
    const cam = this.camera
    const target = this.spectating = this.spectatorTarget()
    const deadDrop = alive || this.myInfo?.eliminated ? 0 : THREE.MathUtils.clamp((now - (this.respawnAt - this.respawnDelay)) * 2.5, 0, 1)
    cam.position.set(ctrl.viewX, ctrl.eyeY - deadDrop * 1.2, ctrl.viewZ)
    cam.rotation.set(ctrl.pitch, ctrl.yaw, alive ? this.swingFeedback : deadDrop * 0.5)
    this.swingFeedback *= Math.exp(-22 * dt)
    if (target) {
      const eye = (target.flags & F_CROUCH) ? this.rules.player.crouchEye : this.rules.player.eye
      cam.position.set(target.x, target.y + eye * Math.min(target.scale, 1.08), target.z)
      cam.rotation.set(target.pitch, target.yaw, 0)
    }
    if (this.debugCam) {
      cam.position.set(this.debugCam[0], this.debugCam[1], this.debugCam[2])
      cam.rotation.set(this.debugCam[4], this.debugCam[3], 0)
    }
    const zoom = human && alive ? this.arsenal.zoomFactor : 1
    const fov = BASE_FOV / zoom + (now < this.frenzyUntil ? 8 : 0)
    if (Math.abs(cam.fov - fov) > 0.01) {
      cam.fov += (fov - cam.fov) * Math.min(1, dt * 18)
      cam.updateProjectionMatrix()
    }
    cam.updateMatrixWorld()
    this.eye.copy(cam.position)
    this.fwd.set(0, 0, -1).applyQuaternion(cam.quaternion)
    this.right.set(1, 0, 0).applyQuaternion(cam.quaternion)
    this.up.set(0, 1, 0).applyQuaternion(cam.quaternion)
    this.sound.setListener(this.eye, this.fwd)
    if (active && input.hit('KeyG') && now > this.markAt) {
      const hit = this.world!.raycast(this.eye.x, this.eye.y, this.eye.z, this.fwd.x, this.fwd.y, this.fwd.z, 40)
      const p = this.v1.copy(this.eye).addScaledVector(this.fwd, hit?.t ?? 15)
      net.send({ t: 'mark', p: p.toArray() })
      this.markAt = now + 2
    }

    // ---- 武器 / 爪子 ----
    if (this.myInfo) this.match.choose(input, active, this.myInfo, this.rules, this.round,
      id => net.send({ t: 'hero', id }))
    if (human) {
      if (active && this.myInfo?.hero && input.hit('KeyE')) net.send({ t: 'abl', d: this.fwd.toArray() })
      const [dp, dy] = this.arsenal.update(dt, now, input, ctrl, active, this.fwd, this.right, this.up, this.settings.toggleAim)
      ctrl.pitch = THREE.MathUtils.clamp(ctrl.pitch + dp, -1.54, 1.54)
      ctrl.yaw += dy
    } else {
      this.claws.update(dt, now, input, ctrl, active)
    }

    // ---- 把自己的位置报给服务端 ----
    this.sendAcc += dt
    if (this.sendAcc >= SEND_INTERVAL && alive) {
      this.sendAcc = 0
      net.send({
        t: 'm', q: this.seq,
        use: this.room.mode==='defuse' ? active && input.held('KeyE') : undefined,
        move: this.myInfo?.heroId === 'falcon' ? [+ctrl.wishX.toFixed(4), +ctrl.wishZ.toFixed(4)] : undefined,
        p: [+ctrl.x.toFixed(3), +ctrl.y.toFixed(3), +ctrl.z.toFixed(3)],
        r: [+ctrl.yaw.toFixed(4), +ctrl.pitch.toFixed(4)],
        f: (ctrl.onGround ? 1 : 0) | (ctrl.crouching ? 2 : 0),
      })
    }

    // ---- 其他人 ----
    const renderTime = net.serverNow() - this.rules.interpDelay
    const team = this.myInfo?.side || this.team
    let humans = 0, zombies = 0
    for (const info of this.infos.values()) {
      if (info.team === HUMAN) humans += info.alive ? 1 : 0
      else if (!info.eliminated) zombies++
    }
    // 开镜时保持头顶文字的屏幕尺寸，避免四倍镜把队友名牌、残血标记一起放大。
    const labelScale = Math.min(1,Math.tan(cam.fov*Math.PI/360) / Math.tan(BASE_FOV*Math.PI/360))
    for (const a of this.actors.values()) {
      a.update(renderTime, now, dt, team, this.eye, this.settings.smooth, labelScale)
      if (a === target || (this.blind && a.info.team === HUMAN)) a.group.visible = false
      if (a.stepped) {
        a.stepped = false
        const d = Math.hypot(a.x - this.eye.x, a.z - this.eye.z)
        if (d < 22) this.sound.step(a.info.team === ZOMBIE, this.v1.set(a.x, a.y, a.z))
      }
    }
    if (now > this.growlAt) {
      // 附近的丧尸时不时吼一声：看不见的时候也能听出它们在哪
      this.growlAt = now + 1.5 + Math.random() * 2.5
      const near = [...this.actors.values()].filter((a) => a.info.team === ZOMBIE && a.alive && !(a.flags & F_DEAD)
        && Math.hypot(a.x - this.eye.x, a.z - this.eye.z) < 28)
      if (near.length) {
        const a = near[Math.floor(Math.random() * near.length)]
        this.sound.growl(this.v1.set(a.x, a.y + 1.4, a.z), a.info.mother)
      }
    }

    this.effects.update(dt)
    this.heroEffects.update(now, this.debugCam ? 0 : target?.info.id ?? this.myId, cam.aspect)
    this.world?.update(now)
    this.radar.draw(now, target ?? ctrl, this.actors, team, cam, this.round.state==='playing'?this.round.bomb?.site:undefined)
    this.updateHud(dt, now, net, humans, zombies)

    // ---- 画 ----
    this.performanceLog?.beforeDraw()
    this.renderer.info.reset()
    this.renderer.clear()
    this.renderer.render(this.scene, cam)
    if (alive && !this.debugCam) {
      this.renderer.clearDepth()
      this.renderer.render(this.viewScene, this.viewCamera)
    }
    this.performanceLog?.afterDraw()
    input.endFrame()
  }

  private updateHud(dt: number, now: number, net: Net, humans: number, zombies: number): void {
    const hud = this.hud
    const human = this.team === HUMAN
    const round = this.round
    const left = round.ends - net.serverNow()
    const coop = this.room.mode === 'coop'
    const tdm = this.room.mode === 'tdm'
    const bomb = round.bomb
    const red = this.myInfo?.side==='red'
    const objective = bomb?.site ? bomb.site+' 点 · 引爆倒计时' : red?'进攻 · 安放':'防守 · 拆除'
    const phase = round.state === 'prep' ? '准备阶段' : round.state === 'playing' ? (bomb ? objective : tdm ? `抢先 ${this.rules.tdm.scoreLimit} 分` : coop ? `守卫 ${round.wave} / ${round.waves} 波` : `第 ${round.n} 局`)
      : round.state === 'ended' ? '本局结束' : '等待玩家'
    if (bomb) {
      humans = zombies = 0
      for (const p of this.infos.values()) if (p.alive) p.side==='blue' ? humans++ : zombies++
      this.beacon?.update(round,left)
      if (round.state==='playing' && bomb.actor && bomb.actor===this.myId && this.alive)
        hud.setInteraction(bomb.site?'正在拆除':'正在安放',(net.serverNow()-bomb.started)/bomb.duration)
      else hud.setInteraction('')
      if (bomb.site && round.state==='playing' && left>0 && Math.ceil(left)!==this.lastBeep) {
        this.lastBeep = Math.ceil(left)
        this.sound.beep(left<=6)
      }
    }
    hud.setRound(phase, round.state === 'waiting' ? 0 : left, bomb ? humans : round.scores?.blue ?? humans, bomb ? zombies : round.scores?.red ?? zombies,
      (round.state === 'playing' && left < 15) || (round.state === 'prep' && left < 6))
    if (round.state === 'prep') {
      const s = Math.ceil(left)
      if (s <= 5 && s >= 1 && s !== this.lastBeep) {
        this.lastBeep = s
        this.sound.beep()
      }
    }

    const waveSeconds = this.rules.roundTime / (round.waves || 1)
    hud.setWave(coop && round.state === 'playing' ? left / waveSeconds - (round.waves - round.wave) : null)
    hud.setHp(this.me.hp, this.me.maxHp)
    const self = this.myInfo!
    hud.protection(this.me, self)
    this.match.status(self, this.rules, this.readyAt - now, this.abilityEnd - now, this.me.shield ?? 0, this.blind, this.me.blinkCount ?? 0)
    const fixedBonus = human && !self.hero && self.alive && this.room.mode === 'infection' ? this.arsenal.cfg.bioBonus ?? 0 : 0
    hud.setPower(self, this.rules.bulletBonus.cap, fixedBonus)
    const target = this.spectating?.info
    const hp = target && this.me.teammates?.[target.id]
    hud.setSpectating(self.eliminated && round.state === 'playing', target ? playerLabel(target)
      + (this.team === ZOMBIE ? ' · Lv.' + target.level : '')
      + (hp !== undefined ? ' · ' + hp + '/' + target.maxHp + ' HP' : '') : undefined,
      bomb ? (bomb.site ? bomb.site+' 点已安放 · 等待爆破结果' : '等待本局结果') : undefined)
    if (human) {
      const a = this.arsenal.ammo[this.arsenal.current]
      const cfg = this.arsenal.cfg
      const hero = this.rules.heroes.classes[self.heroId]
      const blade = bladeNames[self.heroId]
      hud.setAmmo(blade || cfg.name, a.mag, a.res, cfg.mag, this.arsenal.infiniteReserve, cfg.slot === 'melee')
      if (hero) {
        const power = hero.meleeMul * (1 + (now < this.abilityEnd ? hero.ability.bonus ?? 0 : 0) / 100)
        hud.setBlade(this.rules.knife, power, hero.blinkEvery ? hero.meleeMul : power)
      } else hud.setSlots(this.weapons, this.arsenal.current, this.arsenal.ammo)
      // 散布角换算成屏幕上的像素：tan(散布) / tan(半视场) × 半屏高
      const px = Math.tan(this.arsenal.spread(this.ctrl)) / Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2))
        * window.innerHeight / 2
      hud.setCrosshair(Math.max(4, px), this.alive && !this.arsenal.scoped)
      hud.setScope(this.alive && this.arsenal.scoped ? this.arsenal.current : '',cfg.zoom)
      hud.setReload(this.arsenal.reloadProgress(now))
      if (bomb) {
        hud.setHint(!self.alive || round.state==='ended' ? '' : round.state==='waiting' ? '等待对手加入爆破模式'
          : objectiveHint(bomb,red,this.ctrl,this.myId,this.world!.data.siteRadius ?? 3))
      } else if (hero) hud.setHint('左键轻击 · 右键 / F 重击')
      else if (cfg.slot === 'melee' && self.alive && round.state === 'playing') {
        const {light,heavy,finish} = this.rules.knife
        const dmg = tdm ? light.tdmDamage : cfg.heavyDamage!==undefined ? cfg.damage : light.damage
        const heavyDmg = tdm ? heavy.tdmDamage : cfg.heavyDamage ?? heavy.damage
        hud.setHint(`左键轻击 ${dmg} · 右键 / F 重击 ${heavyDmg}` + (self.canTransform ? ' · H 选择英雄' :
          tdm || coop ? '' : finish==='heavy' ? ' · 重击可淘汰' : finish==='any' ? ' · 刀杀可淘汰' : ''))
      } else if (self.canTransform) hud.setHint('H 选择变身 · 本局可成为英雄')
      else if (tdm) {
        const shield = Math.ceil(self.shieldUntil - net.serverNow())
        hud.setHint(round.state === 'waiting' ? '等待对手加入同一地图的团队枪战 · Esc 返回菜单'
          : round.state === 'prep' ? `开战倒计时 ${Math.max(0, Math.ceil(left))} 秒`
          : round.state === 'playing' && shield > 0 ? `重生保护 ${shield} 秒 · 开火解除` : '')
      } else if (round.state === 'prep') {
        const opening = coop ? '第一波' : this.room.initialZombies
          ? Math.min(this.room.initialZombies, Math.max(1, this.infos.size - 1)) + ' 名感染者（含母体）'
          : infectionLineups[this.infos.size] ?? '母体'
        hud.setHint(`${opening} 将在 ${Math.max(0, Math.ceil(left))} 秒后出现  ·  G 标记集合点`)
      } else hud.setHint('')
    } else {
      const info = this.myInfo
      const ab = info ? this.zombies.classes[info.zc].ability : null
      hud.setCrosshair(0, this.alive)
      hud.setScope('')
      hud.setReload(null)
      if (ab) hud.setAbility(ab.name, Math.max(0, this.claws.abilityReadyAt - now), ab.cooldown, Math.max(0, this.abilityEnd - now))
      const heroesActive = round.state === 'playing' && [...this.infos.values()].some(p => p.hero && p.alive)
      hud.setHint(this.alive ? heroesActive ? '英雄现身 · 被英雄击杀后本局无法复活' : '左键挥爪 · 右键 / E 技能' : '')
    }
    hud.setRespawn(this.alive || self.eliminated || round.state !== 'playing' ? 0 : Math.max(0.01, this.respawnAt - now))
    // 最后一击的徽章播完再自动展开计分板，Tab 仍可随时查看。
    hud.scoreboard(this.input.held('Tab') || (round.state === 'ended' && !hud.showingMedal(now)), this.world!.data.name + (this.room.code ? '  ·  ' + this.room.code : ''), [...this.infos.values()],
      this.myId, Object.fromEntries(Object.entries(this.zombies.classes).map(([k, v]) => [k, v.name])),
      round.state === 'ended' ? this.match.ranks : undefined)
    hud.setNet(`${Math.round(this.fps)} 帧 · ${Math.round(net.rtt * 1000)} 毫秒 · F3 性能`)
    hud.update(dt, now, this.ctrl.yaw)
  }

  setZClass(zclass: string): void {
    this.preferredClass = zclass
    this.net?.send({ t: 'zc', c: zclass })
  }

  // ===============================================================
  // 自动化测试用的后门（不走真实键鼠）
  // ===============================================================

  /** 自由镜头 [x, y, z, yaw, pitch]：只挪镜头，不挪人。截图检查模型和地图用。 */
  debugCam: number[] | null = null

  /** 让镜头从 (x, y, z) 看向 (tx, ty, tz)。 */
  debugView(x: number, y: number, z: number, tx: number, ty: number, tz: number): void {
    const dx = tx - x, dy = ty - y, dz = tz - z
    this.debugCam = [x, y, z, Math.atan2(-dx, -dz), Math.atan2(dy, Math.hypot(dx, dz))]
  }

  /** 立刻跑一帧并重画（截图前调用：画布内容在浏览器合成之后就读不到了；窗口在后台时浏览器也不会自己刷新）。 */
  debugStep(): void {
    if (this.running) this.tick()
  }

  debugState(): object {
    const c = this.ctrl
    return {
      running: this.running, team: this.team, alive: this.alive, hp: this.me.hp,
      pos: [+c.x.toFixed(2), +c.y.toFixed(2), +c.z.toFixed(2)], yaw: +c.yaw.toFixed(3), pitch: +c.pitch.toFixed(3),
      ground: c.onGround, weapon: this.arsenal.current, ammo: this.arsenal.ammo[this.arsenal.current],
      round: this.round, players: this.infos.size, actors: this.actors.size, fps: Math.round(this.fps),
      rtt: Math.round((this.net?.rtt ?? 0) * 1000),
      zombies: [...this.actors.values()].filter((a) => a.info.team === ZOMBIE).map((a) => ({
        id: a.info.id, pos: [+a.x.toFixed(1), +a.y.toFixed(1), +a.z.toFixed(1)], alive: a.alive, zc: a.info.zc, mother: a.info.mother,
      })),
      humans: [...this.actors.values()].filter((a) => a.info.team === HUMAN).map((a) => ({
        id: a.info.id, pos: [+a.x.toFixed(1), +a.y.toFixed(1), +a.z.toFixed(1)], w: a.info.w,
      })),
    }
  }

  debugLook(yaw: number, pitch: number): void {
    this.ctrl.yaw = yaw
    this.ctrl.pitch = pitch
  }

  /** 把视角对准某个坐标。 */
  debugAim(x: number, y: number, z: number): void {
    const dx = x - this.ctrl.x, dy = y - this.ctrl.eyeY, dz = z - this.ctrl.z
    this.ctrl.yaw = Math.atan2(-dx, -dz)
    this.ctrl.pitch = Math.atan2(dy, Math.hypot(dx, dz))
  }
}
