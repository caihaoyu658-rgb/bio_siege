import * as T from 'three'
import type { Controller } from './controller'
import type { RoundMsg } from './types'

type Bomb = NonNullable<RoundMsg['bomb']>
export const outcome = {exploded:'装置已引爆', defused:'装置已拆除', timeout:'进攻超时', eliminated:'对方已全员出局', '':''}

export function objectiveHint(bomb: Bomb, red: boolean, me: Controller, myId: number, plantRadius: number): string {
  const {site, actor, sites, duration} = bomb
  if (actor===myId) return '保持按住 E · 松开或攻击将中断'
  if (site && red) return '掩护 '+site+' 点 · 阻止蓝队拆除'
  if (!site && !red) return '防守 A / B 点 · 阻止红队安放'
  const dist = (s:'A'|'B') => Math.hypot(me.x-sites[s][0],me.z-sites[s][2])
  const target = site || (dist('A')<dist('B')?'A':'B')
  const action = site?'拆除':'安放'
  if (actor) return '队友正在'+action+' · 掩护队友'
  if (dist(target)<=(site?2.5:plantRadius) && Math.abs(me.y-sites[target][1])<.55 && me.onGround)
    return `${target} 点 · 按住 E ${duration} 秒${action}`
  return site ? `前往 ${site} 点拆除 · ${Math.ceil(dist(site))} m`
    : `前往任一点安放　A  ${Math.ceil(dist('A'))} m　/　B  ${Math.ceil(dist('B'))} m`
}

/** 植入后在服务器指定的点位显示信标，倒计时以服务器时间为准。 */
export class Beacon {
  readonly group = new T.Group()
  private box = new T.BoxGeometry()
  private ring = new T.RingGeometry(.7,.74,48)
  private plate = new T.MeshStandardMaterial({color:0x233241, metalness:.58, roughness:.46})
  private trim = new T.MeshStandardMaterial({color:0xff982b})
  private led = new T.MeshBasicMaterial({color:0xff512c})

  constructor(scene:T.Scene) {
    const part = (x:number,y:number,z:number,w:number,h:number,d:number,mat:T.Material)=>{
      const m = new T.Mesh(this.box,mat)
      m.scale.set(w,h,d)
      m.position.set(x,y,z)
      this.group.add(m)
    }
    part(0,.15,0,.68,.28,.44,this.plate)
    part(0,.22,0,.69,.055,.45,this.led)
    for (const x of [-.24,.24]) part(x,.16,0,.065,.32,.48,this.trim)
    part(0,.31,0,.3,.072,.26,this.plate)
    for (const x of [-.08,0,.08]) part(x,.35,0,.04,.01,.14,this.led)
    part(.29,.46,.15,.022,.38,.022,this.plate)
    part(.29,.65,.15,.05,.065,.05,this.led)
    const pulse = new T.Mesh(this.ring,this.led)
    pulse.rotation.x = -Math.PI/2
    pulse.position.y=.045
    this.group.add(pulse)
    this.group.visible=false
    scene.add(this.group)
  }

  update(round:RoundMsg, left:number):void {
    const bomb = round.bomb
    this.group.visible = !!bomb?.site && round.state==='playing'
    if (!bomb?.site || !this.group.visible) return
    this.group.position.fromArray(bomb.sites[bomb.site])
    this.led.color.setHex((left*(left<6?2:1))%1>.6 ? 0xfff0a4 : 0xff2609)
  }

  dispose():void {
    this.group.removeFromParent()
    this.ring.dispose()
    this.box.dispose()
    this.plate.dispose()
    this.trim.dispose()
    this.led.dispose()
  }
}
