import './style.css'
import { builtInMaps } from './forge'
import {Sound} from './audio'
import './exchange.css'
import './armoryProtection.css'
import { armorSpecs, type Armor, type Protection } from './protection'
import {account,esc,owns} from './account'
import {Exchange,type Market} from './exchange'
import { Game, type Settings } from './game'
import { closeSeatPicker, createRoomLobby } from './roomLobby'
import { icon } from './icons'
import { opticName } from './optics'
import { Showcase } from './showcase'
import { downloadPerformance, lastSummary } from './performance'
import { LagReporter } from './lagReports'
import { infectionLineups, type Difficulty, type JoinOptions, type LobbyInfo, type Mode } from './types'

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T
const panel = $<HTMLDialogElement>('panel')
const nick = $<HTMLInputElement>('name')
const code = $<HTMLInputElement>('code')
const levels = { easy: '休闲', normal: '标准', hard: '困难' }
const slots = ['primary', 'secondary', 'melee'] as const
const labels = ['主武器','副武器','近战武器']
const pages = ['home','armory','exchange']
let activePage = 'home'
const lobbySound=new Sound()
const catalog = new Exchange(()=>openPanel('auth'),openPanel,toast,page,equip,id=>lobbySound.menu(id))
document.addEventListener('click',e=>{
  if(!(e.target instanceof Element)||!e.target.closest('button')||inGame)return
  lobbySound.resume()
  lobbySound.setVolume(settings.volume)
  lobbySound.menu('click')
},true)
const autofill = $<HTMLInputElement>('autofill')
const saveKey = 'bioSiege.v2'
type Preferences = Partial<Settings & Omit<JoinOptions,'action' | 'code'>>
function read(): Preferences {
  try { return JSON.parse(localStorage.getItem(saveKey) ?? localStorage.getItem('bioSiege.v1') ?? '{}') ?? {} }
  catch { return {} }
}

const saved = read()
const settings: Settings = {
  smooth:saved.smooth===true, toggleAim: saved.toggleAim === true,
  crouchKey: saved.crouchKey==='KeyX'||saved.crouchKey==='KeyV' ? saved.crouchKey : 'KeyC',
  sens: saved.sens ?? 1, volume: saved.volume ?? 0.6,
}
const lagReporter = new LagReporter(import.meta.env.BASE_URL+'api/performance', () => account.token, text => {
  for (const el of document.querySelectorAll('[data-lag-status]')) el.textContent = text
})
const reportToggles = document.querySelectorAll<HTMLInputElement>('[data-lag-toggle]')
const reportKey = 'bioSiege.reportLag'
let reportEnabled = true
try { reportEnabled = localStorage.getItem(reportKey) !== 'off' } catch { /* 仅在当前窗口保存 */ }
function setReporting(enabled: boolean) {
  reportEnabled = enabled
  for (const el of reportToggles) el.checked = enabled
  lagReporter.configure(enabled)
}
setReporting(reportEnabled)
for (const el of reportToggles) el.onchange = () => {
  setReporting(el.checked)
  try { localStorage.setItem(reportKey, el.checked ? 'on' : 'off') } catch { /* 仅在当前窗口保存 */ }
}
window.addEventListener('storage', e => {
  if (e.key === reportKey) setReporting(e.newValue !== 'off')
})
const mapRank = (id: string) => id === 'tideport' ? 2 : Number(builtInMaps.has(id))
let selected = saved.map ?? 'tideport'
let zclass = saved.zclass ?? ''
let mode: Mode = saved.mode === 'tdm' || saved.mode === 'coop' || saved.mode === 'defuse' ? saved.mode : 'infection'
let difficulty: Difficulty = saved.difficulty && Object.hasOwn(levels,saved.difficulty) ? saved.difficulty : 'normal'
let rounds = saved.rounds || 0
// 升级旧版的 5 人感染房偏好，切换模式时仍选中对应的最小人数档。
function roomSize(target: Mode, size: number): number {
  if (size === 5 || size === 6) return target === 'infection' ? 6 : 5
  return [8,12,16].includes(size) ? size : 8
}
let fill = roomSize(mode, saved.fill ?? 8)
let loadout = saved.loadout ?? []
// 本机访客与登录账号分别保存，退出账号时恢复访客的选择。
const guestProtection: Protection = {
  bioSuit: saved.bioSuit !== false,
  armor: typeof saved.armor === 'string' && Object.hasOwn(armorSpecs, saved.armor) ? saved.armor : 'none',
}
let slot = 0
let action: 'create' | 'solo' = 'solo'
let info: LobbyInfo | undefined
let inGame = false
let waiting = false
let online = false
let roomCode = ''
let resumption = 0
let game: Game | undefined
const renderRoom = createRoomLobby(command => game?.roomCommand(command))
const roomPreview = $<HTMLDialogElement>('room-preview')
const modeNames = { infection: '经典感染', coop: '合作守卫', tdm: '真人枪战', defuse: '爆破模式' }
let showcase: Showcase | undefined
let toastTimer = 0
let previousVolume = settings.volume || 0.6
let player = saved.name || '幸存者'
$('player-name').textContent = player

function save(): void {
  try {
    localStorage.setItem(saveKey, JSON.stringify({ name:player, map:selected, zclass, mode, difficulty, rounds, fill, loadout, ...guestProtection, ...settings }))
  } catch { /* 隐私模式下仍能在当前页游玩 */ }
}
function toast(text: string): void {
  if(panel.open) {
    $('panel-error').textContent=text
    $('panel-error').hidden=false
    return
  }
  clearTimeout(toastTimer)
  $('toast').hidden = false
  $('toast').textContent = text
  toastTimer = window.setTimeout(() => { $('toast').hidden = true }, 3500)
}
function toggle(selector: string, key: string, value: string): void {
  document.querySelectorAll<HTMLElement>(selector).forEach(b => {
    const on = b.dataset[key] === value
    b.classList.toggle('on', on)
    b.setAttribute('aria-pressed',String(on))
  })
}

function openPanel(id: string): void {
  $('panel-error').hidden=true
  if ((id==='identity' || id==='protection') && !account.profile && info?.accountRequired) id='auth'
  if (id==='auth') chooseAuth('login')
  if (id==='identity') showAccount()
  if (id==='protection') showProtection()
  if (id === 'maps' && !info) return
  if (id === 'settings') $('perf-summary').textContent = lastSummary()
  for (const s of panel.querySelectorAll('section')) s.hidden = s.id !== id
  panel.dataset.section = id
  if (!panel.open) panel.showModal()
  if (id==='auth') $('username').focus()
  if (id === 'identity') {
    nick.value = player
    nick.select()
  }
  if (id === 'enter') code.select()
}
function page(id: string,item?:string): void {
  if (id !== 'home' && !info) return
  activePage = id
  const market = ['shop','draw','infected'].includes(id)
  for (const p of pages) $(p).hidden = p !== (market?'exchange':id)
  if (market) catalog.show(id as Market,info!,item)
  $('lobby').classList.toggle('subpage',id !== 'home')
  toggle('[data-page]','page',id)
  if (id === 'armory') renderGear()

}
for (const el of document.querySelectorAll<HTMLElement>('[data-icon]')) el.innerHTML = icon(el.dataset.icon!)
for (let i = 0; i < 28; i++) {
  const spark = document.createElement('i')
  spark.style.cssText = `left:${Math.random()*100}%;animation-duration:${5+Math.random()*7}s;animation-delay:-${Math.random()*12}s`
  document.querySelector('.cinders')!.append(spark)
}

function showAccount():void {
  const p=account.profile
  $('identity-id').textContent=p?'ID '+p.playerId:''
  $('transactions').hidden=!p
  $('balance').textContent=p?p.coins.toLocaleString()+' 金币　 ·　'+p.points.toLocaleString()+' 点券':''
  const names:Record<string,string>={reward:'对局结算',buy:'购买',draw:'抽奖',register:'初始补给',admin:'服主调整',equip:'装备变更'}
  const signed = (v:number)=>v>0?'+'+v:String(v)
  $('ledger').innerHTML=account.history.filter(row=>row.kind!=='equip').slice(0,20).map(row=>{
    const prize=row.details.prizes?.map(k=>info?.economy.items[k]?.name||k).join('、')
    const note=prize|| (row.details.rank?'第 '+row.details.rank+' 名':'')
    return `<div><span>${names[row.kind]||'资产变更'}　${esc(note)}<small>${new Date(row.at*1000).toLocaleString()}</small></span><b>${signed(row.coins)} 金币　${signed(row.points)} 点券</b></div>`
  }).join('')||'<p>暂无交易记录</p>'
}
function offer(k:string):void{
  if(!info) return
  const x=info.economy.items[k]
  if(x.enabled&&x.shop) page('shop',k)
  else if(x.enabled&&Object.values(info.economy.pools).some(p=>p.enabled&&p.weights[k]>0)) page('draw',k)
  else toast('暂未开放获取')
}
function equip(data:object):Promise<void>{
  const section = panel.open && panel.dataset.section
  return account.request('equip',data).then(()=>{
    if((section==='identity' || section==='protection') && panel.dataset.section===section) panel.close()
    if(!inGame) toast('已保存 · 下次入场生效')
  }).catch(e=>toast(e.message))
}
let authMethod:'login'|'register'='login'
function chooseAuth(method:string):void{
  const reg=method==='register'
  authMethod=reg?'register':'login'
  toggle('[data-auth]','auth',authMethod)
  $('panel-error').hidden=true
  $('new-alias').hidden=!reg
  $('authenticate').textContent=reg?'创建账号并登录':'登录'
  $<HTMLInputElement>('password').autocomplete=reg?'new-password':'current-password'
  const starter=info?.economy.starter.filter(k=>info?.economy.items[k].kind==='weapon').map(k=>info?.economy.items[k].name).join('、')
  $('auth-help').textContent=reg?'新账号获得'+(starter||'初始装备')+'。请记住你的账号和密码。':'在同一台服务器登录，可接续角色和装备。'
}
$('credentials').onsubmit=async e=>{
  e.preventDefault()
  const value=(id:string)=>$<HTMLInputElement>(id).value
  const submit=$<HTMLButtonElement>('authenticate')
  submit.disabled=true
  try{
    await account.request(authMethod,{username:value('username').trim(),password:value('password'),nickname:value('alias').trim()})
    $<HTMLInputElement>('password').value=''
    panel.close()
    toast('已登录 · '+player+'  #'+account.profile?.playerId)
  }catch(err){toast((err as Error).message)}
  finally{submit.disabled=false}
}
$('logout').onclick=async()=>{
  try{await account.request('logout');panel.close();page('home');toast('已退出账号')}
  catch(e){toast((e as Error).message)}
}
account.changed=()=>{
  const p=account.profile
  if (!account.token) lagReporter.configure(reportEnabled)
  $('wallet').hidden=!p
  $('player-name').textContent=p?.nickname||(info?.accountRequired?'登录 / 注册':'幸存者')
  if(p){
    player=p.nickname
    loadout=p.loadout.slice()
    zclass=p.zclass
    $('coins').textContent=p.coins.toLocaleString()
    $('points').textContent=p.points.toLocaleString()
    $('nickname').title=player+' · ID '+p.playerId
  }else{
    $('nickname').title='玩家账户'
    $('rejoin').hidden=true
    player='幸存者'
    loadout=[]
    zclass=''
    if(info) loadLobby(info)
  }
  renderClasses()
  if(!inGame && info) page(activePage)
  if(panel.open && panel.dataset.section==='identity') showAccount()
}

function protection(): Protection {
  const { bioSuit = true, armor = 'none' } = account.profile ?? guestProtection
  return { bioSuit, armor }
}
function renderProtection(): void {
  const {bioSuit, armor} = protection()
  $('protection-summary').textContent = (bioSuit ? '防化服' : '无防化服') + ' · ' + armorSpecs[armor].name
}
function showProtection(): void {
  const {bioSuit, armor} = protection()
  $<HTMLInputElement>('bio-suit').checked = bioSuit
  $('armor-options').innerHTML = (['none', 'light', 'heavy'] as const).map(key => {
    const spec = armorSpecs[key]
    return `<label>
      <input type="radio" name="armor" value="${key}" ${armor===key?'checked':''}>
      <b>${esc(spec.name)}</b>
      <span>减伤 <strong>${spec.reduction}%</strong></span>
      <span>耐久 ${spec.points}</span>
      <span>${spec.speedPenalty ? '移速 −'+spec.speedPenalty+'%' : '移速不变'}</span>
    </label>`
  }).join('')
}
$<HTMLFormElement>('protection-form').onsubmit = async e => {
  e.preventDefault()
  const bioSuit = $<HTMLInputElement>('bio-suit').checked
  const armor = $('armor-options').querySelector<HTMLInputElement>('input:checked')!.value as Armor
  if (account.profile) {
    const submit = $<HTMLButtonElement>('save-protection')
    submit.disabled = true
    try { await equip({bioSuit, armor}) }
    finally { submit.disabled = false }
  } else if (info?.accountRequired) {
    openPanel('auth')
  } else {
    Object.assign(guestProtection, {bioSuit, armor})
    save()
    renderProtection()
    panel.close()
    toast('已保存 · 下次入场生效')
  }
}

function renderGear(): void {
  if (!info) return
  renderProtection()
  const { order, weapons } = info.weapons
  $('loadout').innerHTML = loadout.map((id,i) => `<button data-slot="${i}" class="${slot===i?'on':''}">
    <span>0${i+1}　${labels[i]}</span><b>${esc(weapons[id].name)}</b>${icon('check')}</button>`).join('')
  const current = loadout[slot]
  const {profile} = account
  const {items} = info.economy
  const locked = (k:string) => (profile || info!.accountRequired) && !owns(profile,k)
  $('guns').innerHTML = order.filter(id => weapons[id].slot === slots[slot]).map((id,i) =>
    `<button data-gun="${id}" class="${id===current?'on':''}"><small>${String(i+1).padStart(2,'0')}</small>${esc(items[id].name)}${locked(id)?'<small class="availability">'+(items[id].shop?'商城':'秘藏')+'</small>':id===current?icon('check'):''}</button>`).join('')
  const w = weapons[current]
  const {light,heavy} = info.rules.knife
  const stats = slot===2 ? [['变异轻击', w.heavyDamage!==undefined ? w.damage : light.damage],['变异重击',w.heavyDamage ?? heavy.damage],
    ['轻击距离', light.range+' m'],['重击距离',heavy.range+' m']] : [['基础伤害', w.damage + (w.pellets > 1 ? ' × '+w.pellets : '')],
    ...(w.bioBonus===undefined?[]:[['生化加成', '+'+w.bioBonus+'%']]), ['频率', w.rpm + ' / 分'],
    ['弹匣', w.mag],['换弹', w.reload+' s'], ...(opticName(current) && w.zoom>1 ? [[opticName(current),w.zoom+'×']] : [])]
  $('weapon-info').innerHTML = `<h2>${esc(w.name)}</h2><p>${esc(w.desc)}</p><div>${stats.map(([key,val]) =>
    `<span>${key}<b>${val}</b></span>`).join('')}</div>`
  try {
    showcase ??= new Showcase($<HTMLCanvasElement>('preview'))
    const skin = profile?.skins[current]||''
    const finishes = ['',...Object.keys(items).filter(k=>items[k].weapon===current)]
    $('finishes').innerHTML = finishes.map(k=>`<button data-finish="${esc(k)}" class="${skin===k?'on':''}">${k?esc(items[k].name):'原版'}${k&&locked(k)?' · 解锁':''}</button>`).join('')
    showcase.show(current,skin,'fine',info)
  } catch {
    $('model').textContent = '当前设备无法预览 3D 模型'
  }
}

function renderClasses(available=account.profile?.zombies): void {
  if (!info) return
  const list = info.zombies.order.map(id => ({ ...info!.zombies.classes[id], id }))
  $('pause-zclass').innerHTML = list.filter(z=>!available||available.includes(z.id)).map(z => `<button data-zc="${z.id}" class="${zclass===z.id?'on':''}">${esc(z.name)}</button>`).join('')
}

function renderMap(): void {
  if (!info) return
  const maps = info.maps
  const i = maps.findIndex(m => m.id === selected)
  const map = maps[i]
  $('map-title').textContent = map.name
  $('map-cover').dataset.mapid = map.id
  $('index').innerHTML = `<b>${String(i+1).padStart(2,'0')}</b> / ${String(maps.length).padStart(2,'0')}`
  $('progress').innerHTML = maps.map(m=>`<button data-map="${m.id}" aria-label="${esc(m.name)}"></button>`).join('')
  toggle('[data-map]','map',selected)
  renderPopulation()
}

function renderPopulation(): void {
  if (!info) return
  const m = info.maps.find(m=>m.id===selected)!
  $('gun-count').textContent = m.gunPlayers ? `${m.gunPlayers} 人在线` : '自动补位'
  $('public-status').textContent = m.players ? `${m.name} · 感染房 ${m.players} 人在线${m.state==='playing'?' · 对局进行中':''}` : '感染房暂无玩家 · 人机自动补位'
}

function selectMap(id: string): void {
  selected = id
  renderMap()
  save()
}

function cycle(step: number): void {
  if (!info) return
  const { maps } = info
  selectMap(maps[(maps.findIndex(m => m.id === selected)+step+maps.length)%maps.length].id)
}

function loadLobby(data: LobbyInfo): void {
  info = data
  const { heroes, bulletBonus, tdm, coop } = info.rules
  $('gun-rule').textContent = `同一地图公开匹配，也可开房邀请好友。自动分红蓝队，无友伤。每局 ${tdm.duration/60} 分钟，先得 ${tdm.scoreLimit} 分获胜，超时比分相同则平局。阵亡 ${tdm.respawn} 秒后重生，保护 ${tdm.spawnShield} 秒，开火解除。无感染、英雄或伤害叠加。`
  const example=heroes.tiers['8']
  $('hero-rule').textContent = `每小局按开局人数确定资格，例如 8 人局剩 ${example.trigger} 名人类时，按 H 打开变身选择，也可继续普通作战。右键短刀重击，${info.rules.knife.finish==='any'?'轻击或重击终结可淘汰变异体':info.rules.knife.finish==='heavy'?'重击终结可淘汰变异体':'本房间未开启刀杀淘汰'}。`
  $('hero-extra').textContent='按数字键确认英雄，变身时自动装备对应的英雄专属刀，本局无法切枪。刀伤不受枪械和累计增伤影响。按 E 使用专属技能。英雄承受伤害，生命归零后出局。英雄击杀的感染体本局无法复活，按空格切换观战队友。全部感染体出局，人类提前获胜。'+(heroes.infinite?'最后一名未变身的幸存者独自作战时拥有无限备弹。':'')
  $('coop-rule').textContent=`从人机对战或创建房间进入。抵挡 ${coop.waves} 波进攻，换波时恢复生命和弹药。全体真人倒下即失败。按 G 标记，最近的友方人机会赶去支援。`
  const match=info.rules.match
  if(!match.options.includes(rounds)) rounds=match.default
  $('setup-series').innerHTML=match.options.map(n=>`<button data-rounds="${n}">${n} 局</button>`).join('')
  if(fill>info.rules.maxPlayers || (!saved.fill && !online && !panel.open)) fill=roomSize(mode,info.rules.botFill)
  if(panel.open && panel.dataset.section==='setup') renderSetup()
  if(info.accountRequired&&!account.profile) {
    loadout=[]
    $('player-name').textContent='登录 / 注册'
  }
  const infectionBonus = bulletBonus.perInfection
    ? `经典感染中，每有一名队友被感染，存活人类再加 ${bulletBonus.perInfection}%。` : ''
  $('bonus-rule').textContent = `每击杀一个感染体，子弹增伤 +${bulletBonus.perKill}%。${infectionBonus}累计上限 +${bulletBonus.cap}%，换波和重生保留，下局清零。近战击杀也计入，刀伤不变。`+
    (bulletBonus.perInfection===undefined?'':'经典感染另加当前枪械的固定加成，数值可在军械库查看。')
  const { maps, zombies, weapons } = info
  if (!maps.some(m=>m.id===selected)) selected = maps[0].id
  if (!zombies.order.includes(zclass)) zclass = zombies.order[0]
  loadout = slots.map((key,i) => {
    const options = weapons.order.filter(w=>weapons.weapons[w].slot===key)
    return options.includes(loadout[i]) ? loadout[i] : options[0]
  })
  $('map-options').innerHTML = maps.map(m=>`<button data-map="${m.id}" data-mapid="${m.id}">
    <span class="landscape"><span class="sheet"></span></span><b>${esc(m.name)}${m.id==='tideport'?'<small>大型生化</small>':builtInMaps.has(m.id)?'<small>生化推荐</small>':''}</b><span>${esc(m.desc)}</span></button>`).join('')
  $('setup-maps').innerHTML = maps.map(m=>`<button data-map="${m.id}">${esc(m.name)}</button>`).join('')
  renderMap()
  renderClasses()
}
let fetching = false
async function refresh(): Promise<void> {
  if (fetching || inGame) return
  fetching = true
  try {
    const response = await fetch(import.meta.env.BASE_URL+'api/info', { signal:AbortSignal.timeout(6000) })
    if (!response.ok) throw new Error()
    const data = await response.json() as LobbyInfo
    if (inGame) return
    data.maps = data.maps.filter(m=>m.id!=='bastion').sort((a,b)=>mapRank(b.id)-mapRank(a.id))
    if (!info || !online || info.version!==data.version) {loadLobby(data);page(activePage)}
    else {
      info.maps = data.maps
      renderPopulation()
    }
    online = true
    if(account.token) {
      try{await account.request('me')}catch(e){ if(!account.token) toast((e as Error).message) }
    }
  } catch {
    online = false
    $('gun-count').textContent = '暂未连接'
    $('public-status').textContent = '正在重连，请检查游戏服务端'
  } finally {
    fetching = false
    $('status').textContent = online ? '服务器在线' : '连接中断'
    $('status').parentElement!.classList.toggle('offline',!online)
    $<HTMLButtonElement>('btn-play').disabled = !online
    $<HTMLButtonElement>('gunfight').disabled = !online
    $<HTMLButtonElement>('defuse').disabled = !online
  }
}

function setup(which: 'solo' | 'create'): void {
  if (!info || !online) return toast('请先连接游戏服务器')
  action = which
  if(info.accountRequired&&!account.profile) return openPanel('auth')
  $('setup-title').textContent = action === 'solo' ? '人机对战' : '创建房间'
  $('room-tip').hidden = action !== 'create'
  $('deploy').textContent = action === 'solo' ? '开始作战' : '创建并进入准备房'
  renderSetup()
  openPanel('setup')
}
function renderSetup(): void {
  toggle('[data-mode]','mode',mode)
  toggle('[data-level]','level',difficulty)
  const small = roomSize(mode,6)
  fill = roomSize(mode,fill)
  $('small-room').dataset.fill = String(small)
  $('small-room').textContent = small+' 人'
  document.querySelectorAll<HTMLElement>('[data-fill]').forEach(b=>b.hidden=Number(b.dataset.fill)>info!.rules.maxPlayers)
  toggle('[data-fill]','fill',String(fill))
  const coop=info!.rules.coop
  $('setup-maps').hidden = mode==='defuse'
  $('defuse-map').hidden = mode!=='defuse'
  $('mode-desc').textContent = mode==='defuse' ? $('defuse-rule').textContent : mode==='tdm' ? `空位可由人机补齐，自动分队，无友伤。先得 ${info!.rules.tdm.scoreLimit} 分获胜，阵亡 ${info!.rules.tdm.respawn} 秒后重生。` : mode==='coop' ? `抵挡 ${coop.waves} 波进攻，全体真人倒下即失败。最多 ${coop.maxHumans} 名玩家，守卫不足 ${coop.minDefenders} 人时由人机补位。` :
    (infectionLineups[fill] ? `${fill} 人局 · ${infectionLineups[fill]}。` : '开局随机选择母体。') +
    (action==='create' && !autofill.checked ? '未满员时按实际人数分配。' : '') + '防化服可挡一次爪击，失去防护后被抓即感染。守到时间结束获胜。'
  toggle('[data-rounds]','rounds',String(rounds))
  $('fill-settings').hidden = mode==='coop'
  $('fill-toggle').hidden = action==='solo' || mode==='coop'
  $('series-settings').hidden = mode!=='infection'
  $('difficulty-settings').hidden = action==='create' && mode!=='coop' && !autofill.checked
  save()
}

function syncSettings(): void {
  toggle('[data-render]','render',settings.smooth?'smooth':'full')
  toggle('[data-crouch]','crouch',settings.crouchKey)
  $('crouch-key').textContent = settings.crouchKey.slice(3)
  for (const option of document.querySelectorAll<HTMLButtonElement>('[data-aim]')) {
    const selected = option.dataset.aim === (settings.toggleAim ? 'toggle' : 'hold')
    option.classList.toggle('on', selected)
    option.setAttribute('aria-pressed', String(selected))
  }
  for (const suffix of ['', '-2']) {
    $<HTMLInputElement>('sens'+suffix).value = String(settings.sens)
    $('sens-val'+suffix).textContent = settings.sens.toFixed(2)
    $<HTMLInputElement>('vol'+suffix).value = String(settings.volume)
    $('vol-val'+suffix).textContent = Math.round(settings.volume*100)+'%'
  }
  lobbySound.setVolume(settings.volume)
  game?.sound.setVolume(settings.volume)
  $('mute').innerHTML = icon(settings.volume ? 'volume':'silent')
  $('mute').title = settings.volume ? '静音' : '开启声音'
  $('mute').setAttribute('aria-label',$('mute').title)
}
for (const [id,key] of [['sens','sens'],['vol','volume']] as const) {
  for (const suffix of ['', '-2']) {
    const el = $<HTMLInputElement>(id+suffix)
    el.oninput = () => {
      settings[key] = el.valueAsNumber
      syncSettings()
      save()
    }
  }
}
function toggleMute(): void {
  if (settings.volume) previousVolume = settings.volume
  settings.volume = settings.volume ? 0 : previousVolume
  syncSettings()
  save()
}
$('mute').onclick = toggleMute
// 独立窗口从一条历史记录开始，不在原标签里插入或回退历史。
$('play-window').hidden = new URL(location.href).searchParams.has('playWindow')
$('play-window').onclick = () => {
  const url = new URL(location.href)
  url.searchParams.set('playWindow', '1')
  window.open(url.href, '_blank', `popup,noopener,width=${screen.availWidth},height=${screen.availHeight}`)
}

$('fullscreen').onclick = async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen()
    else await document.documentElement.requestFullscreen()
  } catch { toast('当前浏览器不支持全屏') }
}
document.onfullscreenchange = () => { $('fullscreen').innerHTML = icon('expand') + (document.fullscreenElement?'退出全屏':'全屏') }

function showLobby(message = ''): void {
  closeSeatPicker()
  roomPreview.onclose = null
  roomPreview.close()
  inGame = waiting = false
  $('lobby').hidden = false
  for (const id of ['loading','pause','waiting']) $(id).hidden = true
  if (message) toast(message)
  if (account.profile && message.includes('断开')) account.reservation(25)
  void refresh()
}
function newGame(): Game {
  return new Game($<HTMLCanvasElement>('view'), settings, {
    lagReporter,
    onLoading(ratio, tip) {
      $('loading').hidden = false
      $('load-bar').style.width = Math.round(ratio*100)+'%'
      $('load-tip').textContent = tip
    },
    onPreview({room, map, state, real, total}, respond) {
      $('loading').hidden = true
      $('preview-location').textContent = map + ' · ' + modeNames[room.mode]
      $('preview-code').textContent = room.code
      const status = state === 'ended' ? '正在结算' : state === 'prep' ? '开局倒计时' : '战斗进行中'
      const team = room.mode === 'coop' ? '守卫' : '玩家'
      $('preview-size').textContent = status + ' · 真人' + team + ' ' + real + ' / ' + room.capacity +
        (room.mode === 'coop' ? '' : ' · 人机 ' + Math.max(0, total - real))
      roomPreview.returnValue = ''
      roomPreview.onclose = () => {
        roomPreview.onclose = null
        respond(roomPreview.returnValue === 'join')
      }
      roomPreview.showModal()
    },
    onRoomNotice: toast,
    onReady() {
      $('loading').hidden = true
      $('lobby').hidden = true
    },
    onGear(available,selected) {
      zclass=selected
      renderClasses(available)
    },
    onPause(paused) {
      $('pause').hidden = waiting || !paused
      if (paused) {
        $('perf-current').textContent = game?.performanceLog?.summary() ?? ''
        $('perf-toggle').textContent = $('perf').hidden ? '打开性能面板 · F3' : '收起性能面板 · F3'
      }
    },
    onRoom(room, staging, id, members, map, mapId) {
      roomCode = room.code
      $('invite').hidden = !roomCode
      $('invite').querySelector('strong')!.textContent = roomCode
      $('pause-classes').hidden = room.mode!=='infection'
      $('pause-title').textContent = map + ' · ' + modeNames[room.mode]
      if (staging) $('pause').hidden = true
      if (waiting && !staging) $('pause').hidden = !!game?.input.locked
      $('waiting').hidden = !staging
      waiting = staging
      if (waiting) renderRoom(room, id, members, map, mapId)
      else closeSeatPicker()
    },
    onExit:showLobby,
  })
}
async function play(kind: JoinOptions['action'], quickMode: Mode = 'infection',reconnect=false): Promise<void> {
  if (inGame || !info || !online) return
  if(info.accountRequired && !account.profile) return openPanel('auth')
  if(account.busy) return toast('正在保存装备')
  $('rejoin').hidden=true
  panel.close()
  inGame = true
  $('toast').hidden = true
  save()
  try {
    game ??= newGame()
    game.input.enterRoom()
    if (import.meta.env.DEV) Object.assign(window,{__game:game})
    game.availableKit=account.profile?.weapons
    game.sound.resume()
    if (kind==='quick' || kind==='solo') game.input.lock()
    const gameMode = kind==='quick'?quickMode:mode
    const capacity = roomSize(gameMode,fill)
    await game.start({ action:kind, code:code.value.trim().toUpperCase(), map:gameMode==='defuse'?'bastion':selected, name:player, zclass, loadout,
      mode:gameMode, capacity, fill:kind==='create'&&!autofill.checked?0:capacity, difficulty,
      ...(!account.profile && guestProtection), rounds, token:account.token || undefined, reconnect })
  } catch (err) {
    game?.stop()
    showLobby(!game ? '需要支持 WebGL 2 的浏览器，请开启硬件加速' : err instanceof Error ? err.message : '进入失败')
  }
}

async function copyCode(): Promise<void> {
  try {
    await navigator.clipboard.writeText(roomCode)
    toast('房间码已复制')
  } catch {
    const range = document.createRange()
    range.selectNodeContents(waiting ? $('room-code') : $('invite').querySelector('strong')!)
    const selection = window.getSelection()
    selection?.removeAllRanges()
    selection?.addRange(range)
    toast('已选中房间码，按 Ctrl + C 复制')
  }
}

document.addEventListener('click', e => {
  const b = (e.target as Element).closest('button')
  if (!b || b.disabled) return
  const d = b.dataset
  if (d.render) {
    settings.smooth=d.render==='smooth'
    game?.resize()
    syncSettings()
    save()
  }
  if (d.aim) {
    settings.toggleAim = d.aim === 'toggle'
    syncSettings()
    save()
  }
  if (d.crouch==='KeyC'||d.crouch==='KeyX'||d.crouch==='KeyV') {
    settings.crouchKey = d.crouch
    syncSettings()
    save()
  }
  if (d.page) page(d.page)
  if (d.open) openPanel(d.open)
  if (d.close !== undefined) panel.close()
  if (d.map) {
    selectMap(d.map)
    if (panel.dataset.section === 'maps') panel.close()
  }
  if (d.mode || d.fill || d.level || d.rounds) {
    if (d.rounds) rounds=Number(d.rounds)
    if (d.mode) mode = d.mode as Mode
    if (d.level) difficulty = d.level as Difficulty
    if (d.fill) fill = Number(d.fill)
    renderSetup()
  }
  if (d.slot || d.gun) {
    if (d.slot) slot = Number(d.slot)
    if (d.gun) {
      if(account.profile || info?.accountRequired){
        if(!owns(account.profile,d.gun)) return offer(d.gun)
        equip({loadout:loadout.map((id,i)=>i===slot?d.gun:id)})
        return
      }
      loadout[slot] = d.gun
    }
    save()
    renderGear()
  }
  if (d.finish!==undefined) {
    if(!account.profile) return openPanel('auth')
    if(d.finish && !owns(account.profile,d.finish)) return offer(d.finish)
    equip({skins:{...account.profile.skins,[loadout[slot]]:d.finish}})
  }
  if (d.auth) chooseAuth(d.auth)
  if (d.zc) {
    if (account.busy) return
    zclass = d.zc
    if (inGame) game?.setZClass(zclass)
    if (account.profile) equip({zclass})
    renderClasses()
    save()
  }
  if (d.copy !== undefined) void copyCode()
  if (d.leave !== undefined) {
    game?.stop()
    showLobby()
  }
})
document.addEventListener('keydown',e=>{
  if (e.code === 'KeyM' && game?.input.locked && !e.ctrlKey && !e.metaKey && !e.altKey) {
    e.preventDefault()
    if (!e.repeat) {
      toggleMute()
      toast(settings.volume ? '已恢复声音' : '已静音')
    }
  }
  if (e.code === 'F3' && game?.performanceLog) {
    e.preventDefault()
    if (!e.repeat) $('perf-toggle').click()
  }
  if (!inGame && !panel.open && e.key==='Escape') page('home')
})
$('perf-toggle').onclick = () => {
  game?.performanceLog?.toggle()
  $('perf-toggle').textContent = $('perf').hidden ? '打开性能面板 · F3' : '收起性能面板 · F3'
}
$('perf-save').onclick = () => {
  const data = game?.performanceLog?.json()
  if (!data || !downloadPerformance(data)) toast('请先进入对局并操作几秒')
}
$('perf-last').onclick = () => {
  if (!downloadPerformance()) toast('此浏览器还没有对局日志')
}
$('name-form').onsubmit = e => {
  e.preventDefault()
  if(account.profile){
    if(nick.value.trim()) equip({nickname:nick.value.trim()})
    return
  }
  player = nick.value.trim() || '幸存者'
  $('player-name').textContent = player
  save()
  panel.close()
}
$('join-form').onsubmit = e => {
  e.preventDefault()
  void play('join')
}
$('close').onclick = () => panel.close()
$('next').onclick = () => cycle(1)
$('prev').onclick = () => cycle(-1)
$('create').onclick = () => setup('create')
$('solo').onclick = () => setup('solo')
$('join').onclick = () => online ? openPanel('enter') : toast('请先连接游戏服务器')
$('deploy').onclick = () => void play(action)
$('gunfight').onclick = () => void play('quick','tdm')
$('defuse').onclick = () => void play('quick','defuse')
$('btn-play').onclick = () => void play('quick')
$('start').onclick = () => {
  game?.input.lock()
  game?.startRound()
}
$('btn-resume').onclick = () => {
  game?.sound.resume()
  game?.input.lock()
}
account.reservation=seconds=>{
  clearTimeout(resumption)
  $('rejoin').hidden=inGame||seconds<=0
  if(seconds>0 && !inGame) resumption=window.setTimeout(()=>{$('rejoin').hidden=true},Math.floor(seconds*1000))
}
autofill.onchange=renderSetup
$('rejoin').onclick=()=>void play('quick','infection',true)
syncSettings()
const preview = new URL(location.href).searchParams
if(preview.has('preview')){
  const canvas = document.createElement('canvas')
  canvas.id='asset-preview'
  document.body.replaceChildren(canvas)
  new Showcase(canvas).show(preview.get('preview')!,preview.get('skin')||'',preview.get('style')||'fine')
} else {
  void refresh()
  window.setInterval(() => { if (!document.hidden) void refresh() },5000)
}
