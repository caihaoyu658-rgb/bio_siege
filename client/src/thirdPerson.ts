import * as T from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'
import type { CharacterModel } from './actors'
import { addHands, mainWrist, bladeWrist, offWrist, poseGuard, type BladeMotion } from './grip'

// 侧面投影得到的 GLB 把袖子、背包、衣摆焊在了一起。保留肩甲和披风，
// 收回原来垂在腰侧的双臂，并且不再让衣摆参与手臂运动。
const torsos = new WeakMap<T.BufferGeometry, T.BufferGeometry>()
const sleeves = new Map<string, T.BufferGeometry>()
const smooth = T.MathUtils.smoothstep
// 上衣、护腕、镶边、肩宽的一半（米）
const uniforms: Record<string, [number, number, number, number]> = {
  swat:      [0x343452, 0x746887, 0x5de8ff, .221],
  scout:     [0xe95614, 0x463942, 0xffac39, .179],
  rescue:    [0x9b233e, 0xefe9ef, 0xf23e64, .193],
  research:  [0xe9dbcf, 0x66733e, 0xbedd59, .185],
  guardian:  [0x8b2836, 0xffebcc, 0xeb9e40, .254],
  dash:      [0x504274, 0x96abef, 0x69edff, .218],
  overdrive: [0x47305d, 0x7b4892, 0xf4b050, .196],
}

function torso(source: T.BufferGeometry, id: string): T.BufferGeometry {
  const cached = torsos.get(source)
  if (cached) return cached
  const geo = source.clone()
  const { position, skinIndex, skinWeight, uv } = geo.attributes
  const cape = id === 'guardian' || id === 'overdrive'
  const waist = cape ? .24 : id === 'dash' ? .18 : .196
  // 侧面原画的手套也被投影到了腰带上。这些三角形改采背面的布料。
  // 只拆纹理边界的共用顶点，不让跨图插值露出图集背景。
  const duplicates = new Map<number, number>()
  const indices = geo.index!
  for (let i = 0; i < indices.count; i += 3) {
    const j = indices.getX(i)
    const y = position.getY(j), u = uv.getX(j)
    if (y < .756 || y > 1.275) continue
    const side = u > .26 && u < .46
    const cloak = cape && Math.abs(position.getX(j)) > .233 && y < 1.23 && u < .26
    if (!side && !cloak) continue
    for (let n = i; n < i + 3; n++) {
      const old = indices.getX(n)
      if (!duplicates.has(old)) duplicates.set(old, position.count + duplicates.size)
      indices.setX(n, duplicates.get(old)!)
    }
  }
  for (let i = 0; i < position.count; i++) {
    const x = position.getX(i), y = position.getY(i), z = position.getZ(i)
    // 臂骨在骨骼数组中为 2/3 和 6/7，改由躯干承重，保留髋部与头部权重。
    if (skinIndex.getZ(i) === 2 || skinIndex.getZ(i) === 6) {
      skinIndex.setZ(i, 0)
      skinIndex.setW(i, 0)
    }
    if (y < .74 || y > 1.42) continue
    if (y < 1.1) {
      const hip = (1 - smooth(y, .68, 1.1)) * (1 - .65 * smooth(z, .10, .23))
      skinIndex.setZ(i, x > 0 ? 4 : 8)
      skinWeight.setXYZW(i, 1 - hip, 0, hip, 0)
    }
    const a = Math.abs(x)
    const limit = waist + .048 * (1 - smooth(y, .88, 1.08))
    let k = smooth(a, limit - .02, limit + .057) * smooth(y, .74, .89) * (1 - smooth(y, 1.21, 1.39))
    if (cape) k *= 1 - smooth(z, .05, .20) * .81
    position.setX(i, x + (Math.sign(x) * (limit - .066) - x) * k)
    position.setZ(i, z * (1 - k * .79))
  }
  for (const [key, attribute] of Object.entries(geo.attributes)) {
    const dst = new T.BufferAttribute(new (attribute.array.constructor as new (n: number) => T.TypedArray)(
      (position.count + duplicates.size) * attribute.itemSize), attribute.itemSize, attribute.normalized)
    dst.array.set(attribute.array)
    for (const [old, fresh] of duplicates) {
      dst.copyAt(fresh, attribute as T.BufferAttribute, old)
      if (key === 'uv') {
        const x = source.attributes.position.getX(old), z = source.attributes.position.getZ(old)
        const middle = id === 'dash' ? .582 : id === 'swat' ? .592 : .603
        const width = .031 + .022 * Math.tanh(z * 7)
        dst.setX(fresh, middle + Math.sign(x) * width)
      }
    }
    geo.setAttribute(key, dst)
  }
  torsos.set(source, geo)
  return geo
}

// 两臂和空闲的左手共用一个蒙皮网格。骨头从关节沿 -Y 伸出，长度归一到 30 厘米。
function armMesh(id: string): T.BufferGeometry {
  const cached = sleeves.get(id)
  if (cached) return cached
  const [cloth, plate, trim, width] = uniforms[id]
  const armU: Record<string,number> = {
    swat: .365, scout: .378, rescue: .35, research: .354, guardian: .368, dash: .353, overdrive: .36,
  }
  const parts: T.BufferGeometry[] = []
  const liner = 0x242336
  function add(bone: number, geo: T.BufferGeometry, color: number) {
    const n = geo.attributes.position.count
    const c = new T.Color(color), colors = new Float32Array(n * 3)
    const idx = new Uint16Array(n * 4), weight = new Float32Array(n * 4)
    const { uv, position } = geo.attributes
    const fabric = color === cloth || (color === plate && id !== 'scout')
    for (let i = 0; i < n; i++) {
      c.toArray(colors, i * 3)
      idx[i * 4] = bone
      weight[i * 4] = 1
      // 把侧面原画里的袖子沿着新的手臂包裹起来，袖标和护腕保留角色配色。
      if (fabric) {
        uv.setXY(i, armU[id] + position.getZ(i) * .219, .253 + (bone % 2) * .116 - position.getY(i) * .385)
      } else uv.setXY(i, 0, 0)
    }
    geo.setAttribute('color', new T.BufferAttribute(colors, 3))
    geo.setAttribute('skinIndex', new T.BufferAttribute(idx, 4))
    geo.setAttribute('skinWeight', new T.BufferAttribute(weight, 4))
    parts.push(geo)
  }
  const bulk = width / .211
  function tube(b: number, a: number, z: number, r1: number, r2: number, c: number) {
    add(b, new T.CylinderGeometry(r1 * bulk, r2 * bulk, z - a, 12).translate(0, -(a + z) / 2, 0), c)
  }
  for (const b of [0, 2]) {
    const r = .088 * bulk
    add(b, new T.SphereGeometry(r, 12, 8), cloth)
    tube(b, .01, .28, .083, .055, cloth)
    tube(b, .048, .086, .085, .08, plate)
    tube(b, .086, .094, .082, .078, trim)
    tube(b, .195, .224, .07, .068, liner)
    tube(b, .226, .25, .068, .069, cloth)
    add(b + 1, new T.SphereGeometry(.066 * bulk, 12, 8), liner)
    tube(b + 1, .018, .30, .061, .038, liner)
    tube(b + 1, .05, .077, .068, .075, plate)
    tube(b + 1, .077, .207, .075, .053, plate)
    tube(b + 1, .082, .09, .076, .074, trim)
    tube(b + 1, .207, .221, .054, .05, trim)
    tube(b + 1, .24, .27, .049, .048, liner)
  }
  // 手枪时左手垫在握把下方。
  add(4, new T.SphereGeometry(1, 12, 8).scale(.045, .047, .064).translate(0, 0, -.031), liner)
  for (let j = 0; j < 4; j++) {
    add(4, new T.SphereGeometry(1, 8, 6).scale(.038, .014, .018)
      .translate(.016, .031 - j * .021, -.078), 0x39394b)
  }
  add(4, new T.CapsuleGeometry(.016, .044, 3, 6).rotateX(1.28).translate(.029, .029, -.042), liner)
  const shape = mergeGeometries(parts)!
  sleeves.set(id, shape)
  return shape
}

export class CarryRig {
  readonly joints: T.Bone[]
  readonly trunk: T.Object3D
  readonly head: T.Object3D
  readonly hip: T.Object3D
  readonly width: number
  readonly armored: boolean
  constructor(body: CharacterModel) {
    const root = body.root
    this.trunk = root.getObjectByName('Body')!
    this.head = root.getObjectByName('Head')!
    this.hip = root.getObjectByName('HipR')!
    const skin = root.children.find(o => o instanceof T.SkinnedMesh) as T.SkinnedMesh
    this.armored = body.rigName === 'falcon'
    if (this.armored) {
      // 新模型的袖子、护腕和上臂有单独的蒙皮分区，直接驱动原装甲。
      this.width = .204
      const bones = skin.skeleton.bones
      this.joints = [bones[2], bones[3], bones[6], bones[7], new T.Bone()]
      return
    }
    this.joints = Array.from({ length: 5 }, () => new T.Bone())
    this.width = uniforms[body.rigName][3]
    skin.geometry = torso(skin.geometry, body.rigName)
    const material = new T.MeshStandardMaterial({
      vertexColors: true, roughness: .54, metalness: .19, map: body.materials[0].map,
    })
    material.onBeforeCompile = shader => {
      shader.fragmentShader = shader.fragmentShader.replace('#include <map_fragment>', '')
        .replace('#include <color_fragment>', `
          #include <color_fragment>
          #ifdef USE_MAP
            if (vMapUv.x > .01) {
              vec3 detail = texture2D(map, vMapUv).rgb;
              if (min(detail.r,detail.b) < .32 || detail.g > .08) {
                diffuseColor.rgb = mix(diffuseColor.rgb, detail, .76);
                totalEmissiveRadiance += detail * .28;
              }
            }
          #endif
        `)
    }
    const arms = new T.SkinnedMesh(armMesh(body.rigName), material)
    arms.add(...this.joints)
    arms.bind(new T.Skeleton(this.joints))
    arms.castShadow = true
    arms.frustumCulled = false
    body.materials.push(material)
    root.add(arms)
  }
}

const down = new T.Vector3(0, -1, 0)
const axis = new T.Vector3(), pole = new T.Vector3(), offset = new T.Vector3()
const right = new T.Vector3(), left = new T.Vector3(), stock = new T.Vector3()
const equipped = new WeakSet<T.Group>()

// 肩腕连线与弯肘平面给出两段式逆运动学解。过长的枪允许略微伸展，手腕仍贴紧握点。
function bendArm(rig: CarryRig, side: 1 | -1, wrist: T.Vector3): void {
  const i = side === 1 ? 0 : 2
  const upper = rig.joints[i], lower = rig.joints[i + 1]
  const shoulder = upper.position.set(rig.width * side, rig.armored ? .555 : .445, rig.armored ? 0 : -.036)
    .applyQuaternion(rig.trunk.quaternion).add(rig.trunk.position)
  axis.subVectors(wrist, shoulder)
  const d = Math.max(.001, axis.length())
  axis.divideScalar(d)
  pole.set(.56 * side, -1, .27)
  pole.addScaledVector(axis, -pole.dot(axis)).normalize()
  const length = Math.max(rig.armored ? .255 : .299, d * .513)
  const height = Math.sqrt(Math.max(0, length * length - d * d * .25))
  const elbow = lower.position.copy(shoulder).addScaledVector(axis, d / 2).addScaledVector(pole, height)
  upper.quaternion.setFromUnitVectors(down, offset.subVectors(elbow, shoulder).normalize())
  lower.quaternion.setFromUnitVectors(down, offset.subVectors(wrist, elbow).normalize())
  upper.scale.y = lower.scale.y = length / .3
}

/** 大厅角色与对局中的持枪、持刀共用此解。pivot 与角色根节点同级。 */
export function updateCarry(body: CharacterModel, pivot: T.Group, gun: T.Group,
                            pitch = 0, reload = 0, swing?: BladeMotion, recoil = 0): boolean {
  const rig = body.carry
  if (!rig) return false
  const { weaponId, primary, support } = gun.userData
  if (!equipped.has(gun)) {
    addHands(gun, weaponId, false)
    equipped.add(gun)
  }
  const blade = weaponId === 'knife' || weaponId === 'longya'
  const draw = swing?.draw ?? 0, impact = swing?.impact ?? 0, follow = swing?.follow ?? 0
  const heavy = swing?.heavy
  const bob = rig.trunk.position.y - .94
  const gait = rig.hip.rotation.x
  const twist = (blade ? -.12 - draw*.28 + impact*.37 + follow*.49 : primary ? -.31 : -.11) + gait * .09
  rig.trunk.rotation.y = twist
  rig.head.rotation.y = -twist
  const aim = T.MathUtils.clamp(pitch, -.95, .95)
  rig.head.rotation.x = aim * .23
  const p = pivot.position, scale = body.root.scale
  if (blade) {
    const ready = rig.armored ? .43 : gun.userData.heroId ? .53 : .73
    p.set(.232 + draw*.165 - impact*.128 - follow*(heavy ? .22 : .338),
      1.147 + bob + aim*.19 + draw*(heavy ? .311 : .173) + impact*.175 - follow*.025,
      -.428 + gait*.051 + draw*.129 - impact*.24 - follow*.061)
    pivot.rotation.set(ready + aim*.55 + draw*.17 - impact*(ready-.09) - follow*(ready+.13),
      1.164 - draw*1.03 - impact*(heavy ? .97 : .78) + follow*(heavy ? -.37 : .26),
      (rig.armored ? -.92 + draw*.39 : -.21 + draw*.35) - impact*.49 - follow*.81, 'YXZ')
  } else {
    const angle = aim + recoil * (primary ? .042 : .11) - reload * .53
    pivot.rotation.set(angle, .028 + gait * .024 + reload * .29, -.045 - reload * .73, 'YXZ')
    if (primary) {
      if (gun.userData.stock) stock.fromArray(gun.userData.stock)
      else stock.set(0, .08, .21)
      const forward = .062 + Math.max(0, -angle) * .157 + Math.abs(angle) * .05
      p.set(.137 + reload * .062, 1.384 + bob - reload * .05, -forward + recoil * .018 - reload * .05)
      p.sub(stock.applyQuaternion(pivot.quaternion).divide(scale))
    } else {
      p.set(.072 + reload * .09, 1.368 + bob + Math.sin(angle) * .4, -.54 + Math.abs(aim) * .14 + recoil * .025 + reload * .14)
    }
  }
  right.fromArray(blade ? bladeWrist : mainWrist)
  right.applyQuaternion(pivot.quaternion).divide(scale).add(p)
  bendArm(rig, 1, right)
  const fist = rig.joints[4]
  if (blade) {
    const retreat = impact + follow
    left.set(-.263 - .051*retreat, 1.342 + bob + draw*.06 - retreat*.12, -.324 + retreat*.096 - gait*.065)
    if (rig.armored) left.x -= .056
    fist.scale.setScalar(.0001)
    offset.copy(left).multiply(scale).add(body.root.position)
    p.multiply(scale).add(body.root.position)
    poseGuard(gun,pivot,offset,.53+draw*.25,-.58,-.92+retreat*.4)
  } else if (primary && support) {
    left.fromArray(support).add(offset.fromArray(offWrist))
    left.applyQuaternion(pivot.quaternion).divide(scale).add(p)
    fist.scale.setScalar(.0001)
  } else {
    left.set(-.039, -.064, .039).applyQuaternion(pivot.quaternion).divide(scale).add(p)
    fist.scale.setScalar(1)
    fist.position.copy(left)
    fist.quaternion.copy(pivot.quaternion)
  }
  bendArm(rig, -1, left)
  if (!blade) p.multiply(scale).add(body.root.position)
  return true
}
