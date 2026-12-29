// 和服务端来回传的数据长什么样。数值配置（枪、丧尸、规则）不在客户端写死，
// 防具表由前后端共用，其余战斗数值随进房消息下发。
import type { Protection } from './protection'

export interface WeaponCfg {
  slot: 'primary' | 'secondary' | 'melee'
  name: string
  desc: string
  model: string
  auto: boolean
  rpm: number
  damage: number
  heavyDamage?: number
  bioBonus?: number
  headMul: number
  pellets: number
  spread: number
  spreadMove: number
  spreadBloom: number
  spreadMax: number
  spreadRecovery?: number
  hipSpread?: number
  recoilPitch: number
  recoilYaw: number
  mag: number
  reserve: number
  reload: number
  range: number
  knockback: number
  slow: number
  speedMul: number
  zoom: number
  scope?: boolean
}

export interface WeaponsFile {
  order: string[]
  weapons: Record<string, WeaponCfg>
}

export interface AbilityCfg {
  id: 'frenzy' | 'leap' | 'ironhide' | 'cloak' | 'brute' | 'hook'
  name: string
  duration: number
  cooldown: number
  speedMul?: number
  forward?: number
  up?: number
  damageMul?: number
  alpha?: number
}

export interface ZombieCfg {
  name: string
  desc: string
  model: string
  tint: string
  scale: number
  hp: number
  speed: number
  jumpMul: number
  kbResist: number
  cooldownMul: number
  ability: AbilityCfg
}

export interface ZombiesFile {
  order: string[]
  mother: { name: string; hpMul: number; hpPerHuman: number; scale: number; speedMul: number }
  attack: { windup: number; active: number; feedback:number; range: number; arcCos: number; cooldown: number; heightTolerance: number }
  classes: Record<string, ZombieCfg>
}

export interface HeroSpec {
  name: string; hpMul: number; meleeMul: number; speedMul: number; reachBonus: number
  rangeMul?: number; blinkEvery?: number
  ability: { name: string; duration: number; cooldown: number; bonus?: number; shield?: number; distance?: number; blinkEvery?: number }
}
export interface Swing {
  windup: number; active: number; recovery: number; feedback: number; range: number; damage: number; tdmDamage: number
}
export interface Rules {
  coop: {minDefenders:number;maxHumans:number;waves:number}
  botFill: number
  match: { options: number[]; default: number; minimumSeconds: number; trainingMul: number }
  knife: { light: Swing; heavy: Swing; buffer: number; finish: string }
  tdm: { scoreLimit: number; duration: number; prepTime: number; respawn: number; spawnShield: number; hp: number }
  tickRate: number
  snapshotRate: number
  maxPlayers: number
  prepTime: number
  roundTime: number
  endTime: number
  zombieRespawn: number
  heroes: { playersPerHero: number; maxHeroes: number; infinite: boolean
    classes: Record<string,HeroSpec>; tiers: Record<string,{trigger:number; slots:number; hp:number; claw:number}> }
  bulletBonus: { perKill: number; perInfection: number; cap: number }
  player: {
    radius: number
    height: number
    crouchHeight: number
    eye: number
    crouchEye: number
    speed: number
    crouchSpeedMul: number
    jumpSpeed: number
    gravity: number
    stepHeight: number
    accelGround: number
    accelAir: number
    friction: number
  }
  hitbox: { bodyRadius: number; bodyTop: number; headRadius: number; headY: number; crouchDrop: number }
  interpDelay: number
}

export interface MapLight {
  pos: [number, number, number]
  color: string
  intensity: number
  dist: number
  fixture: boolean
}

export interface MapData {
  sites?: Record<'A'|'B',[number,number,number]>
  siteRadius?: number
  id: string
  name: string
  desc: string
  bounds: { min: [number, number, number]; max: [number, number, number] }
  env: {
    indoor: boolean
    sky: [string, string]
    fog: [string, number, number]
    hemi: [string, string, number]
    sun: { dir: [number, number, number]; color: string; intensity: number }
    exposure?: number
    envIntensity?: number
    shadows?: boolean
    stars?: boolean
  }
  mats: string[]
  tints: string[]
  // [x0, y0, z0, x1, y1, z1, 材质序号, 标志(0 实体 / 1 装饰 / 2 空气墙), 染色序号]
  boxes: number[][]
  lights: MapLight[]
  spawns: { human: number[][]; zombie: number[][] }
  holds: number[][]
}

export const HUMAN = 0
export const ZOMBIE = 1

// 只用于开局预告。最终身份以服务端同步的 PlayerInfo 为准。
export const infectionLineups: Partial<Record<number, string>> = {
  6: '1 名母体 + 1 名普通感染体',
  8: '1 名母体 + 2 名普通感染体',
}

export interface PlayerInfo {
  playerId: string
  human: string
  heroId: string
  style: string
  skins: Record<string,string>
  level: number
  canTransform: boolean
  id: number
  name: string
  team: number
  side: '' | 'blue' | 'red'
  deaths: number
  shieldUntil: number
  zc: string
  mother: boolean
  hero: boolean
  eliminated: boolean
  bonus: number
  w: string
  alive: boolean
  bot: boolean
  kills: number
  infects: number
  score: number
  maxHp: number
}

export interface RoundMsg {
  bomb?: {
    sites: Record<'A'|'B',[number,number,number]>
    site: ''|'A'|'B'
    actor: number
    started: number
    duration: number
    reason: ''|'exploded'|'defused'|'timeout'|'eliminated'
  }
  wave: number
  waves: number
  state: 'waiting' | 'prep' | 'playing' | 'ended'
  ends: number
  n: number
  winner: '' | 'human' | 'zombie' | 'blue' | 'red' | 'draw'
  scores?: { blue: number; red: number }
  survivor: number
  rounds: number
  wins: Record<string,number>
  finished: boolean
  heroHP: number
  heroLimit: number
  heroTrigger: number
  cleared: boolean
}

export interface MeMsg extends Partial<Protection> {
  bioReady?: boolean
  armorPoints?: number
  blinkCount?: number
  teammates?: Record<number,number>
  attack?: number
  ammo?: Record<string, [number, number]>
  hp: number
  maxHp: number
  w: string
  mag: number
  res: number
  reload: number
  abl: number
  ablOn: number
  shield?: number
  respawn: number
}

export type Mode = 'infection' | 'coop' | 'tdm' | 'defuse'
export type Difficulty = 'easy' | 'normal' | 'hard'

export interface RoomInfo {
  code: string
  host: number
  mode: Mode
  difficulty: Difficulty
  fill: number
  rounds?: number
  capacity?: number
  sizes?: number[]
  /** 依座号排列，真人为玩家 id，人机为独立难度，空位为 null。 */
  seats?: (number | Difficulty | null)[]
  initialZombies?: number
  openingZombies?: number
  training?: boolean
  version?: number
}

export type RoomCommand =
  | { t: 'roomSettings'; capacity?: number; fill?: number; initialZombies?: number }
  | { t: 'botSeat'; seat: number; difficulty: Difficulty | null; previous: Difficulty | null }
  | { t: 'switchTeam'; side: 'blue' | 'red' }

export interface RoomPreview {
  room: RoomInfo
  map: string
  state: string
  real: number
  total: number
}

export interface JoinOptions extends Omit<RoomInfo, 'host'>, Partial<Protection> {
  token?: string
  human?: string
  skins?: Record<string,string>
  reconnect?: boolean
  action: 'quick' | 'solo' | 'join' | 'create'
  name: string
  map: string
  zclass: string
  loadout: string[]
}

export interface WelcomeMsg extends Protection {
  queued?: string[] | null
  preferredClass: string
  heroSources: Record<string,string>
  stance: {pitch:number; ground:boolean; crouch:boolean}
  ownedHeroes: string[]
  ownedZombies: string[]
  room: RoomInfo
  loadout: string[]
  id: number
  time: number
  map: MapData
  rules: Rules
  weapons: WeaponsFile
  zombies: ZombiesFile
  players: PlayerInfo[]
  round: RoundMsg
  spawn: [number, number, number, number, number, number]
}

export interface LobbyInfo {
  version: number
  accountRequired: boolean
  economy: import('./account').Economy
  maps: { id: string; name: string; desc: string; players: number; gunPlayers: number; total: number; state: string }[]
  weapons: WeaponsFile
  zombies: ZombiesFile
  rules: Rules
}

// 快照里 flags 的各个位（和服务端 entity.py 里的定义一致）
export const F_GROUND = 1
export const F_CROUCH = 2
export const F_DEAD = 4
export const F_CLOAK = 8
export const F_FRENZY = 16
export const F_IRONHIDE = 32
export const F_RELOAD = 64
export const F_SLOW = 128
export const F_LOW_HP = 256
