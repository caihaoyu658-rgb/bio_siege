// 其他玩家（包括机器人）在画面里的样子：模型、骨骼动画、位置平滑。
//
// 位置平滑的原理：服务端每秒只发 20 次位置，直接用的话别人会一跳一跳的。
// 所以故意晚 0.1 秒播放——画面显示的永远是"0.1 秒前"的世界，
// 这样任何时刻都能找到前后两个快照，在它们之间插值，动作就连贯了。
import {performer} from './forge'
import * as THREE from 'three'
import { clone as cloneSkinned } from 'three/addons/utils/SkeletonUtils.js'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'
import type { Assets } from './assets'
import type { Body } from './controller'
import { CarryRig, updateCarry } from './thirdPerson'
import { bladeMotion, isBlade } from './grip'
import { animateBlade, bladeNames, heroBlade } from './heroBlades'
export { updateCarry } from './thirdPerson'
import { equipment, animateEquipment } from './equipment'
import { dress } from './wardrobe'
import {
  F_CLOAK, F_CROUCH, F_DEAD, F_FRENZY, F_GROUND, F_IRONHIDE, F_RELOAD, F_LOW_HP, HUMAN, ZOMBIE,
  type PlayerInfo, type Rules, type WeaponsFile, type ZombiesFile,
} from './types'

type Role = 'idle' | 'run' | 'walk' | 'back' | 'left' | 'right' | 'attack' | 'death' | 'jump'

interface Rig {
  clips: Partial<Record<Role, string>>
  /** 模型的"头顶"比最高的那根骨头还高出多少（相对身高的比例），用来把模型缩放到 1.8 米 */
  headroom: number
  /** 模型本身面朝哪：0 表示面朝 +z（glTF 的习惯） */
  facing: number
}

// 每个模型自带的动画名字都不一样，这张表把它们对应到游戏里的几个动作
const RIGS: Record<string, Rig> = {
  human_swat: {
    clips: { idle: 'Idle_Gun_Pointing', run: 'Run_Shoot', back: 'Run_Back', left: 'Run_Left', right: 'Run_Right', death: 'Death', attack: 'Sword_Slash' },
    headroom: 0.13, facing: 0,
  },
  civ_adventurer: {
    clips: { idle: 'Idle', run: 'Run', walk: 'Walk', death: 'Death', attack: 'Punch_Right' },
    headroom: 0.13, facing: 0,
  },
  civ_man: {
    clips: { idle: 'Man_Idle', run: 'Man_Run', walk: 'Man_Walk', death: 'Man_Death', attack: 'Man_Punch', jump: 'Man_Jump' },
    headroom: 0.14, facing: 0,
  },
  civ_woman: {
    clips: { idle: 'Female_Idle', run: 'Female_Run', walk: 'Female_Walk', death: 'Female_Death', attack: 'Female_Punch', jump: 'Female_Jump' },
    headroom: 0.14, facing: 0,
  },
  zombie_base: {
    clips: { idle: 'ZombieIdle', run: 'ZombieRun', walk: 'ZombieWalk', attack: 'ZombieBite' },
    headroom: 0.02, facing: 0,
  },
}

export interface CharacterModel {
  rigName:string
  root: THREE.Group
  mixer: THREE.AnimationMixer
  actions: Partial<Record<Role, THREE.AnimationAction>>
  materials: THREE.MeshStandardMaterial[]
  baseColors: THREE.Color[]
  hand?: THREE.Object3D
  carry?: CarryRig
  pose: JointOffset[]
}

interface JointOffset {
  bone: THREE.Object3D
  original: THREE.Quaternion
  rotation: THREE.Quaternion
  additive: boolean
}

// 把统一的前后弯曲轴变换进各套骨骼的局部空间。
function bend(model: CharacterModel, name: string, angle: number): void {
  const bone = model.root.getObjectByName(name)
  if (!bone?.parent) return
  const axis = new THREE.Vector3(1, 0, 0)
  axis.applyQuaternion(bone.parent.getWorldQuaternion(new THREE.Quaternion()).invert())
  model.pose.push({ bone, original: bone.quaternion.clone(), rotation: new THREE.Quaternion().setFromAxisAngle(axis, angle), additive: true })
}

/** 在模型的初始姿态上摆好两手，转换为关节本地旋转。双手装备时再混入跑动动画。 */
function carryPose(model: CharacterModel, role:string): void {
  function aim(name: string, tip: string, x: number, y: number, z: number): void {
    const bone = model.root.getObjectByName(name), child = model.root.getObjectByName(tip)
    if (!bone?.parent || !child) return
    const inv = bone.parent.getWorldQuaternion(new THREE.Quaternion()).invert()
    const from = child.getWorldPosition(new THREE.Vector3()).sub(bone.getWorldPosition(new THREE.Vector3()))
    from.normalize().applyQuaternion(inv)
    const to = new THREE.Vector3(x, y, z).normalize().applyQuaternion(inv)
    const rotation = new THREE.Quaternion().setFromUnitVectors(from, to).multiply(bone.quaternion)
    model.pose.push({ bone, original: bone.quaternion.clone(), rotation, additive: false })
    bone.quaternion.copy(rotation)
  }
  if(role){
    aim('UpperArmR','LowerArmR',.124,-.186,.02)
    aim('LowerArmR','WristR',.02,.042,-.22)
    aim('WristR','Thumb2R',.02,.018,-.096)
    aim('UpperArmL','LowerArmL',-.108,-.22,.058)
    aim('LowerArmL','WristL',-.042,-.212,-.092)
    for(const joint of model.pose) joint.bone.quaternion.copy(joint.original)
    return
  }
  aim('UpperArmR', 'LowerArmR', 0.055, -0.18, 0.046)
  aim('LowerArmR', 'WristR', -0.081, 0.069, -0.216)
  aim('WristR', 'Thumb2R', -0.036, 0.017, -0.091)
  aim('UpperArmL', 'LowerArmL', 0.041, -0.125, -0.122)
  aim('LowerArmL', 'WristL', 0.15, 0.012, -0.187)
  aim('WristL', 'Thumb2L', 0.074, 0.034, -0.049)
  for (const joint of model.pose) joint.bone.quaternion.copy(joint.original)
}

export class ModelFactory {
  private heights = new Map<string, { scale: number; lift: number }>()
  private samples: CharacterModel[] = []

  constructor(private assets: Assets, private weapons: WeaponsFile) {}

  /** 对局中即使暂时没有感染者，也保留普通 / 隐身材质对着色程序的引用。 */
  prepareVariants(zombies: ZombiesFile): THREE.Group {
    const group = new THREE.Group()
    const add = (model: CharacterModel) => {
      group.add(model.root)
      this.samples.push(model)
    }
    // 对局中首次见到另一玩家的龙或英雄时，也不应触发程序编译。
    // 在三维场景里预热一次。第一人称视图使用不同的雾和光照参数。
    group.add(this.gun('yanlong'),this.gun('tianlong'),heroBlade('guardian'))
    const suit = performer('swat',false,'')!
    add(suit)
    add(this.dressed({team:HUMAN,id:0,human:'swat',hero:true,heroId:'guardian',
      zc:'',style:'fine',mother:false,side:''},zombies))
    add(performer('falcon',false,'')!)
    for (const zc of zombies.order) {
      const cfg = zombies.classes[zc]
      const body = performer(zc,false,'')!
      add(body)
      if (cfg.ability.id === 'cloak') {
        const ghost = performer(zc,false,'')!
        for (const m of ghost.materials) m.transparent = true
        add(ghost)
      }
    }
    return group
  }

  dispose(): void {
    for (const model of this.samples) disposeCharacter(model)
    this.samples.length = 0
  }

  /** 造一个人物模型：脚底在原点、面朝 -z、身高 1.8 米。 */
  character(name: string): CharacterModel {
    const gltf = this.assets.model(name)
    const rig = RIGS[name]
    const inner = cloneSkinned(gltf.scene) as THREE.Group
    let fit = this.heights.get(name)
    if (!fit) {
      // 量身高：看所有骨头在世界坐标里的最高点和最低点
      inner.updateMatrixWorld(true)
      let lo = Infinity, hi = -Infinity
      const v = new THREE.Vector3()
      inner.traverse((o) => {
        if ((o as THREE.Bone).isBone) {
          o.getWorldPosition(v)
          lo = Math.min(lo, v.y)
          hi = Math.max(hi, v.y)
        }
      })
      if (!isFinite(lo) || hi - lo < 1e-6) {
        const box = new THREE.Box3().setFromObject(inner)
        lo = box.min.y; hi = box.max.y
      }
      const native = (hi - lo) * (1 + rig.headroom)
      fit = { scale: 1.8 / native, lift: -lo }
      this.heights.set(name, fit)
    }
    inner.scale.multiplyScalar(fit.scale)
    inner.position.y += fit.lift * fit.scale
    const turn = new THREE.Group()
    turn.rotation.y = Math.PI + rig.facing
    turn.add(inner)
    const root = new THREE.Group()
    root.add(turn)

    const materials: THREE.MeshStandardMaterial[] = []
    inner.traverse((o) => {
      const mesh = o as THREE.Mesh
      if (!mesh.isMesh) return
      mesh.castShadow = true
      mesh.frustumCulled = false // 骨骼动画会把网格带出原始包围盒，关掉视锥剔除免得人突然消失
      const list = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
      const cloned = list.map((m) => {
        const c = (m as THREE.MeshStandardMaterial).clone()
        materials.push(c)
        return c
      })
      mesh.material = Array.isArray(mesh.material) ? cloned : cloned[0]
    })

    const mixer = new THREE.AnimationMixer(inner)
    const actions: Partial<Record<Role, THREE.AnimationAction>> = {}
    for (const [role, clipName] of Object.entries(rig.clips) as [Role, string][]) {
      let clip = gltf.animations.find((c) => c.name === clipName || c.name.endsWith('|' + clipName))
      // 原侧跑和后退片段是徒手摆臂，只替换持物手的轨迹，保留下肢步态。
      const run = actions.run?.getClip()
      if (clip && run && name === 'human_swat' && ['back', 'left', 'right'].includes(role)) {
        const held = /^(?:Shoulder|UpperArm|LowerArm|Wrist|Index\d|Thumb\d|Middle\d|Ring\d|Pinky\d)R\./
        clip = new THREE.AnimationClip(clip.name, clip.duration, [
          ...clip.tracks.filter(t => !held.test(t.name)),
          ...run.tracks.filter(t => held.test(t.name)),
        ])
      }
      if (clip) actions[role] = mixer.clipAction(clip)
    }
    return { rigName:name, root, mixer, actions, materials, baseColors: materials.map((m) => m.color.clone()),
      hand: inner.getObjectByName('Thumb2R'), pose: [] }
  }

  dressed(info:Pick<PlayerInfo,'team'|'zc'|'hero'|'heroId'|'human'|'style'|'mother'|'id'|'side'>,zombies:ZombiesFile):CharacterModel{
    const infected=info.team===ZOMBIE
    const z=infected?zombies.classes[info.zc]??zombies.classes[zombies.order[0]]:undefined
    const fresh=performer(infected?info.zc:info.hero?info.heroId:info.human,info.style==='cute',info.side)
    if (fresh) {
      if (!infected) fresh.carry = new CarryRig(fresh)
      return fresh
    }
    const model=this.character(z?.model??'human_swat')
    if(z){
      infectLook(model,z.tint,z.model==='zombie_base')
      addCrest(model,info)
    }else suitLook(model,info)
    const role=z?info.zc:info.hero?info.heroId:info.human
    dress(model,role,info.style,info.side)
    return model
  }

  gun(weaponId: string,skin?:string,heroId=''): THREE.Group {
    if (Object.hasOwn(bladeNames,heroId)) return heroBlade(heroId)
    const id = this.weapons.weapons[weaponId] ? weaponId : 'rifle'
    const item = equipment(id, skin)
    item.userData.primary = this.weapons.weapons[id].slot === 'primary'
    return item
  }
}

export function disposeCharacter(model: CharacterModel): void {
  model.mixer.stopAllAction()
  const skeletons = new Set<THREE.Skeleton>()
  model.root.traverse(o => {
    const mesh = o as THREE.SkinnedMesh
    if (mesh.isSkinnedMesh) skeletons.add(mesh.skeleton)
  })
  for (const s of skeletons) s.dispose()
  for (const m of model.materials) m.dispose()
}

const crests = new Map<string, THREE.BufferGeometry>()
const talons = mergeGeometries([-1, 0, 1].map(i =>
  new THREE.OctahedronGeometry(1).scale(0.018, 0.103, 0.019)
    .rotateX(0.44).rotateZ(0.09 * i).translate(i * 0.028, -0.162, -0.036)))!

/** 用发光晶簇改变肩背轮廓。母体更高、屠夫更宽；跟随颈骨和隐身效果。 */
function addCrest(model: CharacterModel, info: Pick<PlayerInfo, 'zc' | 'mother'>): void {
  const neck = model.root.getObjectByName('Neck')
  if (!neck) return
  const type = info.mother ? 'mother-' + info.zc : info.zc
  let geo = crests.get(type)
  if (!geo) {
    const crystals: THREE.BufferGeometry[] = []
    const scale = info.mother ? 1.38 : info.zc === 'butcher' ? 1.18 : 0.91
    const n = info.mother ? 5 : info.zc === 'shade' ? 2 : 3
    for (const side of [-1, 1]) {
      for (let i = 0; i < n; i++) {
        const h = (0.22 + 0.045 * (i % 2)) * scale
        const spike = new THREE.OctahedronGeometry(1)
        const w = info.zc === 'butcher' ? 0.099 : 0.057
        spike.scale(w, h * 0.65, w)
        spike.rotateZ(-side * (0.26 + 0.91 * i / n))
        spike.rotateX(info.zc === 'hunter' ? 0.99 : 0.34)
        spike.translate(side * (0.125 + 0.113 * i / n), 0.04 - 0.122 * i / n, 0.04 + i * 0.013)
        crystals.push(spike)
      }
    }
    geo = mergeGeometries(crystals)!
    crests.set(type, geo)
  }
  const color = info.mother ? 0xff3641 : info.zc === 'shade' ? 0xb95dff :
    info.zc === 'hunter' ? 0xbdea42 : info.zc === 'butcher' ? 0xff7144 : 0xff4061
  const material = new THREE.MeshStandardMaterial({
    name: 'crystal', color, emissive: color, emissiveIntensity: 0.48, roughness: 0.26, metalness: 0.28,
  })
  const crest = new THREE.Mesh(geo, material)
  neck.getWorldPosition(crest.position)
  if (info.zc === 'ripper') crest.position.z += 0.078
  neck.attach(crest)
  model.materials.push(material)
  if (info.zc === 'ripper') return

  // 让不同来源的感染者进入前倾、伸爪的姿态，攻击和倒地时恢复原动画。
  bend(model, 'Torso', -0.32)
  bend(model, 'Neck', 0.21)
  for (const side of ['L', 'R']) {
    const palm = model.root.getObjectByName('Palm' + side) ?? model.root.getObjectByName('Wrist' + side)
    if (!palm) continue
    const claws = new THREE.Mesh(talons, material)
    palm.getWorldPosition(claws.position)
    palm.attach(claws)
    bend(model, 'UpperArm' + side, side === 'R' ? 1.04 : 0.71)
    bend(model, 'LowerArm' + side, 0.58)
  }
}

// 肩章以骨骼的局部 Y 轴为长度方向。双臂共用同一份几何，每名英雄只多两次绘制。
const heroBands = mergeGeometries([
  new THREE.CylinderGeometry(0.103, 0.111, 0.036, 10).translate(0, 0.065, 0),
  new THREE.CylinderGeometry(0.099, 0.103, 0.014, 10).translate(0, 0.108, 0),
])!

function suitLook(model: CharacterModel, info: Pick<PlayerInfo,'id'|'hero'|'side'|'heroId'>): void {
  carryPose(model,info.heroId)
  const paint = [0x537898, 0x49827f, 0x576a85, 0x706185]
  for (const m of model.materials) {
    if (m.name === 'Swat') {
      m.color.set(info.hero ? 0xffab26 : info.side === 'red' ? 0xe63840 : info.side === 'blue' ? 0x178aff : paint[info.id % paint.length])
      if (info.hero) {
        m.metalness = 0.56
        m.roughness = 0.31
        m.emissive.set(0xb9570a)
        m.emissiveIntensity = 0.5
      }
    }
    if (m.name === 'Swat_Black') m.color.set(0x1a2533)
    if (m.name === 'Visor') {
      m.color.set(info.hero ? 0xff8c12 : info.side === 'red' ? 0xa51723 : 0x056274)
      m.emissive.set(info.hero ? 0xffd258 : info.side === 'red' ? 0xff4141 : 0x1de9ff)
      m.emissiveIntensity = info.hero ? 1.25 : 0.44
      m.roughness = 0.18
      m.metalness = 0.34
    }
  }
  if (!info.hero) return
  const bands = new THREE.MeshStandardMaterial({
    name: 'heroBands', color: 0xffde7a, emissive: 0xffae24, emissiveIntensity: 1.1,
  })
  model.materials.push(bands)
  for (const side of ['L', 'R']) {
    const arm = model.root.getObjectByName('UpperArm' + side)
    if (!arm) continue
    const mesh = new THREE.Mesh(heroBands, bands)
    mesh.scale.setScalar(1 / arm.getWorldScale(new THREE.Vector3()).y)
    arm.add(mesh)
  }
}

/** 把平民模型染成感染者：皮肤发青、衣服变脏变暗、眼睛发红。 */
function infectLook(model: CharacterModel, tint: string, isZombieMesh: boolean): void {
  const t = new THREE.Color(tint)
  model.materials.forEach((m, i) => {
    const name = m.name.toLowerCase()
    const base = model.baseColors[i]
    if (isZombieMesh) {
      m.color.copy(base).multiply(t)
    } else if (name.includes('skin')) {
      m.color.set(0x9db58f).lerp(t, 0.5)
    } else if (name.includes('eye') && !name.includes('brow')) {
      m.color.set(0x220000)
      m.emissive.set(0xff2a1a)
      m.emissiveIntensity = 2.2
    } else {
      m.color.copy(base).multiplyScalar(0.72).lerp(t, 0.25)
    }
    m.roughness = Math.min(1, m.roughness + 0.15)
    m.metalness = Math.min(m.metalness, 0.2)
    model.baseColors[i] = m.color.clone()
  })
}

interface Snap extends Body {
  t: number
  yaw: number; pitch: number
  flags: number
}

const tmpColor = new THREE.Color()
const tmpRotation = new THREE.Quaternion()

export class Actor {
  readonly group = new THREE.Group()
  x = 0; y = 0; z = 0
  yaw = 0
  pitch = 0
  flags = F_GROUND
  /** 模型的整体缩放（屠夫、母体更大），命中判定也用它 */
  scale = 1
  private buf: Snap[] = []
  private body: CharacterModel | null = null
  private bodyKey = ''
  private gun: THREE.Group | null = null
  private gunKey = ''
  private skinKey = ''
  private gunPivot = new THREE.Group()
  private tag: THREE.Sprite
  private wounded?: THREE.Sprite
  private role: Role | '' = ''
  private attackUntil = 0
  private attackDuration = .5
  private strike: 'light' | 'heavy' = 'light'
  private deadFor = 0
  private flashUntil = 0
  private poseWeight = 0
  private aimPitch = 0
  private reloadTilt = 0
  private recoil = 0
  private vx = 0
  private vz = 0
  private stride = 0
  /** 走了一步（播脚步声用），由外面读完后清零 */
  stepped = false

  constructor(public info: PlayerInfo, private factory: ModelFactory, private zombies: ZombiesFile, private rules: Rules) {
    this.group.add(this.gunPivot)
    this.tag = makeTag(info)
    this.group.add(this.tag)
    this.setInfo(info)
  }

  get alive(): boolean {
    return (this.flags & F_DEAD) === 0 && this.info.alive
  }

  /** 碰撞用最新快照，避免用延迟插值的画面挡住已经走开的人。 */
  get collisionBody(): Body | undefined {
    const last = this.buf[this.buf.length - 1]
    if (last && this.info.alive && !(last.flags & F_DEAD)) return last
  }

  setInfo(info: PlayerInfo): void {
    const tagChanged = info.playerId !== this.info.playerId || info.name !== this.info.name || info.hero !== this.info.hero || info.bot !== this.info.bot
    this.info = info
    if (tagChanged) {
      this.group.remove(this.tag)
      this.tag.material.map?.dispose()
      this.tag.material.dispose()
      this.tag = makeTag(info)
      this.group.add(this.tag)
    }
    const key = [info.team,info.heroId,info.human,info.side,info.zc,info.mother,info.style].join('|')
    if (key !== this.bodyKey) {
      this.bodyKey = key
      this.rebuildBody()
    }
    const gunKey = info.team === HUMAN ? (info.hero ? 'knife' : info.w) : ''
    const skinKey = info.hero ? info.heroId : info.skins?.[gunKey]||''
    if (gunKey !== this.gunKey || skinKey!==this.skinKey) {
      this.skinKey=skinKey
      this.gunKey = gunKey
      if (this.gun) this.gunPivot.remove(this.gun)
      this.gun = null
      if (gunKey) {
        this.gun = this.factory.gun(gunKey,info.hero ? '' : skinKey,info.hero ? info.heroId : '')
        this.aimPitch = this.pitch
        this.reloadTilt = this.recoil = 0
        this.gunPivot.add(this.gun)
      }
    }
  }

  private rebuildBody(): void {
    if (this.body) {
      this.group.remove(this.body.root)
      disposeCharacter(this.body)
    }
    const info = this.info
    this.scale = 1
    if (info.team === ZOMBIE) {
      const zc = this.zombies.classes[info.zc] ?? this.zombies.classes[this.zombies.order[0]]
      this.scale = zc.scale * (info.mother ? this.zombies.mother.scale : 1)
    }
    const body = this.factory.dressed(info,this.zombies)
    body.root.scale.setScalar(this.scale)
    this.body = body
    this.group.add(body.root)
    this.role = ''
    this.attackUntil = this.flashUntil = 0
    this.poseWeight = 0
    this.deadFor = 0
    this.tag.position.y = 1.8 * this.scale + 0.32
    this.gunPivot.position.set(0.12, 1.4, -0.59)
  }

  /** 被服务端传送（出生、重生）：之前的轨迹作废，不然会看到人从旧位置"滑"到新位置。 */
  resetTo(t: number, x: number, y: number, z: number, yaw: number): void {
    this.buf.length = 0
    this.buf.push({ t, x, y, z, yaw, pitch: 0, flags: F_GROUND, crouch: false })
    this.x = x; this.y = y; this.z = z; this.yaw = yaw
    this.vx = this.vz = 0
  }

  push(t: number, x: number, y: number, z: number, yaw: number, pitch: number, flags: number): void {
    const last = this.buf[this.buf.length - 1]
    if (last && t <= last.t) return
    this.buf.push({ t, x, y, z, yaw, pitch, flags, crouch: !!(flags & F_CROUCH) })
    if (this.buf.length > 30) this.buf.shift()
  }

  playAttack(now: number, kind?: 'light' | 'heavy'): void {
    const blade = kind && this.rules.knife[kind]
    this.attackDuration = blade ? blade.windup + blade.active + blade.recovery : .5
    this.strike = kind ?? 'light'
    this.attackUntil = now + this.attackDuration
    const a = this.body?.actions.attack
    if (a) {
      a.reset()
      a.setLoop(THREE.LoopOnce, 1)
      a.timeScale = Math.max(1, a.getClip().duration / this.attackDuration)
    }
  }

  hitFlash(now: number): void {
    this.flashUntil = now + 0.09
  }

  /** 获取骨骼动画之后的特效挂点，尚未收到位置快照时让调用方回退。 */
  muzzle(out: THREE.Vector3): boolean {
    if (!this.gun || !this.buf.length || !this.role || isBlade(this.gunKey)) return false
    const { muzzle, front } = this.gun.userData
    this.gun.localToWorld(muzzle ? out.fromArray(muzzle) : out.set(0, .007, -front))
    this.recoil = 1
    return true
  }

  update(renderTime: number, now: number, dt: number, viewerTeam: number | string, viewerPos: THREE.Vector3, smooth = false, labelScale = 1): void {
    this.interpolate(renderTime, dt)
    const g = this.group
    g.position.set(this.x, this.y, this.z)
    g.rotation.y = this.yaw
    const body = this.body
    if (!body) return

    const dead = (this.flags & F_DEAD) !== 0
    const speed = Math.hypot(this.vx, this.vz)
    let role: Role = 'idle'
    if (dead) role = 'death'
    else if (now < this.attackUntil && !body.carry) role = 'attack'
    else if (!(this.flags & F_GROUND) && body.actions.jump) role = 'jump'
    else if (speed > 0.7) {
      role = 'run'
      if (this.info.team === HUMAN) {
        // 人类按"相对自己朝向往哪边走"选前后左右四个跑步动作
        const sin = Math.sin(this.yaw), cos = Math.cos(this.yaw)
        const fwd = -this.vx * sin - this.vz * cos
        const side = this.vx * cos - this.vz * sin
        if (Math.abs(side) > Math.abs(fwd) * 1.3) role = side > 0 ? 'right' : 'left'
        else if (fwd < 0) role = 'back'
      } else if (speed < 2.4 && body.actions.walk) role = 'walk'
    }
    this.play(role)
    const moving = body.actions[role]
    if (moving && (role === 'run' || role === 'walk' || role === 'back' || role === 'left' || role === 'right')) {
      moving.timeScale = THREE.MathUtils.clamp(speed / (role === 'walk' ? 1.8 : 5.2), 0.55, 1.7)
    }
    // 先还原上一帧动画值，再计算本帧姿态，防止没有关键帧的骨骼累积旋转。
    for (const joint of body.pose) joint.bone.quaternion.copy(joint.original)
    body.mixer.update(dt)
    const carrying = this.info.team === HUMAN ? (this.info.hero || this.gun?.userData.primary ? 1 : 0) : (role === 'run' ? 0.56 : 1)
    const weight = dead || role === 'attack' ? 0 : carrying
    this.poseWeight += (weight - this.poseWeight) * Math.min(1, dt * 14)
    for (const joint of body.pose) {
      joint.original.copy(joint.bone.quaternion)
      if (joint.additive) {
        tmpRotation.identity().slerp(joint.rotation, this.poseWeight)
        joint.bone.quaternion.premultiply(tmpRotation)
      } else {
        joint.bone.quaternion.slerp(joint.rotation, this.poseWeight)
      }
    }

    // 没有死亡动画的模型（丧尸）：直接往后倒
    if (dead) {
      this.deadFor += dt
      if (!body.actions.death) {
        const k = Math.min(1, this.deadFor / 0.45)
        body.root.rotation.x = k * k * 1.45
        body.root.position.y = k * 0.15
      }
      if (this.deadFor > 2.5) body.root.visible = false
    } else if (this.deadFor > 0) {
      this.deadFor = 0
      body.root.rotation.x = 0
      body.root.position.y = 0
      body.root.visible = true
    }
    const crouch = (this.flags & F_CROUCH) !== 0 && !dead
    body.root.scale.y += ((crouch ? 0.72 : 1) * this.scale - body.root.scale.y) * Math.min(1, dt * 14)

    // 状态光效：母体暗红、狂暴橙色闪烁、钢铁皮肤发蓝、被打中的一瞬间发白
    let er = 0, eg = 0, eb = 0
    const weak = viewerTeam===HUMAN && this.info.team===ZOMBIE && this.alive &&
      !!(this.flags & F_LOW_HP) && !(this.flags & F_CLOAK)
    if (this.info.team === ZOMBIE) {
      if (this.info.mother) { er = 0.13; eg = 0.005 }
      if (this.flags & F_FRENZY) { const p = 0.5 + 0.5 * Math.sin(now * 18); er = 0.22 + 0.2 * p; eg = 0.07 * p }
      if (this.flags & F_IRONHIDE) { er = 0.04; eg = 0.14; eb = 0.3 }
      if (weak) {
        er=.56+.19*Math.sin(now*5)
        eg=.012
        eb=this.flags & F_IRONHIDE ? .21 : .035
      }
    }
    if (now < this.flashUntil) { er = eg = eb = 0.45 }
    const cloaked = (this.flags & F_CLOAK) !== 0 && !dead
    const zc = this.zombies.classes[this.info.zc]
    const alpha = cloaked ? (viewerTeam === ZOMBIE ? 0.35 : zc?.ability.alpha ?? 0.08) : 1
    for (const m of body.materials) {
      const n = m.name.toLowerCase()
      if (n === 'crystal') {
        m.emissiveIntensity = dead ? 0.08 : 0.5 + 0.21 * Math.sin(now * 5 + this.info.id)
      } else if (n === 'herobands') {
        m.emissiveIntensity = dead ? 0.08 : 1.1 + 0.3 * Math.sin(now * 4)
      } else if (this.info.hero && n === 'swat') {
        m.emissiveIntensity = dead ? 0 : 0.5
      } else if (n !== 'visor' && !(n.includes('eye') && !n.includes('brow'))) {
        m.emissive.setRGB(er, eg, eb)
        m.emissiveIntensity = 1
      }
      if (m.opacity !== alpha) {
        m.opacity = alpha
        m.transparent = alpha < 1
        m.depthWrite = alpha >= 1
        m.needsUpdate = true
      }
    }

    // 每帧先确定武器姿态，再从握把和护木反解双肘。下肢步态不受挥刀打断。
    this.gunPivot.visible = this.info.team === HUMAN && !dead
    if (this.gun) {
      this.aimPitch += (this.pitch - this.aimPitch) * Math.min(1, dt * 18)
      this.reloadTilt += ((this.flags & F_RELOAD ? 1 : 0) - this.reloadTilt) * Math.min(1, dt * 9)
      this.recoil *= Math.exp(-dt * 21)
      if (this.info.hero) animateBlade(now)
      const swing = now < this.attackUntil && isBlade(this.gunKey)
        ? bladeMotion(this.attackDuration - (this.attackUntil - now), this.rules.knife[this.strike], this.strike === 'heavy')
        : undefined
      if (!updateCarry(body, this.gunPivot, this.gun, this.aimPitch, this.reloadTilt, swing, this.recoil)) {
        if (body.hand) g.worldToLocal(body.hand.getWorldPosition(this.gunPivot.position))
        this.gunPivot.rotation.set(this.aimPitch - this.reloadTilt * .55, 0, 0)
      }
    }

    // 名字只给队友看；敌人头上不顶名字，不然隔着箱子就暴露了
    const dist = Math.hypot(viewerPos.x - this.x, viewerPos.z - this.z)
    if(weak && dist<22){
      if(!this.wounded){
        this.wounded=weakMarker()
        g.add(this.wounded)
      }
      this.wounded.visible=true
      this.wounded.position.y=body.root.scale.y*1.82+.17
      const height=THREE.MathUtils.clamp(dist*.063,.115,.89)*labelScale
      this.wounded.scale.set(height*2.7,height,1)
    }else if(this.wounded)this.wounded.visible=false
    if (this.gun && !dead) animateEquipment(this.gun,now,0,smooth?dist*3:dist)
    // 正常抵肩时仍看得见队友，仅镜头因插值短暂进入模型内部时隐藏。
    const overlap = dist < this.rules.player.radius && viewerPos.y > this.y - 0.2 && viewerPos.y < this.y + 2.1 * this.scale
    g.visible = this.buf.length > 0 && !(overlap && (this.info.side || this.info.team) === viewerTeam)
    this.tag.visible = !dead && (this.info.side || this.info.team) === viewerTeam && dist < 45
    if (this.tag.visible) {
      const s = THREE.MathUtils.clamp(dist / 11, 0.12, 2.8)
      const height = (this.info.hero ? 0.46 : 0.36) * s * labelScale
      this.tag.scale.set(5 * height, height, 1)
      this.tag.position.y = body.root.scale.y * 1.8 + 0.32
      tmpColor.set(this.info.team === ZOMBIE || this.info.side === 'red' ? 0xff9978 : this.info.hero ? 0xffdc70 : 0x8efaf0)
      this.tag.material.color.copy(tmpColor)
    }

    // 脚步
    if (!dead && (this.flags & F_GROUND) && speed > 2) {
      this.stride += speed * dt
      if (this.stride > 2.3) {
        this.stride = 0
        this.stepped = true
      }
    }
  }

  private play(role: Role): void {
    if (role === this.role || !this.body) return
    const actions = this.body.actions
    const next = actions[role] ?? (role === 'walk' || role === 'back' || role === 'left' || role === 'right' || role === 'jump'
      ? actions.run : role === 'death' ? undefined : actions.idle)
    const prev = this.role ? actions[this.role] ?? actions.idle : undefined
    this.role = role
    if (next === prev && role !== 'attack') return
    if (prev) prev.fadeOut(0.16)
    if (next) {
      next.reset()
      if (role === 'death' || role === 'attack') {
        next.setLoop(THREE.LoopOnce, 1)
        next.clampWhenFinished = true
      }
      if (role !== 'attack') next.timeScale = 1
      next.fadeIn(0.16).play()
    }
  }

  private interpolate(rt: number, dt: number): void {
    const buf = this.buf
    if (buf.length === 0) return
    while (buf.length > 2 && buf[1].t <= rt) buf.shift()
    const a = buf[0]
    const b = buf[1]
    const px = this.x, pz = this.z
    if (!b || rt <= a.t) {
      this.x = a.x; this.y = a.y; this.z = a.z; this.yaw = a.yaw; this.pitch = a.pitch; this.flags = a.flags
    } else {
      // 快照断了一小会儿就停在最后的位置上，不往前猜（猜错了会穿墙）
      const k = Math.min(1, (rt - a.t) / (b.t - a.t))
      this.x = a.x + (b.x - a.x) * k
      this.y = a.y + (b.y - a.y) * k
      this.z = a.z + (b.z - a.z) * k
      const dyaw = ((b.yaw - a.yaw + Math.PI) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2) - Math.PI
      this.yaw = a.yaw + dyaw * k
      this.pitch = a.pitch + (b.pitch - a.pitch) * k
      this.flags = k < 0.5 ? a.flags : b.flags
    }
    if (dt > 1e-4) {
      const s = Math.min(1, dt * 10)
      this.vx += ((this.x - px) / dt - this.vx) * s
      this.vz += ((this.z - pz) / dt - this.vz) * s
    }
  }

  /** 射线打没打中这个人（只用来在本地画血花，真正的伤害判定在服务端）。返回 [距离, 是否爆头]。 */
  rayHit(ox: number, oy: number, oz: number, dx: number, dy: number, dz: number): [number, boolean] | null {
    const hb = this.rules.hitbox
    const s = this.scale
    const drop = this.flags & F_CROUCH ? hb.crouchDrop * s : 0
    // 头：球
    let tHead = -1
    {
      const cy = this.y + hb.headY * s - drop
      const mx = ox - this.x, my = oy - cy, mz = oz - this.z
      const b = mx * dx + my * dy + mz * dz
      const c = mx * mx + my * my + mz * mz - (hb.headRadius * s) ** 2
      const disc = b * b - c
      if (disc >= 0 && !(c > 0 && b > 0)) tHead = Math.max(0, -b - Math.sqrt(disc))
    }
    // 身体：竖直圆柱
    let tBody = -1
    {
      const r = hb.bodyRadius * s
      const mx = ox - this.x, mz = oz - this.z
      const a = dx * dx + dz * dz
      if (a > 1e-9) {
        const b = mx * dx + mz * dz
        const c = mx * mx + mz * mz - r * r
        const disc = b * b - a * c
        if (disc >= 0) {
          let t = (-b - Math.sqrt(disc)) / a
          if (t < 0 && c <= 0) t = 0
          const y = oy + dy * t
          if (t >= 0 && y >= this.y && y <= this.y + hb.bodyTop * s - drop) tBody = t
        }
      }
    }
    if (tHead < 0 && tBody < 0) return null
    if (tHead >= 0 && (tBody < 0 || tHead < tBody)) return [tHead, true]
    return [tBody, false]
  }

  dispose(): void {
    if (this.body) disposeCharacter(this.body)
    this.tag.material.map?.dispose()
    this.tag.material.dispose()
  }
}

// 单份共享贴图，使用场景深度测试，让墙体能挡住提示。
let weakMaterial:THREE.SpriteMaterial|undefined
function weakMarker(){
  if(!weakMaterial){
    const canvas=document.createElement('canvas')
    canvas.width=216;canvas.height=80
    const ctx=canvas.getContext('2d')!
    ctx.fillStyle='#300c18'
    ctx.fill(new Path2D('M16 3H214L198 64H124L108 79L94 64H2Z'))
    ctx.fillStyle='#ff465d'
    ctx.fill(new Path2D('M18 56H199L197 64H124L108 79L94 64H16ZM26 42L62 9L59 28L40 46L46 51L42 55Z'))
    ctx.font='bold 40px Microsoft YaHei'
    ctx.fillStyle='#fff1e9'
    ctx.fillText('残血',80,47)
    const map=new THREE.CanvasTexture(canvas)
    map.colorSpace=THREE.SRGBColorSpace
    weakMaterial=new THREE.SpriteMaterial({map,transparent:true,depthWrite:false,toneMapped:false})
  }
  return new THREE.Sprite(weakMaterial)
}

function makeTag({ name, bot, hero, playerId, id }: PlayerInfo): THREE.Sprite {
  const c = document.createElement('canvas')
  c.width = 400
  c.height = 80
  const g = c.getContext('2d')!
  const label = (hero ? '★ ' : '') + (bot ? 'AI  ' : '') + (name.length>8?name.slice(0,7)+'…':name) + '  #'+(playerId || id)
  g.font = '700 32px "Microsoft YaHei UI", "PingFang SC", sans-serif'
  g.textAlign = 'center'
  g.textBaseline = 'middle'
  const w = Math.min(392, g.measureText(label).width + 42)
  g.fillStyle = hero ? 'rgba(38,20,4,0.94)' : 'rgba(5,15,25,0.82)'
  g.fillRect(200 - w / 2, 3, w, 56)
  g.fillStyle = '#fff'
  if (hero) g.fillRect(200 - w / 2, 56, w, 4)
  g.fillText(label, 200, 33, w - 26)
  g.beginPath()
  g.moveTo(188, 63)
  g.lineTo(200, 76)
  g.lineTo(212, 63)
  g.fill()
  const tex = new THREE.CanvasTexture(c)
  tex.colorSpace = THREE.SRGBColorSpace
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false, fog: false })
  const sprite = new THREE.Sprite(mat)
  sprite.scale.set(1.5, 0.375, 1)
  return sprite
}
