// 地图：把服务端发来的盒子列表变成能看的画面，以及能撞的碰撞体。
import * as THREE from 'three'
import { MATERIAL_TILE, type Assets } from './assets'
import type { MapData } from './types'
import { Scenery } from './scenery'
import { portSurface, portOcclusion } from './tideport'

const FLAG_DECOR = 1
const FLAG_CLIP = 2
const CELL = 4 // 碰撞用的空间网格，格子边长（米）

export interface RayHit {
  t: number
  nx: number
  ny: number
  nz: number
}

export class World {
  readonly group = new THREE.Group()
  /** 会挡人的盒子，每 6 个数一组：x0 y0 z0 x1 y1 z1 */
  private solid: number[] = []
  /** 对应的盒子挡不挡子弹（空气墙不挡） */
  private blocksBullet: boolean[] = []
  private grid = new Map<number, number[]>()
  private gx0: number
  private gz0: number
  private nx: number
  private nz: number
  private disposables: { dispose(): void }[] = []
  private scenery: Scenery
  sun: THREE.DirectionalLight | null = null

  constructor(readonly data: MapData, assets: Assets, scene: THREE.Scene, renderer: THREE.WebGLRenderer) {
    const { min, max } = data.bounds
    this.gx0 = min[0]
    this.gz0 = min[2]
    this.nx = Math.max(1, Math.ceil((max[0] - min[0]) / CELL))
    this.nz = Math.max(1, Math.ceil((max[2] - min[2]) / CELL))
    this.buildCollision()
    this.buildMeshes(assets)
    this.buildEnvironment(scene, renderer)
    this.scenery = new Scenery(data)
    this.group.add(this.scenery)
    scene.add(this.group)
  }

  update(now: number): void {
    this.scenery.update(now)
  }

  dispose(scene: THREE.Scene): void {
    scene.remove(this.group)
    this.scenery.dispose()
    this.sun?.shadow.dispose()
    for (const d of this.disposables) d.dispose()
    scene.fog = null
    scene.background = null
  }

  // ---------------------------------------------------------------
  // 碰撞
  // ---------------------------------------------------------------

  private buildCollision(): void {
    for (const b of this.data.boxes) {
      if (b[7] === FLAG_DECOR) continue
      const index = this.solid.length / 6
      this.solid.push(b[0], b[1], b[2], b[3], b[4], b[5])
      this.blocksBullet.push(b[7] !== FLAG_CLIP)
      const [ix0, iz0] = this.cell(b[0], b[2])
      const [ix1, iz1] = this.cell(b[3], b[5])
      for (let ix = ix0; ix <= ix1; ix++) {
        for (let iz = iz0; iz <= iz1; iz++) {
          const key = ix * 4096 + iz
          let list = this.grid.get(key)
          if (!list) this.grid.set(key, (list = []))
          list.push(index)
        }
      }
    }
  }

  private cell(x: number, z: number): [number, number] {
    const ix = Math.min(this.nx - 1, Math.max(0, Math.floor((x - this.gx0) / CELL)))
    const iz = Math.min(this.nz - 1, Math.max(0, Math.floor((z - this.gz0) / CELL)))
    return [ix, iz]
  }

  private scratch: number[] = []
  private stamp = new Map<number, number>()
  private stampId = 0

  /** 俯视图上可能碰到矩形 [x0,x1]×[z0,z1] 的盒子（结果数组是复用的，下次调用会被覆盖）。 */
  private query(x0: number, z0: number, x1: number, z1: number): number[] {
    const out = this.scratch
    out.length = 0
    const [ix0, iz0] = this.cell(x0, z0)
    const [ix1, iz1] = this.cell(x1, z1)
    const id = ++this.stampId
    for (let ix = ix0; ix <= ix1; ix++) {
      for (let iz = iz0; iz <= iz1; iz++) {
        const list = this.grid.get(ix * 4096 + iz)
        if (!list) continue
        for (const i of list) {
          if (this.stamp.get(i) !== id) {
            this.stamp.set(i, id)
            out.push(i)
          }
        }
      }
    }
    return out
  }

  /** 这块空间里有没有实体。 */
  boxFree(x0: number, y0: number, z0: number, x1: number, y1: number, z1: number): boolean {
    const s = this.solid
    for (const i of this.query(x0, z0, x1, z1)) {
      const k = i * 6
      if (s[k] < x1 && s[k + 3] > x0 && s[k + 1] < y1 && s[k + 4] > y0 && s[k + 2] < z1 && s[k + 5] > z0) return false
    }
    return true
  }

  /**
   * 和这块空间相交的所有盒子，调用 visit(x0,y0,z0,x1,y1,z1)。
   * 人物控制器用它来决定被挡住以后往哪边退。
   */
  overlaps(x0: number, y0: number, z0: number, x1: number, y1: number, z1: number,
           visit: (bx0: number, by0: number, bz0: number, bx1: number, by1: number, bz1: number) => void): boolean {
    const s = this.solid
    let any = false
    for (const i of this.query(x0, z0, x1, z1)) {
      const k = i * 6
      if (s[k] < x1 && s[k + 3] > x0 && s[k + 1] < y1 && s[k + 4] > y0 && s[k + 2] < z1 && s[k + 5] > z0) {
        any = true
        visit(s[k], s[k + 1], s[k + 2], s[k + 3], s[k + 4], s[k + 5])
      }
    }
    return any
  }

  /** 脚下 [x0,x1]×[z0,z1] 范围内、高度在 [yLow, yHigh] 之间最高的那个顶面；没有返回 null。 */
  groundTop(x0: number, z0: number, x1: number, z1: number, yLow: number, yHigh: number): number | null {
    const s = this.solid
    let best: number | null = null
    for (const i of this.query(x0, z0, x1, z1)) {
      const k = i * 6
      if (s[k] < x1 && s[k + 3] > x0 && s[k + 2] < z1 && s[k + 5] > z0) {
        const top = s[k + 4]
        if (top >= yLow && top <= yHigh && (best === null || top > best)) best = top
      }
    }
    return best
  }

  /** 射线检测（子弹轨迹、弹孔用）。d 必须是单位向量。没打到任何东西返回 null。 */
  raycast(ox: number, oy: number, oz: number, dx: number, dy: number, dz: number, maxDist: number): RayHit | null {
    const s = this.solid
    let best = maxDist
    let nx = 0, ny = 0, nz = 0
    let found = false
    const n = this.blocksBullet.length
    // 盒子只有几百个，直接全部试一遍就够快了（一枪最多九条射线）
    for (let i = 0; i < n; i++) {
      if (!this.blocksBullet[i]) continue
      const k = i * 6
      let tmin = 0, tmax = best
      let axis = -1, sign = 0
      // x
      if (Math.abs(dx) < 1e-9) {
        if (ox < s[k] || ox > s[k + 3]) continue
      } else {
        let ta = (s[k] - ox) / dx, tb = (s[k + 3] - ox) / dx, sg = -1
        if (ta > tb) { const tmp = ta; ta = tb; tb = tmp; sg = 1 }
        if (ta > tmin) { tmin = ta; axis = 0; sign = sg }
        if (tb < tmax) tmax = tb
        if (tmin > tmax) continue
      }
      // y
      if (Math.abs(dy) < 1e-9) {
        if (oy < s[k + 1] || oy > s[k + 4]) continue
      } else {
        let ta = (s[k + 1] - oy) / dy, tb = (s[k + 4] - oy) / dy, sg = -1
        if (ta > tb) { const tmp = ta; ta = tb; tb = tmp; sg = 1 }
        if (ta > tmin) { tmin = ta; axis = 1; sign = sg }
        if (tb < tmax) tmax = tb
        if (tmin > tmax) continue
      }
      // z
      if (Math.abs(dz) < 1e-9) {
        if (oz < s[k + 2] || oz > s[k + 5]) continue
      } else {
        let ta = (s[k + 2] - oz) / dz, tb = (s[k + 5] - oz) / dz, sg = -1
        if (ta > tb) { const tmp = ta; ta = tb; tb = tmp; sg = 1 }
        if (ta > tmin) { tmin = ta; axis = 2; sign = sg }
        if (tb < tmax) tmax = tb
        if (tmin > tmax) continue
      }
      if (tmin < best) {
        best = tmin
        found = true
        nx = axis === 0 ? sign : 0
        ny = axis === 1 ? sign : 0
        nz = axis === 2 ? sign : 0
      }
    }
    return found ? { t: best, nx, ny, nz } : null
  }

  // ---------------------------------------------------------------
  // 画面
  // ---------------------------------------------------------------

  /** 同一种材质的所有盒子合并成一个网格：几百个盒子只需要十几次绘制调用。 */
  private buildMeshes(assets: Assets): void {
    const data = this.data
    const perMat = new Map<number, { pos: number[]; nor: number[]; uv: number[]; col: number[]; idx: number[] }>()
    const tint = new THREE.Color()
    for (const b of data.boxes) {
      if (b[7] === FLAG_CLIP) continue
      let buf = perMat.get(b[6])
      if (!buf) perMat.set(b[6], (buf = { pos: [], nor: [], uv: [], col: [], idx: [] }))
      const tile = MATERIAL_TILE[data.mats[b[6]]] ?? 3
      // set() 已从 sRGB 转成线性空间，再转一次会把大部分有色表面压到接近黑色。
      if (b[8]) tint.set(data.tints[b[8]])
      else tint.setRGB(1, 1, 1)
      addBox(buf, b[0], b[1], b[2], b[3], b[4], b[5], tile, tint)
    }
    const port = data.id === 'tideport' || data.id === 'bastion'
    const panel = port ? portSurface() : makePanel()
    const shade = port ? portOcclusion(data) : undefined
    if (shade) this.disposables.push(shade)
    this.disposables.push(panel)
    for (const [matIndex, buf] of perMat) {
      const name = data.mats[matIndex]
      const set = assets.textures.get(name)
      const plated = name === 'metal' || name==='tiles' || name==='panel'
      const bump = plated ? 0.11 : 0.56
      const geo = new THREE.BufferGeometry()
      geo.setAttribute('position', new THREE.Float32BufferAttribute(buf.pos, 3))
      geo.setAttribute('normal', new THREE.Float32BufferAttribute(buf.nor, 3))
      geo.setAttribute('uv', new THREE.Float32BufferAttribute(buf.uv, 2))
      geo.setAttribute('color', new THREE.Float32BufferAttribute(buf.col, 3))
      geo.setIndex(buf.idx)
      const mat = new THREE.MeshStandardMaterial({
        map: plated ? panel : set?.diff ?? null,
        normalMap: plated?null:set?.nor ?? null,
        // arm 贴图的三个通道：R 环境光遮蔽、G 粗糙度、B 金属度，three.js 正好各取一个通道
        aoMap: plated?null:set?.arm ?? null,
        roughnessMap: set?.arm ?? null,
        metalnessMap: set?.arm ?? null,
        roughness: data.id === 'greenhouse' && plated ? 0.52 : 1,
        normalScale: new THREE.Vector2(bump, bump),
        aoMapIntensity: 0.68,
        metalness: plated?.07:set ? 0.26 : 0,
        vertexColors: true,
      })
      if (shade) {
        // 接地阴影按世界坐标索引，三层可行走平面独立采样。
        const uv = []
        for (let i = 0; i < buf.pos.length; i += 3) {
          const y = buf.pos[i+1]
          const layer = buf.nor[i+1] !== 1 ? 3 : y === 7.25 ? 2 : y === 4 ? 1 : y <= 0 ? 0 : 3
          uv.push((buf.pos[i]+48)/96, ((buf.pos[i+2]+38)/76 + layer)*.25)
        }
        geo.setAttribute('uv1', new THREE.Float32BufferAttribute(uv, 2))
        mat.aoMap = shade
        mat.aoMapIntensity = 1
        mat.roughness = .87
      }
      const mesh = new THREE.Mesh(geo, mat)
      mesh.receiveShadow = true
      mesh.castShadow = true
      mesh.matrixAutoUpdate = false
      this.group.add(mesh)
      this.disposables.push(geo, mat)
    }
  }

  private buildEnvironment(scene: THREE.Scene, renderer: THREE.WebGLRenderer): void {
    const env = this.data.env
    scene.fog = new THREE.Fog(env.fog[0], env.fog[1], env.fog[2])
    renderer.toneMappingExposure = env.exposure ?? 1

    scene.background = new THREE.Color(env.sky[0])

    if (env.stars) {
      const pts: number[] = []
      for (let i = 0; i < 700; i++) {
        const u = Math.random() * Math.PI * 2, v = Math.random() * 0.9 + 0.08
        const r = 380
        pts.push(Math.cos(u) * Math.sqrt(1 - v * v) * r, v * r, Math.sin(u) * Math.sqrt(1 - v * v) * r)
      }
      const g = new THREE.BufferGeometry()
      g.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3))
      const m = new THREE.PointsMaterial({ color: 0xcfd8ff, size: 1.5, sizeAttenuation: false, fog: false, transparent: true })
      this.group.add(new THREE.Points(g, m))
      this.disposables.push(g, m)
    }

    const hemi = new THREE.HemisphereLight(env.hemi[0], env.hemi[1], env.hemi[2])
    this.group.add(hemi)

    const sun = new THREE.DirectionalLight(env.sun.color, env.sun.intensity)
    const { min, max } = this.data.bounds
    const cx = (min[0] + max[0]) / 2, cz = (min[2] + max[2]) / 2
    const dir = new THREE.Vector3(...env.sun.dir).normalize()
    sun.position.set(cx + dir.x * 80, dir.y * 80, cz + dir.z * 80)
    sun.target.position.set(cx, 0, cz)
    if (env.shadows) {
      const half = Math.hypot(max[0] - min[0], max[2] - min[2]) / 2 + 1
      sun.castShadow = true
      sun.shadow.mapSize.set(2048, 2048)
      const cam = sun.shadow.camera
      cam.left = -half; cam.right = half; cam.top = half; cam.bottom = -half
      cam.near = 10; cam.far = 200
      cam.updateProjectionMatrix()
      sun.shadow.bias = -0.0006
      sun.shadow.normalBias = 0.04
    }
    this.group.add(sun, sun.target)
    this.sun = sun

    // 灯具外壳和发光面在 Scenery 里批量绘制。
    for (const l of this.data.lights) {
      const light = new THREE.PointLight(l.color, l.intensity * 70, l.dist, 1.7)
      light.position.set(l.pos[0], l.pos[1], l.pos[2])
      this.group.add(light)
    }
  }
}

/** 低反差的合金板拼缝。保留原贴图的微表面和粗糙度，避免压花干扰角色轮廓。 */
function makePanel(): THREE.CanvasTexture {
  const tile = document.createElement('canvas')
  tile.width = tile.height = 512
  const g = tile.getContext('2d')!
  g.fillStyle = '#566273'
  g.fillRect(0, 0, 512, 512)
  for (let i = 0; i < 2; i++) {
    const top = i * 256
    const grad = g.createLinearGradient(0, top, 512, top+256)
    grad.addColorStop(0, '#b9c2cb')
    grad.addColorStop(0.44, i ? '#cbd1d7' : '#c2cbd0')
    grad.addColorStop(1, '#b9c0c7')
    g.fillStyle = grad
    g.beginPath()
    g.roundRect(1, top+1, 510, 254, 9)
    g.fill()
    g.strokeStyle = '#e3e9ed'
    g.strokeRect(4, top+4, 504, 248)
    g.fillStyle = '#7e8d9f'
    for (const x of [13, 499]) {
      for (const y of [13, 243]) {
        g.beginPath()
        g.arc(x, top + y, 3, 0, Math.PI*2)
        g.fill()
      }
    }
    g.fillRect(31, top+235, 55, 5)
    for (let n = 0; n < 6; n++) g.fillRect(92+n*7, top+235, 3, 5)
  }
  const tex = new THREE.CanvasTexture(tile)
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping
  tex.anisotropy = 4
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

/** 往缓冲区里加一个盒子的六个面。UV 直接用世界坐标算，这样相邻盒子的贴图能接上。 */
function addBox(buf: { pos: number[]; nor: number[]; uv: number[]; col: number[]; idx: number[] },
                x0: number, y0: number, z0: number, x1: number, y1: number, z1: number,
                tile: number, tint: THREE.Color): void {
  const face = (ax: number, ay: number, az: number, bx: number, by: number, bz: number,
                cx: number, cy: number, cz: number, dx: number, dy: number, dz: number,
                nx: number, ny: number, nz: number) => {
    const base = buf.pos.length / 3
    const corners = [[ax, ay, az], [bx, by, bz], [cx, cy, cz], [dx, dy, dz]]
    for (const [x, y, z] of corners) {
      buf.pos.push(x, y, z)
      buf.nor.push(nx, ny, nz)
      buf.col.push(tint.r, tint.g, tint.b)
      if (nx !== 0) buf.uv.push(z / tile, y / tile)
      else if (ny !== 0) buf.uv.push(x / tile, z / tile)
      else buf.uv.push(x / tile, y / tile)
    }
    buf.idx.push(base, base + 1, base + 2, base, base + 2, base + 3)
  }
  face(x1, y0, z1, x1, y0, z0, x1, y1, z0, x1, y1, z1, 1, 0, 0)
  face(x0, y0, z0, x0, y0, z1, x0, y1, z1, x0, y1, z0, -1, 0, 0)
  face(x0, y1, z1, x1, y1, z1, x1, y1, z0, x0, y1, z0, 0, 1, 0)
  face(x0, y0, z0, x1, y0, z0, x1, y0, z1, x0, y0, z1, 0, -1, 0)
  face(x0, y0, z1, x1, y0, z1, x1, y1, z1, x0, y1, z1, 0, 0, 1)
  face(x1, y0, z0, x0, y0, z0, x0, y1, z0, x1, y1, z0, 0, 0, -1)
}
