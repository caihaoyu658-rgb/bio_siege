import { Vector3, type Camera } from 'three'
import type { Controller } from './controller'
import type { Actor } from './actors'
import type { MapData } from './types'

// 标注与场景的编号牌对应，颜色区分左右两翼。
const sectors: Record<string,[number,number,string,string][]> = {
  greenhouse:[[-16,-1,'A','#64fff6'],[16,-1,'B','#ffab47'],[0,3,'C','#9cff95']],
  tideport:[[-30,0,'A','#ff9865'],[30,0,'B','#4deaff'],[0,0,'C','#ffd75a']],
  cordon:[[-16,-1,'A','#64fff6'],[16,1,'B','#ff965c']],
  terminus:[[-7,-2,'1','#64fff6'],[7,2,'2','#ff965c']],
  silo:[[0,-13,'N','#64fff6'],[0,13,'S','#ff965c']],
  alpine:[[-17,0,'A','#ff9467'],[17,0,'B','#88caff']],
}

/** 北向固定，底图按实际碰撞盒烘焙一次。仅显示存活的同伴和最近一次集合指令。 */
export class Radar {
  private display = document.getElementById('radar') as HTMLCanvasElement
  private base = document.createElement('canvas')
  private pin = document.getElementById('marker')!
  private target = new Vector3()
  private screen = new Vector3()
  private until = 0
  private by = ''
  private next = 0
  private scale = 1
  private ox = 0
  private oz = 0
  private sites: MapData['sites']

  init(map: MapData): void {
    this.clear()
    const { min, max } = map.bounds
    const w = this.display.width = this.base.width = 384
    this.scale = (w - 18) / (max[0] - min[0])
    const h = this.display.height = this.base.height = Math.round((max[2] - min[2]) * this.scale + 18)
    this.ox = 9 - min[0] * this.scale
    this.oz = 9 - min[2] * this.scale
    const g = this.base.getContext('2d')!
    g.fillStyle = '#051015bc'
    g.fillRect(0, 0, w, h)
    g.fillStyle = '#8abaca24'
    for (let i = 0; i <= 8; i++) {
      g.fillRect(i * w / 8, 0, 1, h)
      g.fillRect(0, i * h / 8, w, 1)
    }
    g.translate(this.ox, this.oz)
    g.scale(this.scale, this.scale)
    for (const [x,y,z,r,t,b,,flag] of map.boxes) {
      if (flag !== 0 || t < 0.45 || y >= 6 || (b-z)*(r-x) > 0.55*(max[0]-min[0])*(max[2]-min[2])) continue
      g.fillStyle = y > 1.7 ? '#81aeb536' : t > 2.7 ? '#81979ebb' : '#65868e78'
      g.fillRect(x,z,r-x,b-z)
    }
    this.sites = map.sites
    const labels = map.sites ? Object.entries(map.sites).map(([id,[x,,z]]) =>
      [x,z,id,id==='A'?'#ffbb60':'#5effe8'] as const) : sectors[map.id]
    if (labels) {
      g.textAlign = 'center'
      g.textBaseline = 'middle'
      const size = map.sites ? 2 : map.id === 'tideport' ? 2.3 : 1.45
      g.font = `bold ${size*1.86}px Arial`
      for (const [x,z,code,color] of labels) {
        g.fillStyle = '#0a192e'
        g.fillRect(x-size,z-size,2*size,2*size)
        g.fillStyle = color
        g.fillText(code,x,z+0.1)
      }
    }
    document.getElementById('location')!.textContent = map.name
  }

  clear(): void {
    this.until = this.next = 0
    this.pin.hidden = true
  }

  mark(point: number[], now: number, by: string): void {
    this.target.fromArray(point)
    this.until = now + 8
    this.by = by
  }

  draw(now: number, me: Pick<Controller,'x'|'z'|'yaw'>, actors: Map<number, Actor>, team: number | string, camera: Camera, armed?: 'A'|'B'|''): void {
    if (this.until > now) {
      const p = this.screen.copy(this.target).project(camera)
      this.pin.hidden = p.z > 1 || p.z < -1 || Math.abs(p.x) > 1 || Math.abs(p.y) > 1
      if (!this.pin.hidden) {
        this.pin.style.left = (p.x + 1) * 50 + '%'
        this.pin.style.top = (1 - p.y) * 50 + '%'
        const label = this.by + '  ·  ' + Math.round(camera.position.distanceTo(this.target)) + ' m'
        if (this.pin.textContent !== label) this.pin.textContent = label
      }
    } else this.pin.hidden = true
    if (now < this.next) return
    this.next = now + 1 / 24
    const g = this.display.getContext('2d')!
    g.clearRect(0,0,this.base.width,this.base.height)
    g.drawImage(this.base,0,0)
    if (this.sites && armed) {
      const [x,,z] = this.sites[armed]
      g.beginPath()
      g.arc(this.ox+x*this.scale,this.oz+z*this.scale,24+5*Math.sin(now*6),0,Math.PI*2)
      g.strokeStyle='#ff5132'
      g.lineWidth=5
      g.stroke()
    }
    const dot = (x: number,z: number,r: number,color: string) => {
      g.beginPath()
      g.arc(this.ox + this.scale*x,this.oz + this.scale*z,r,0,2*Math.PI)
      g.fillStyle = color
      g.fill()
      g.lineWidth = 2
      g.strokeStyle = '#0b1b26'
      g.stroke()
    }
    for (const a of actors.values()) {
      if ((a.info.side || a.info.team) === team && a.alive && a !== me) {
        dot(a.x,a.z,a.info.bot ? 6 : 9,a.info.hero ? '#ffce52' : a.info.bot ? '#82dfff' : '#52ffbe')
      }
    }
    if (this.until > now) {
      dot(this.target.x,this.target.z,15+4*Math.sin(now*7),'#ffb52680')
      dot(this.target.x,this.target.z,8,'#ffc73e')
    }
    g.save()
    g.translate(this.ox+this.scale*me.x,this.oz+this.scale*me.z)
    g.rotate(-me.yaw)
    g.fillStyle='#ffffff35'
    g.beginPath()
    g.moveTo(0,0)
    g.arc(0,0,78,-2.4,-0.74)
    g.fill()
    g.fillStyle='#fff'
    g.strokeStyle='#112432'
    g.lineWidth=2
    g.beginPath()
    g.moveTo(0,-17)
    g.lineTo(-12,12)
    g.lineTo(0,7)
    g.lineTo(12,12)
    g.closePath()
    g.fill()
    g.stroke()
    g.restore()
  }
}
