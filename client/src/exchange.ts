import {account, cost, esc, owns, type Item} from './account'
import { Showcase } from './showcase'
import type {LobbyInfo} from './types'
import { swatch } from './paint'
import { bladeNames } from './heroBlades'

export type Market = 'shop'|'draw'|'infected'
const $ = (id:string) => document.getElementById(id)!
const title = {shop:'补给商城 <small>SUPPLY</small>',draw:'永久秘藏 <small>COLLECTION</small>',infected:'角色档案 <small>OPERATORS</small>'}
const race = {human:'人类',zombie:'变异体',hero:'英雄'}
const categories = {weapon:'武器',skin:'武器涂装',role:'角色'}
const kind = (x:Item) => x.kind==='skin' || x.kind==='weapon'?x.kind:'role'
const humanTraits:Record<string,string> = {swat:'特勤小队 · 城区警戒',research:'温室小队 · 样本调查',rescue:'应急小队 · 灾区救援',scout:'巡查小队 · 前线勘探'}
export class Exchange {
  private section:Market = 'shop'
  private filter = ''
  private focus = ''
  private viewer?:Showcase
  private info!:LobbyInfo
  private groups:Record<string,string> = {}
  private target = ''
  private firstPerson=false
  private original=false
  private skinSource=$('skin-source') as HTMLSelectElement
  private weapon=''
  private prizeViewer?:Showcase
  private currency=$('shop-currency') as HTMLSelectElement
  private ownership=$('shop-owned') as HTMLSelectElement
  private order=$('shop-order') as HTMLSelectElement
  constructor(private login:()=>void,private panel:(id:string)=>void,private message:(s:string)=>void,
    private open:(section:Market,id?:string)=>void,private equip:(data:object)=>void,private chime:(id:string)=>void){
    this.skinSource.onchange=()=>{
      this.weapon=this.skinSource.value
      this.focus=''
      this.original=false
      this.render(true)
    }
    $('test-held').onclick=()=>{this.firstPerson=!this.firstPerson;this.render()}
    $('test-base').onclick=()=>{this.original=!this.original;this.render()}
    for(const el of [this.currency,this.ownership,this.order]){
      el.onchange=()=>{this.focus='';this.original=false;this.render(true)}
    }
    $('exchange').onclick = ev=>{
      const b = (ev.target as Element).closest('button')
      if (!b || b.disabled) return
      const d = b.dataset
      if(d.filter) {this.original=false;this.filter=d.filter; this.focus=''; this.render(true)}
      if(d.inspect) {this.original=false;this.focus=d.inspect; this.render()}
      if(d.offer) this.open(d.offer as Market,this.target)
      if(d.use) this.select()
      if(d.purchase) this.buy()
    }
  }
  show(section:Market,info:LobbyInfo,id?:string):void{
    if(id || this.section!==section){
      this.original=false;this.firstPerson=false
      this.currency.value=this.ownership.value=this.order.value=''
    }
    this.info = info
    const {pools,items} = info.economy
    if(id && items[id])this.weapon=items[id].weapon||id
    this.groups = section==='shop'?Object.fromEntries(Object.entries(categories).filter(([k])=>Object.values(items).some(x=>x.enabled&&x.shop&&kind(x)===k)))
      :section==='draw'?Object.fromEntries(Object.entries(pools).filter(([,p])=>p.enabled).map(([key,p])=>[key,p.name])):race
    if(id || this.section!==section || !Object.hasOwn(this.groups,this.filter)){
      this.filter = id && items[id] ? section==='shop'?kind(items[id]):section==='draw'?Object.keys(this.groups).find(k=>pools[k].weights[id]>0)||'':items[id].kind:''
      this.focus = id||''
    }
    if(!Object.hasOwn(this.groups,this.filter)) this.filter = Object.keys(this.groups)[0]||''
    this.section = section
    $('store-title').innerHTML = title[section]
    this.render(true)
  }
  private select():void {
    const p = account.profile
    if(!p) return this.login()
    const item = this.info.economy.items[this.focus]
    if(item.kind==='zombie') return this.equip({zclass:this.focus})
    if(item.kind==='human') return this.equip({human:this.focus})
    const wid = item.weapon||this.focus
    const slot = this.info.weapons.weapons[wid].slot
    const loadout = p.loadout.map(k=>this.info.weapons.weapons[k].slot===slot?wid:k)
    this.equip(item.kind==='skin'?{loadout,skins:{...p.skins,[wid]:this.focus}}:{loadout})
  }
  private buy():void {
    if(!account.profile) return this.login()
    const draw = this.section==='draw'
    const id = this.focus, pool=this.filter
    const {version,economy} = this.info
    const entry = draw?economy.pools[pool]:economy.items[id]
    const reader=account.profile
    const remaining=reader[entry.currency]-entry.price
    $('confirm-title').textContent = draw?'确认抽取':'确认购买'
    $('confirm-desc').textContent = entry.name+' · '+(draw?'从剩余物品中随机获得一件，永久持有，不重复。':'购买后永久入库。')+' 本次支付后余额为 '+cost({...entry,price:remaining})+'。'
    const submit = $('exchange-pay') as HTMLButtonElement
    submit.textContent = '支付 '+cost(entry)
    this.panel('confirm')
    submit.onclick = async ()=>{
      if(submit.disabled) return
      if(account.profile?.revision!==reader.revision || this.info.version!==version) return this.message('账户或商品信息已更新，请取消后重新确认')
      submit.disabled = true
      try{
        const response = await account.request(draw?'draw':'buy',draw?{pool,version}:{item:id,version})
        const prize = response?.prizes?.[0]
        if(prize){
          this.original=false
          this.focus=prize
          if(this.ownership.value==='no') this.ownership.value=''
          this.render(true)
          ;($('panel') as HTMLDialogElement).close()
          if(draw){
            const x=economy.items[prize]
            const modal=$('prize') as HTMLDialogElement
            modal.style.setProperty('--prize',swatch(prize))
            $('reward-pool').textContent=entry.name+'　✦　永久收藏'
            $('reward-name').textContent=(x.weapon?economy.items[x.weapon].name+' · ':'')+x.name
            $('reward-status').textContent=x.weapon&&!owns(account.profile,x.weapon)?'涂装已入库，获得武器本体后可装备':'已放入你的收藏'
            modal.showModal()
            this.prizeViewer??=new Showcase($('reward-model') as HTMLCanvasElement)
            this.prizeViewer.show(x.weapon||prize,x.weapon?prize:'',x.style,this.info)
            this.chime('prize')
          }else{
            this.message('永久获得 · '+economy.items[prize].name)
            this.chime('buy')
          }
          $('featured').animate([{opacity:.25,transform:'translateY(8px)'},{opacity:1,transform:'none'}],{duration:400})
        }
      } catch(e){ this.message((e as Error).message) }
      finally {submit.disabled=false}
    }
  }
  private render(scroll=false):void {
    const {items,pools} = this.info.economy
    const p = account.profile
    const draw = this.section==='draw', roles=this.section==='infected'
    const starterHero = (id:string) => !p && roles && items[id].kind === 'hero' && this.info.economy.starter.includes(id)
    const pool = pools[this.filter]
    const skins=!draw&&!roles&&this.filter==='skin'
    this.skinSource.hidden=!skins
    if(skins){
      const weapons=this.info.weapons.order.filter(w=>Object.values(items).some(x=>x.weapon===w&&x.shop&&x.enabled))
      if(!weapons.includes(this.weapon))this.weapon=weapons[0]||''
      this.skinSource.replaceChildren(...weapons.map(w=>new Option(items[w].name+' · 专属涂装',w,false,w===this.weapon)))
    }
    $('shop-filter').hidden=draw||roles
    const list = Object.keys(items).filter(k=>{
      const x=items[k]
      if(draw) return pool && pool.weights[k]>0 && x.enabled
      if(roles) return x.kind===this.filter
      if(skins&&x.weapon!==this.weapon)return false
      if(this.currency.value&&x.currency!==this.currency.value) return false
      if(this.ownership.value&&owns(p,k)!==(this.ownership.value==='yes')) return false
      return x.enabled&&x.shop&&kind(x)===this.filter
    }).sort((a,b)=>{
      if(draw) return pool.weights[a]-pool.weights[b]
      if(!roles&&this.order.value) return (items[a].price-items[b].price)*(this.order.value==='low'?1:-1)
      return items[a].order-items[b].order
    })
    const available = list.filter(k=>!owns(p,k))
    const total = draw ? available.reduce((sum,id)=>sum+pool.weights[id],0):0
    $('departments').innerHTML = Object.entries(this.groups).map(([k,v])=>`<button class="${this.filter===k?'on':''}" data-filter="${esc(k)}">${esc(v)}</button>`).join('')
    $('shop-note').textContent = draw?`剩余 ${available.length} / ${list.length} 件 · 当前概率随库存更新，已拥有的物品不再抽取。`
      :roles?'选择职业后下次入场生效。英雄在获得变身资格后选择，造型由服主指定。':'永久物品 · 在军械库切换涂装，完成对局赚取金币和点券。'
    const auto = roles && p ? this.filter==='human'?p.human:this.filter==='zombie'?p.zclass:'':''
    if (!list.includes(this.focus)) this.focus = auto && list.includes(auto)?auto:(draw?available[0]:null)||list[0]||''
    const caption = (k:string,x:Item)=> x.kind==='skin'?items[x.weapon!].name+' / 涂装':x.kind==='weapon'?(['yanlong','tianlong','leilong','chilong','longya'].includes(k)?'英雄级武器':'武器'):race[x.kind]+' · '+(x.style==='cute'?'可爱':'精致')
    const active = (k:string,x:Item) => p && (k===p.human || k===p.zclass || p.loadout.includes(k) || !!(x.weapon && p.skins[x.weapon]===k&&p.loadout.includes(x.weapon)))
    const holder = $('listing')
    const offset = holder.scrollTop
    holder.innerHTML = list.map(k=>{
      const x=items[k]
      const note = starterHero(k)?'初始英雄':owns(p,k)?active(k,x)?'已装备':'已拥有':draw?
        (pool.weights[k]*100/total<.01?'＜0.01%':Number((pool.weights[k]*100/total).toFixed(2))+'%'):roles?'待解锁':cost(x)
      const hue = swatch(k)
      return `<button data-inspect="${esc(k)}" class="${k===this.focus?'on':''}" style="--tone:${hue}">
          <span><small>${esc(caption(k,x))}</small><strong>${esc(x.name)}</strong></span><b>${note}</b></button>`
    }).join('')
    holder.scrollTop = offset
    if(scroll) holder.querySelector('.on')?.scrollIntoView({block:'nearest'})
    const id=this.focus,x=items[id]
    $('turntable').hidden=!x
    if (!x){ $('featured').textContent='暂无符合条件的物品'; return }
    if(!roles&&!draw&&x.kind==='weapon')this.weapon=id
    const held = (x.kind==='weapon'||x.kind==='skin') && this.firstPerson
    $('test-held').hidden=roles || kind(x)==='role'
    $('test-base').hidden=x.kind!=='skin'
    $('test-base').textContent=this.original?'查看涂装':'对比原版'
    $('test-held').textContent=held?'旋转展示':'第一人称'
    $('rotate-help').hidden=held
    $('turntable').classList.toggle('held',held)
    const isMine = owns(p,id)
    const dest = x.kind==='skin' && !p?.weapons.includes(x.weapon!) ? x.weapon! : id
    this.target = dest
    let action = ''
    const fee = draw ? pool : x
    const disabled = !!p && p[fee.currency]<fee.price
    const pay = `<button class="primary" data-purchase="1" ${disabled?'disabled':''}>${disabled?'余额不足':draw?'抽一次':'购买'} · ${cost(fee)}</button>`
    if(draw) action = total ? pay : '<button class="ghost" disabled>本期已集齐</button>'
    if(isMine && dest===id) action += x.kind==='hero'?'<button disabled class="ghost">变身时可选</button>'
      :`<button class="ghost" data-use="1" ${active(id,x)?'disabled':''}>${active(id,x)?'已装备':'使用'}</button>`
    else if(!draw) {
      if(starterHero(id) && !this.info.accountRequired) action='<button disabled class="ghost">变身时可选</button>'
      else if(!p) action='<button class="primary" data-use="1">登录后'+(starterHero(id)?'可用':'解锁')+'</button>'
      else if(dest===id && !roles) action=pay
      else if(items[dest].shop && items[dest].enabled) action=`<button class="primary" data-offer="shop">${dest===id?'前往商城':'先获得 '+esc(items[dest].name)}</button>`
      else if(Object.values(pools).some(v=>v.enabled&&v.weights[dest]>0)) action=`<button class="primary" data-offer="draw">前往秘藏 · ${esc(items[dest].name)}</button>`
      else action='<button class="ghost" disabled>暂未开放</button>'
    }
    const z = this.info.zombies.classes[id], h = this.info.rules.heroes.classes[id]
    const a = h?.ability || z?.ability
    const weapon = this.info.weapons.weapons[x.weapon||id]
    const desc = h?.blinkEvery && h.rangeMul
      ? `${bladeNames[id]} · 攻击距离 ${+(this.info.zombies.attack.range*h.rangeMul+h.reachBonus).toFixed(2)} 米 · 生命 ×${h.hpMul} · 刀伤 ×${h.meleeMul} · 移速 ×${h.speedMul}。每 ${h.blinkEvery} 次轻击沿移动方向瞬移 ${h.ability.distance} 米，空挥也计数，站定不移动。发动技能后 ${h.ability.duration} 秒内，轻击伤害 +${h.ability.bonus}%，每 ${h.ability.blinkEvery} 次轻击瞬移。重击不参与计数。`
      : z?`${z.desc}　生命 ${z.hp} · 速度 ${z.speed}`:h?`变身后自动装备${bladeNames[id]}　生命 ×${h.hpMul} · 刀伤 ×${h.meleeMul} · 移速 ×${h.speedMul} · 攻击距离 +${h.reachBonus} 米${h.ability.bonus?' · 过载期间刀伤再加 '+h.ability.bonus+'%':''}`:humanTraits[id]||
      (weapon?.desc||'')+(weapon?.bioBonus?`　生化加成 +${weapon.bioBonus}%`:'')
    $('featured').innerHTML = `<small>${esc(caption(id,x))}${isMine?'　/　已拥有':''}</small><h2>${esc(x.name)}</h2>
      <p>${esc(desc)}</p>${x.weapon && !owns(p,x.weapon)?'<p class="skill">需拥有'+esc(items[x.weapon].name)+'本体才能装备此涂装</p>':''}${a?`<p class="skill">${esc(a.name)} · 冷却 ${a.cooldown} 秒</p>`:''}
      <div class="offer-actions">${action}</div>`
    try {
      this.viewer ??= new Showcase($('exhibit') as HTMLCanvasElement)
      this.viewer.show(x.weapon||id,x.weapon&&!this.original?id:'',x.style,this.info,held)
    } catch { $('turntable').hidden = true }
  }
}
