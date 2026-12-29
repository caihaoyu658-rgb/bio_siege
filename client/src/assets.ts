// 素材加载：贴图和模型。全部来自开源素材站，来源见 public/assets/CREDITS.md。
import * as THREE from 'three'
import { GLTFLoader, type GLTF } from 'three/addons/loaders/GLTFLoader.js'

export const MODEL_NAMES = [
  'human_swat', 'zombie_base', 'civ_man', 'civ_woman', 'civ_adventurer',
] as const

// 每种材质的贴图铺多大（米）。数值越大，砖块、木纹看起来越大。
export const MATERIAL_TILE: Record<string, number> = {
  concrete: 3.2, floor: 4, brick: 2.6, corrugated: 3, container: 2.6, metal: 2.2, rust: 2,
  grate: 1.6, wood: 1.1, tiles: 2.4, panel: 3, asphalt: 5, shutter: 3,
}

// 这几种材质在地图里会被染成各种颜色（红的蓝的集装箱、灰色货架），
// 所以先把贴图本身的颜色去掉、亮度拉到统一水平，只留下纹理的明暗。数字是目标平均亮度（0~255）。
const NEUTRAL: Record<string, number> = { container: 215, metal: 165 }

function neutralize(tex: THREE.Texture, target: number): THREE.Texture {
  const img = tex.image as HTMLImageElement
  const canvas = document.createElement('canvas')
  canvas.width = img.width
  canvas.height = img.height
  const g = canvas.getContext('2d', { willReadFrequently: true })!
  g.drawImage(img, 0, 0)
  const data = g.getImageData(0, 0, canvas.width, canvas.height)
  const px = data.data
  let sum = 0
  for (let i = 0; i < px.length; i += 4) sum += px[i] * 0.3 + px[i + 1] * 0.59 + px[i + 2] * 0.11
  const k = target / (sum / (px.length / 4))
  for (let i = 0; i < px.length; i += 4) {
    const l = Math.min(255, (px[i] * 0.3 + px[i + 1] * 0.59 + px[i + 2] * 0.11) * k)
    px[i] = px[i + 1] = px[i + 2] = l
  }
  g.putImageData(data, 0, 0)
  const out = new THREE.CanvasTexture(canvas)
  out.wrapS = out.wrapT = THREE.RepeatWrapping
  out.anisotropy = tex.anisotropy
  out.colorSpace = THREE.SRGBColorSpace
  tex.dispose()
  return out
}

export interface PbrSet {
  diff: THREE.Texture
  nor: THREE.Texture
  arm: THREE.Texture
}

export class Assets {
  models = new Map<string, GLTF>()
  textures = new Map<string, PbrSet>()
  private texLoader = new THREE.TextureLoader()
  private gltfLoader = new GLTFLoader()

  /** 加载所有模型和指定材质的贴图。onProgress 的参数是 0~1。 */
  async load(materials: string[], maxAnisotropy: number, onProgress: (ratio: number) => void): Promise<void> {
    const jobs: Promise<void>[] = []
    let done = 0
    const tick = () => onProgress(++done / jobs.length)

    for (const name of MODEL_NAMES) {
      if (this.models.has(name)) continue
      jobs.push(this.gltfLoader.loadAsync(`${import.meta.env.BASE_URL}assets/models/${name}.glb`).then((gltf) => {
        this.models.set(name, gltf)
        tick()
      }))
    }
    for (const mat of materials) {
      if (this.textures.has(mat)) continue
      const one = (kind: string, srgb: boolean) =>
        this.texLoader.loadAsync(`${import.meta.env.BASE_URL}assets/textures/${mat}/${kind}.jpg`).then((tex) => {
          tex.wrapS = tex.wrapT = THREE.RepeatWrapping
          tex.anisotropy = maxAnisotropy
          if (srgb) tex.colorSpace = THREE.SRGBColorSpace
          return tex
        })
      jobs.push(Promise.all([one('diff', true), one('nor', false), one('arm', false)]).then(([diff, nor, arm]) => {
        this.textures.set(mat, { diff: NEUTRAL[mat] ? neutralize(diff, NEUTRAL[mat]) : diff, nor, arm })
        tick()
      }))
    }
    if (jobs.length === 0) onProgress(1)
    await Promise.all(jobs)
  }

  model(name: string): GLTF {
    const gltf = this.models.get(name)
    if (!gltf) throw new Error(`模型没加载: ${name}`)
    return gltf
  }
}
