import type { Protection } from './protection'

export type Currency = 'coins'|'points'
type Price = {name:string; currency:Currency; price:number; enabled:boolean}
export type Item = Price & {
  kind:'weapon'|'skin'|'hero'|'zombie'|'human'; weapon?:string; order:number; shop:boolean; style?:'cute'|'fine'
}
export type Pool = Price & {weights:Record<string,number>}
export interface Economy {
  items:Record<string,Item>; pools:Record<string,Pool>; starter:string[]
}
export interface Profile extends Partial<Protection> {
  playerId:number; nickname:string; coins:number; points:number; revision:number
  weapons:string[]; loadout:string[]; skins:Record<string,string>; ownedSkins:string[]
  humans:string[]; human:string; zombies:string[]; zclass:string; heroes:string[]
}
interface Entry {
  id:string; kind:string; at:number; coins:number; points:number; details:{prizes?:string[];rank?:number}
}
type Receipt = {token?:string;profile:Profile;history:Entry[];version:number;prizes?:string[];rejoin?:number}
export const esc = (s:string) => s.replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]!))
export const cost = (price:Price) => price.price.toLocaleString()+(price.currency==='coins'?' 金币':' 点券')
const tokenKey = 'bioSiege.session'
export function owns(p:Profile|undefined,id:string):boolean {
  return !!p && [p.weapons,p.ownedSkins,p.zombies,p.heroes,p.humans].some(bag=>bag.includes(id))
}

class Account {
  token = ''
  profile?:Profile
  history:Entry[] = []
  busy = false
  changed = () => {}
  reservation = (_seconds:number) => {}
  constructor(){
    try { this.token = localStorage.getItem(tokenKey) || '' } catch { /* 可在此页面登录 */ }
  }
  private setToken(token:string):void {
    this.token = token
    try { if (token) localStorage.setItem(tokenKey,token); else localStorage.removeItem(tokenKey) } catch { /* 仅内存 */ }
    if (!token) {
      this.profile = undefined
      this.history = []
      this.changed()
    }
  }
  async request(path:'me'|'register'|'login'|'logout'|'equip'|'draw'|'buy',payload:object={}):Promise<Receipt|undefined>{
    const poll = path==='me'
    if (this.busy || (poll && !this.token)) {
      if (poll) return
      throw new Error('正在同步，请稍候')
    }
    if (!poll) this.busy = true
    const token = this.token
    const auth = path==='login' || path==='register'
    // 对局中领取奖励会递增存档版本。单字段职业偏好可独立更新，服务端仍校验角色所有权。
    const onlyClass=path==='equip'&&Object.keys(payload).length===1&&Object.hasOwn(payload,'zclass')
    const body = { ...payload, revision:onlyClass?undefined:this.profile?.revision,
      requestId: Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-') }
    const send = () => fetch(import.meta.env.BASE_URL+'api/'+path, {
      method:poll?'GET':'POST', signal:AbortSignal.timeout(7000), cache:'no-store',
      headers:{'Content-Type':'application/json',...(!auth && token?{Authorization:'Bearer '+token}:{})},
      body:poll?undefined:JSON.stringify(body)
    })
    try {
      let response:Response
      try { response = await send() } catch {
        if (path!=='buy' && path!=='draw') throw new Error('网络连接不稳定，请重试')
        // 超时后原编号重试，服务端可返回已结算的原结果。
        try { response = await send() } catch { throw new Error('未收到回执，请在账户记录中核对结果') }
      }
      if (token!==this.token) return
      const data = await response.json() as Receipt & {error?:string}
      if (!response.ok) {
        if (response.status===401 && !auth) this.setToken('')
        throw new Error(data.error || '操作失败，请重新确认')
      }
      if (path==='logout') { this.setToken(''); return }
      if (data.token) this.setToken(data.token)
      this.reservation(data.rejoin || 0)
      if (poll && (this.busy || (this.profile && this.profile.revision>=data.profile.revision))) return
      this.profile = data.profile
      this.history = data.history || []
      this.changed()
      return data
    } finally { if (!poll) this.busy = false }
  }
}
export const account = new Account()
