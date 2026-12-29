// 本地玩家的移动和碰撞。
//
// 人物是一个竖着的长方体（脚底中心是 pos），地图是一堆盒子。
// 每帧的做法是经典的"分轴移动"：先沿 x 挪、撞了就退回到墙边；再沿 z；最后沿 y。
// 分开处理的好处是贴着墙走时不会被卡住——被挡住的那个方向归零，另一个方向照常滑动。
import type { World } from './world'
import type { Rules } from './types'

const EPS = 0.001
// 以 120Hz 积分；渲染帧只决定需要推进多少个完整物理步。
const FIXED = 1 / 120
const MAX_TICKS = 8

export interface Body {
  x: number
  y: number
  z: number
  crouch: boolean
}

export interface MoveInput {
  forward: number // -1..1
  right: number
  jump: boolean
  crouch: boolean
}

export class Controller {
  x = 0; y = 0; z = 0
  vx = 0; vy = 0; vz = 0
  // 和物理步共用的水平输入方向。瞬移取这一帧的按键，不受松键后的惯性或击退影响。
  wishX = 0; wishZ = 0
  yaw = 0
  pitch = 0
  onGround = true
  crouching = false
  /** 眼睛离脚底的高度（蹲下、上台阶时会平滑变化） */
  eyeHeight: number
  /** 上台阶时人是瞬间抬上去的，镜头用这个偏移量慢慢追上，看起来才不会一顿一顿 */
  private stepOffset = 0
  private remainder = 0
  private beforeX = 0
  private beforeZ = 0
  private beforeEye = 0
  private offsetX = 0
  private offsetZ = 0
  private jumpUntil = -1
  private jumping = false
  physicsSteps = 0
  /** 被击退后的一小段时间里脚下打滑，不然刚被推开就又刹住了 */
  private slideUntil = 0
  private bodies: readonly Body[] = []
  speed: number
  jumpSpeed: number
  scale = 1
  /** 这一帧刚落地时的下落速度（用来播落地音效），没落地是 0 */
  landed = 0

  constructor(private world: World, private rules: Rules) {
    this.eyeHeight = this.beforeEye = rules.player.eye
    this.speed = rules.player.speed
    this.jumpSpeed = rules.player.jumpSpeed
  }

  setWorld(world: World): void {
    this.world = world
  }

  get half(): number {
    return this.rules.player.radius
  }

  /** 碰撞用的身高。不管丧尸模型多大都一样，否则大块头会卡在门框和通风管里。 */
  get height(): number {
    const p = this.rules.player
    return this.crouching ? p.crouchHeight : p.height
  }

  /** 视角高度跟着体型变一点，但不能高过碰撞体，不然镜头会伸进天花板。 */
  private get eyeScale(): number {
    return Math.min(this.scale, 1.08)
  }

  private get rawEye(): number {
    return this.y + this.eyeHeight + this.stepOffset
  }

  // 仅镜头插值；碰撞、脚底坐标和网络上报使用实际模拟位置。
  get viewX(): number {
    return this.beforeX + (this.x - this.beforeX) * (this.remainder / FIXED) + this.offsetX
  }

  get viewZ(): number {
    return this.beforeZ + (this.z - this.beforeZ) * (this.remainder / FIXED) + this.offsetZ
  }

  get eyeY(): number {
    return this.beforeEye + (this.rawEye - this.beforeEye) * (this.remainder / FIXED)
  }

  get horizontalSpeed(): number {
    return Math.hypot(this.vx, this.vz)
  }

  teleport(x: number, y: number, z: number, yaw: number): void {
    this.x = x; this.y = y; this.z = z
    this.vx = this.vy = this.vz = 0
    this.yaw = yaw
    this.pitch = 0
    this.onGround = true
    this.crouching = false
    this.stepOffset = 0
    this.eyeHeight = this.rules.player.eye * this.eyeScale
    this.beforeX = x; this.beforeZ = z; this.beforeEye = this.rawEye
    this.offsetX = this.offsetZ = this.remainder = this.slideUntil = 0
    this.jumpUntil = -1
    this.jumping = false
  }

  /** 联机时两个人同时移动，按服务端的接触点纠偏，保留视角和沿接触面的动量。 */
  correct(x: number, y: number, z: number, ground: boolean, crouch: boolean, blink = false): void {
    const dx = this.x - x, dz = this.z - z
    const smooth = !blink && Math.hypot(dx, this.y - y, dz) < 0.24
    this.offsetX = smooth ? Math.max(-0.18, Math.min(0.18, this.viewX - x)) : 0
    this.offsetZ = smooth ? Math.max(-0.18, Math.min(0.18, this.viewZ - z)) : 0
    this.stepOffset = smooth ? Math.max(-0.45, Math.min(0.45, this.eyeY - y - this.eyeHeight)) : 0
    this.beforeX = x; this.beforeZ = z
    this.beforeEye = y + this.eyeHeight + this.stepOffset
    const len = Math.hypot(dx, dz)
    if (!blink && len > EPS) this.stopInto(dx / len, dz / len)
    if (ground || (!blink && (this.y - y) * this.vy > 0)) this.vy = 0
    this.x = x; this.y = y; this.z = z
    this.onGround = ground
    this.crouching = crouch
  }

  /** 外力（子弹击退、飞扑）。 */
  impulse(ix: number, iy: number, iz: number, now: number, slide = 0.3): void {
    this.vx += ix
    this.vy += iy
    this.vz += iz
    if (iy > 0) this.onGround = false
    this.slideUntil = now + slide
  }

  update(dt: number, input: MoveInput, now: number, bodies: readonly Body[] = []): void {
    this.bodies = bodies
    this.landed = this.physicsSteps = 0
    if (input.forward || input.right) {
      const sin = Math.sin(this.yaw), cos = Math.cos(this.yaw)
      // yaw = 0 时面朝 -z；右手边是 +x
      const len = Math.hypot(input.forward, input.right)
      this.wishX = (-sin * input.forward + cos * input.right) / len
      this.wishZ = (-cos * input.forward - sin * input.right) / len
    } else this.wishX = this.wishZ = 0
    // 比物理步短的一次点按也保留，落地前 85ms 的起跳可生效。按住空格仍可连跳。
    if (input.jump && !this.jumping) this.jumpUntil = now + 0.085
    this.jumping = input.jump
    this.remainder = Math.min(MAX_TICKS * FIXED, this.remainder + Math.max(0, dt))
    while (this.remainder + 1e-10 >= FIXED) {
      this.remainder = Math.max(0, this.remainder - FIXED)
      this.physicsSteps++
      this.beforeX = this.x; this.beforeZ = this.z; this.beforeEye = this.rawEye
      this.offsetX *= 0.81; this.offsetZ *= 0.81
      this.simulate(FIXED, input, now - this.remainder)
    }
  }

  private simulate(dt: number, input: MoveInput, now: number): void {
    const p = this.rules.player

    // ---- 蹲下 / 站起来（头顶有东西就站不起来）----
    if (input.crouch) {
      this.crouching = true
    } else if (this.crouching) {
      if (this.free(this.x, this.y, this.z, p.height) && this.headFree(this.x, this.y, this.z, p.height)) {
        this.crouching = false
      }
    }
    const targetEye = (this.crouching ? p.crouchEye : p.eye) * this.eyeScale
    this.eyeHeight += (targetEye - this.eyeHeight) * Math.min(1, dt * 14)
    this.stepOffset *= Math.max(0, 1 - dt * 12)

    // ---- 想往哪走 ----
    const wx = this.wishX, wz = this.wishZ
    const maxSpeed = this.speed * (this.crouching ? p.crouchSpeedMul : 1)
    const sliding = this.slideUntil > 0 && now < this.slideUntil
    const accel = (this.onGround ? (sliding ? 22 : p.accelGround) : p.accelAir) * dt
    // 速度朝"想要的速度"靠拢，每帧最多变 accel 这么多：松开按键就是朝 0 靠拢，等于刹车
    const dvx = wx * maxSpeed - this.vx, dvz = wz * maxSpeed - this.vz
    const dv = Math.hypot(dvx, dvz)
    if (dv > 1e-6) {
      // 空中不按方向键时不减速，保持惯性（跳出去的距离才对）
      if (this.onGround || wx !== 0 || wz !== 0) {
        const k = Math.min(1, accel / dv)
        this.vx += dvx * k
        this.vz += dvz * k
      }
    }

    // ---- 跳、重力 ----
    if ((input.jump || this.jumpUntil >= now) && this.onGround && !this.crouching) {
      this.jumpUntil = -1
      this.vy = this.jumpSpeed
      this.onGround = false
    }
    this.vy -= p.gravity * dt
    if (this.vy < -40) this.vy = -40

    // ---- 移动。一帧走太远就切成几小步，免得高速时穿过薄墙 ----
    const dist = Math.max(Math.abs(this.vx), Math.abs(this.vy), Math.abs(this.vz)) * dt
    const steps = Math.max(1, Math.ceil(dist / 0.25))
    const sub = dt / steps
    for (let i = 0; i < steps; i++) this.step(sub)

    // 掉出地图的保险
    const min = this.world.data.bounds.min
    if (this.y < min[1] - 30) {
      this.y = 2; this.vy = 0
    }
  }

  private step(dt: number): void {
    const wasGround = this.onGround
    const stepH = this.rules.player.stepHeight
    const x0 = this.x, z0 = this.z, y0 = this.y, oldOffset = this.stepOffset

    // x
    if (this.vx !== 0) {
      const nx = this.x + this.vx * dt
      if (this.free(nx, this.y, this.z, this.height)) this.x = nx
      else if (!this.tryStepUp(nx, this.z, stepH)) {
        this.x = this.resolveX(nx, this.vx > 0)
        this.vx = 0
      }
    }
    // z
    if (this.vz !== 0) {
      const nz = this.z + this.vz * dt
      if (this.free(this.x, this.y, nz, this.height)) this.z = nz
      else if (!this.tryStepUp(this.x, nz, stepH)) {
        this.z = this.resolveZ(nz, this.vz > 0)
        this.vz = 0
      }
    }
    // 地图先分轴解算，再沿实际位移扫过人物圆柱，不能把人当成台阶迈过去。
    if ((this.x !== x0 || this.z !== z0) && this.bodies.length) {
      this.slideBodies(x0, z0)
      if (this.y !== y0 && this.x === x0 && this.z === z0) {
        this.y = y0
        this.stepOffset = oldOffset
      }
    }
    // y
    const ny = this.y + this.vy * dt
    if (this.vy <= 0) {
      // 往下：脚底扫过的这一段里有没有顶面
      const top = this.support(ny - EPS, this.y + EPS)
      if (top !== null) {
        if (!wasGround) this.landed = -this.vy
        this.y = top
        this.vy = 0
        this.onGround = true
      } else if (wasGround && this.vy > -3) {
        // 刚走出台阶边缘：下面一步之内有地面就直接贴下去，下楼梯才不会一蹦一蹦
        const below = this.support(this.y - stepH - EPS, this.y)
        if (below !== null) {
          this.stepOffset += this.y - below
          this.y = below
          this.vy = 0
        } else {
          this.y = ny
          this.onGround = false
        }
      } else {
        this.y = ny
        this.onGround = false
      }
    } else {
      // 往上：撞到天花板就停
      if (this.free(this.x, ny, this.z, this.height) && this.headFree(this.x, ny, this.z, this.height)) {
        this.y = ny
      } else {
        this.vy = 0
      }
      this.onGround = false
    }
  }

  private top(q: Body): number {
    return q.y + (q.crouch ? this.rules.player.crouchHeight : this.rules.player.height)
  }

  private aboveFootprint(q: Body, x: number, z: number): boolean {
    const d = this.half * 2
    return (q.x - x) ** 2 + (q.z - z) ** 2 < d * d - 1e-8
  }

  private support(low: number, high: number): number | null {
    // 支撑与 free 横向使用相同的开区间，不能让不足 1mm 的台阶接触一帧算地面、一帧算墙。
    const h = this.half
    let floor = this.world.groundTop(this.x - h, this.z - h, this.x + h, this.z + h, low, high)
    for (const q of this.bodies) {
      const top = this.top(q)
      if (top >= low && top <= high && (floor === null || top > floor)
          && this.aboveFootprint(q, this.x, this.z)) floor = top
    }
    return floor
  }

  private headFree(x: number, y: number, z: number, height: number): boolean {
    for (const q of this.bodies) {
      if (q.y < y + height - EPS && this.top(q) > y + EPS && this.aboveFootprint(q, x, z)) return false
    }
    return true
  }

  private stopInto(nx: number, nz: number): void {
    const inward = Math.max(0, nx * this.vx + nz * this.vz)
    this.vx -= inward * nx
    this.vz -= inward * nz
  }

  private slideBodies(x: number, z: number): void {
    // 留两毫米余量抵消网络坐标取整。第二次扫掠处理滑动后紧挨着的另一个人。
    const d = 2 * this.half + 2 * EPS
    let dx = this.x - x, dz = this.z - z
    for (let pass = 0; pass < 2; pass++) {
      const a = dx * dx + dz * dz
      if (a < 1e-12) break
      let hit: Body | undefined, time = 1
      for (const q of this.bodies) {
        const ox = x - q.x, oz = z - q.z
        if (Math.abs(ox) > d + Math.abs(dx) || Math.abs(oz) > d + Math.abs(dz)) continue
        if (this.y >= this.top(q) - EPS || this.y + this.height <= q.y + EPS) continue
        const b = ox * dx + oz * dz
        if (b >= -1e-10) continue // 忽略沿切线滑动时的浮点误差
        const disc = b * b - a * (ox * ox + oz * oz - d * d)
        if (disc <= 0) continue
        const t = Math.max(0, (-b - Math.sqrt(disc)) / a)
        if (t < time) { hit = q; time = t }
      }
      if (!hit) {
        if (pass === 0) return
        if (this.free(x + dx, this.y, z + dz, this.height)) { x += dx; z += dz }
        break
      }
      const cx = x + dx * time, cz = z + dz * time
      if (!this.free(cx, this.y, cz, this.height)) break
      x = cx; z = cz
      const len = Math.hypot(hit.x - x, hit.z - z)
      if (len < EPS) break
      const nx = (hit.x - x) / len, nz = (hit.z - z) / len
      this.stopInto(nx, nz)
      const into = nx * dx + nz * dz
      dx = (dx - nx * into) * (1 - time)
      dz = (dz - nz * into) * (1 - time)
    }
    this.x = x
    this.z = z
  }

  /** 人站在 (x, y, z) 时身体范围内有没有东西。脚底抬高一点点，免得把正踩着的地面算进去。 */
  private free(x: number, y: number, z: number, height: number): boolean {
    const h = this.half
    return this.world.boxFree(x - h, y + EPS * 2, z - h, x + h, y + height, z + h)
  }

  /** 前面被矮东西挡住：如果它不超过一步的高度、上面又站得下，就直接迈上去。 */
  private tryStepUp(nx: number, nz: number, stepH: number): boolean {
    if (!this.onGround) return false
    const h = this.half
    let top = -Infinity
    this.world.overlaps(nx - h, this.y + EPS * 2, nz - h, nx + h, this.y + this.height, nz + h,
      (_x0, _y0, _z0, _x1, y1) => { if (y1 > top) top = y1 })
    if (top === -Infinity || top - this.y > stepH + EPS) return false
    if (!this.free(nx, top, nz, this.height) || !this.headFree(nx, top, nz, this.height)) return false
    this.stepOffset -= top - this.y
    this.x = nx
    this.z = nz
    this.y = top
    return true
  }

  private resolveX(nx: number, positive: boolean): number {
    const h = this.half
    let edge = positive ? Infinity : -Infinity
    this.world.overlaps(nx - h, this.y + EPS * 2, this.z - h, nx + h, this.y + this.height, this.z + h,
      (x0, _y0, _z0, x1) => {
        if (positive) { if (x0 < edge) edge = x0 } else if (x1 > edge) edge = x1
      })
    if (!isFinite(edge)) return this.x
    const out = positive ? edge - h - EPS : edge + h + EPS
    // 只允许往回退，不允许"退"到比原来还远的地方
    return positive ? Math.max(this.x, Math.min(out, nx)) : Math.min(this.x, Math.max(out, nx))
  }

  private resolveZ(nz: number, positive: boolean): number {
    const h = this.half
    let edge = positive ? Infinity : -Infinity
    this.world.overlaps(this.x - h, this.y + EPS * 2, nz - h, this.x + h, this.y + this.height, nz + h,
      (_x0, _y0, z0, _x1, _y1, z1) => {
        if (positive) { if (z0 < edge) edge = z0 } else if (z1 > edge) edge = z1
      })
    if (!isFinite(edge)) return this.z
    const out = positive ? edge - h - EPS : edge + h + EPS
    return positive ? Math.max(this.z, Math.min(out, nz)) : Math.min(this.z, Math.max(out, nz))
  }
}
