// 丧尸的第一人称视角：屏幕下方的两只爪子，以及挥爪、放技能的节奏。
import * as THREE from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'
import type { Controller } from './controller'
import type { Input } from './input'
import type { ZombiesFile } from './types'

export interface ClawHooks {
  attack(): void
  ability(): void
}

export class Claws {
  readonly group = new THREE.Group()
  private arms: THREE.Group[] = []
  private skin = new THREE.MeshStandardMaterial({ roughness: 0.64, flatShading: true })
  private nail = new THREE.MeshStandardMaterial({ color: 0x282238, roughness: 0.32, metalness: 0.26, flatShading: true })
  private glow = new THREE.MeshStandardMaterial({ color: 0x18141e, emissive: 0xff3641 })
  private cooldownMul = 1
  private nextAttack = 0
  private swingStart = -10
  private swingArm = 0
  private bobT = 0
  /** 技能还要多久能用（秒），由服务端的消息校正 */
  abilityReadyAt = 0

  constructor(private zombies: ZombiesFile, private hooks: ClawHooks) {
    for (const side of [-1, 1]) {
      const arm = new THREE.Group()
      const flesh: THREE.BufferGeometry[] = [], armor: THREE.BufferGeometry[] = [], veins: THREE.BufferGeometry[] = []
      const segment = (batch: THREE.BufferGeometry[], a: number[], b: number[], ra: number, rb: number) => {
        const delta = new THREE.Vector3().fromArray(b).sub(new THREE.Vector3().fromArray(a))
        const geo = new THREE.CylinderGeometry(rb, ra, delta.length(), 7)
        geo.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), delta.normalize()))
        batch.push(geo.translate((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2).toNonIndexed())
      }
      segment(flesh, [side * 0.12, -0.16, 0.56], [0, 0, -0.222], 0.081, 0.039)
      flesh.push(new THREE.IcosahedronGeometry(1, 1).scale(0.074, 0.041, 0.089).translate(0, 0, -0.248))
      for (let i = 0; i < 3; i++) {
        const z = -0.16 + i * 0.07
        segment(armor, [0, 0.012, z], [side * 0.047, 0.078 + i * 0.016, z + 0.054], 0.045, 0)
        segment(veins, [-side * 0.017, 0.033, z], [side * 0.03, 0.07 + i * 0.016, z + 0.034], 0.008, 0)
      }
      // 拇指和四根分节的弯指，指甲末端做发光切面。
      segment(flesh, [-side * 0.039, 0, -0.228], [-side * 0.102, -0.043, -0.283], 0.027, 0.015)
      segment(armor, [-side * 0.102, -0.043, -0.283], [-side * 0.112, -0.08, -0.322], 0.017, 0)
      for (let i = 0; i < 4; i++) {
        const x = (i - 1.5) * 0.033 * side
        const z = -0.413 + 0.013 * (i - 1) ** 2
        const base = [x, 0.009, -0.286], mid = [x * 1.43, 0.031, z + 0.054]
        const end = [x * 1.72, -0.009, z], tip = [x * 1.8, -0.096, z - 0.041]
        segment(flesh, base, mid, 0.02, 0.015)
        segment(flesh, mid, end, 0.016, 0.011)
        segment(armor, end, tip, 0.015, 0)
        segment(veins, [end[0], end[1], end[2] - 0.012], tip, 0.005, 0)
        segment(veins, [x * 0.52, 0.04, -0.23], [mid[0], mid[1] + 0.015, mid[2]], 0.0045, 0.002)
      }
      arm.add(new THREE.Mesh(mergeGeometries(flesh)!, this.skin),
        new THREE.Mesh(mergeGeometries(armor)!, this.nail), new THREE.Mesh(mergeGeometries(veins)!, this.glow))
      arm.userData.side = side
      this.arms.push(arm)
      this.group.add(arm)
    }
  }

  dispose(): void {
    this.group.traverse(o => { if (o instanceof THREE.Mesh) o.geometry.dispose() })
    this.skin.dispose()
    this.nail.dispose()
    this.glow.dispose()
  }

  setClass(zclass: string, mother: boolean): void {
    this.cooldownMul = this.zombies.classes[zclass]?.cooldownMul ?? 1
    const hex = this.zombies.classes[zclass]?.tint ?? '#ffffff'
    this.skin.color.set(0x557371)
    if (hex !== '#ffffff') this.skin.color.lerp(new THREE.Color(hex), 0.55)
    this.skin.emissive.setRGB(mother ? 0.07 : 0, 0, 0)
    this.glow.emissive.set(mother ? 0xff2434 : zclass === 'hunter' ? 0xbdea42 :
      zclass === 'hook' ? 0x32faec : zclass === 'brute' ? 0xffaf32 : zclass === 'butcher' ? 0xff7144 : zclass === 'shade' ? 0xbb64ff : 0xff4261)
  }

  cancelSwing(): void {
    this.swingStart = -10
  }

  restoreCooldown(now: number, attack: number): void {
    this.nextAttack = now + attack
  }

  reset(now: number): void {
    this.swingStart = -10
    this.nextAttack = now + 0.8
    this.abilityReadyAt = now + 3
  }

  update(dt: number, now: number, input: Input, ctrl: Controller, active: boolean): void {
    if (active) {
      if ((input.hit('Mouse0') || input.held('Mouse0')) && now >= this.nextAttack) {
        this.nextAttack = now + this.zombies.attack.cooldown * this.cooldownMul
        this.swingStart = now
        this.swingArm = 1 - this.swingArm
        this.hooks.attack()
      }
      if ((input.hit('KeyE') || input.hit('Mouse2')) && now >= this.abilityReadyAt) {
        this.abilityReadyAt = now + 1 // 先占住，等服务端回消息再改成真正的冷却
        this.hooks.ability()
      }
    }

    const speedK = ctrl.onGround ? Math.min(1, ctrl.horizontalSpeed / 5) : 0
    this.glow.emissiveIntensity = now >= this.abilityReadyAt ? 0.94 + Math.sin(now * 6) * 0.31 : 0.34
    this.bobT += dt * (5 + speedK * 7)
    const swing = (now - this.swingStart) / Math.max(.18, 2*this.zombies.attack.windup + this.zombies.attack.active)
    this.arms.forEach((arm, i) => {
      const side = arm.userData.side as number
      const phase = this.bobT * 0.5 + i * Math.PI
      arm.position.set(side * 0.315, -0.282 + Math.sin(phase) * 0.025 * (0.3 + speedK), -0.36 + Math.cos(phase) * 0.05 * speedK)
      arm.rotation.set(0.3, side * 0.27, side * -0.25)
      if (i === this.swingArm && swing >= 0 && swing < 1) {
        // 一爪：先往外扬，再横着扫过屏幕中间
        const s = Math.sin(swing * Math.PI)
        arm.position.x -= side * 0.24 * s
        arm.position.y += 0.21 * s
        arm.position.z -= 0.164 * s
        arm.rotation.y += side * 0.58 * s
        arm.rotation.x -= 0.28 * s
        arm.rotation.z += side * 0.39 * s
      }
    })
  }
}
