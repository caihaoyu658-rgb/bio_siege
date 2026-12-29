'use strict'
const $ = id => document.getElementById(id)
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const e = escapeHtml
const clone = value => JSON.parse(JSON.stringify(value))
const same = (a,b) => JSON.stringify(a) === JSON.stringify(b)
const get = (path, root = draft) => path.split('.').reduce((obj,k)=>obj?.[k], root)
const set = (path, value) => {const parts = path.split('.'), k = parts.pop(); get(parts.join('.'))[k] = value}
const localTime = t => new Date(t * 1000).toLocaleString('zh-CN',{hour12:false})
const fmt = n => Number(n.toFixed(3)).toLocaleString('zh-CN')
const primary = message => '<span class="badge">'+e(message)+'</span>'
const row = body => '<div class="group">'+body+'</div>'
const card = (name, body, desc='') => '<section><h3>'+e(name)+'</h3>'+(desc?'<p>'+e(desc)+'</p>':'')+body+'</section>'
const metric = values => '<div class="kpis">'+values.map(([label,n])=>'<div><small>'+e(label)+'</small><b>'+e(n)+'</b></div>').join('')+'</div>'
const table = (cols,rows) => '<div class="table"><table><thead><tr>'+cols.map(x=>'<th>'+e(x)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(cells=>'<tr>'+cells.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>'
const buttons = body => '<div class="buttons">'+body+'</div>'
const button = (id,title,main=false)=>'<button id="'+id+'" class="'+(main?'primary':'')+'">'+title+'</button>'
const opts = (items,v) => items.map(([key,name])=>'<option value="'+e(key)+'" '+(String(v)===String(key)?'selected':'')+'>'+e(name)+'</option>').join('')
const pick = (id,name,items,v) => '<label class="field">'+e(name)+'<select id="'+id+'">'+opts(items,v)+'</select></label>'
const field = (id,name,value,type='number')=>'<label class="field">'+e(name)+'<input type="'+type+'" id="'+id+'" value="'+e(value)+'"></label>'
const toggle = (id,name,on=false)=>'<label class="check"><input type="checkbox" id="'+id+'" '+(on?'checked':'')+'>'+e(name)+'</label>'
const details = (title,body)=>'<details><summary>'+e(title)+'</summary>'+body+'</details>'
const nameOf = id => (section==='players'?state.config:draft).economy.items[id]?.name ?? id
const itemList = ids => ids.map(k=>[k,nameOf(k)])
const listOf = kind => Object.keys(draft.economy.items).filter(k=>draft.economy.items[k].kind===kind)
const limitedWeapon = id => draft.weapons.weapons[id]?.legendary
const owned = p => ['weapons','ownedSkins','humans','heroes','zombies'].flatMap(k=>p[k])
const slotNames = {primary:'主武器',secondary:'副武器',melee:'近战'}
const kinds = {weapon:'武器',skin:'皮肤',human:'普通人',zombie:'感染体',hero:'英雄'}
const currencies = {coins:'金币',points:'点券'}
const modes = {infection:'经典感染',coop:'合作守卫',tdm:'团队枪战'}
const words = {
  reachBonus:'额外距离 · 米',
  extraWidth:'天龙 · 额外命中半径（米）',burstRadius:'龙爆半径（米）',burstDamage:'龙爆中心伤害',
  bioBonus:'生化攻击加成 · %',perInfection:'每感染一人 · 其余人类增伤 %',
  name:'名称',desc:'说明',model:'模型',auto:'自动攻击',rpm:'射速 · 次/分',damage:'基础伤害',headMul:'精准命中倍率',pellets:'单次弹丸数量',spread:'基础散布',spreadMove:'移动散布',spreadBloom:'连射扩散',spreadMax:'扩散上限',spreadRecovery:'恢复时间 · 秒',recoilPitch:'垂直偏移',recoilYaw:'水平偏移',mag:'弹匣容量',reserve:'备用弹量',reload:'换弹 · 秒',range:'有效距离 · 米',falloffStart:'衰减起点 · 米',falloffEnd:'衰减终点 · 米',falloffMin:'最低倍率',knockback:'击退强度',slow:'减速 · 秒',speedMul:'速度倍率',zoom:'开镜倍率',scope:'使用瞄准镜',hipSpread:'不开镜散布',
  hp:'生命上限',speed:'移速 · 米/秒',scale:'体型倍率',jumpMul:'跳跃倍率',kbResist:'受击退倍率',clawMul:'抓击倍率',cooldownMul:'攻击间隔倍率',tint:'外观色调',duration:'持续 · 秒',cooldown:'冷却 · 秒',forward:'前冲速度',up:'起跳速度',distance:'移动距离 · 米',minDistance:'最短距离 · 米',heroes:'影响英雄',aimRadius:'瞄准半径 · 米',alpha:'可见度',damageMul:'承伤倍率',knockbackMul:'受击退倍率',
  radius:'半径 · 米',height:'站高 · 米',crouchHeight:'蹲高 · 米',eye:'视点 · 米',crouchEye:'蹲姿视点 · 米',stepHeight:'跨阶高度 · 米',gravity:'重力加速度',jumpSpeed:'起跳速度',accelGround:'地面加速度',accelAir:'空中加速度',friction:'地面摩擦',crouchSpeedMul:'蹲姿速度倍率',bodyRadius:'身体半径',bodyTop:'身体高度',headRadius:'头部半径',headY:'头部高度',crouchDrop:'蹲下偏移',
  hpMul:'生命倍率',hpPerHuman:'每人额外生命',meleeMul:'近战倍率',bonus:'增伤 · %',shield:'护盾量',trigger:'人类人数门槛',slots:'变身名额',claw:'抓击基础伤害',infinite:'末人无限备弹',perKill:'每次增伤 · %',cap:'增伤上限 · %',delay:'未受伤 · 秒',perSecond:'每秒恢复',keepOnRespawn:'重生保留等级',allowMother:'母体参与成长',infects:'累计感染数',heal:'升级回血',motherPerPlayers:'双母体人数阈值',zombieRespawn:'重生 · 秒',
  arcCos:'攻击夹角余弦',feedback:'动作反馈强度',active:'命中时段 · 秒',windup:'前摇 · 秒',recovery:'收招 · 秒',tdmDamage:'团队枪战伤害',motherDamageMul:'母体伤害倍率',heightTolerance:'高度差 · 米',buffer:'预输入 · 秒',finish:'刀杀淘汰条件',
  tickRate:'逻辑帧率',snapshotRate:'网络快照频率',botFill:'默认人数',scoreLimit:'目标分数',prepTime:'准备 · 秒',roundTime:'战斗 · 秒',endTime:'局间 · 秒',respawn:'重生 · 秒',spawnShield:'重生保护 · 秒',maxHumans:'真人上限',minDefenders:'最低守卫人数',waves:'波数',easy:'休闲',normal:'标准',hard:'困难',lagCompMax:'最大延迟补偿 · 秒',interpDelay:'插值延迟 · 秒',
  reaction:'反应 · 秒',error:'瞄准误差',memory:'记忆 · 秒',coordination:'协作概率',skill:'技能倾向',damageStep:'有效伤害门槛',kill:'击杀得分',elimination:'淘汰额外分',infect:'感染得分',heroDamageStep:'对英雄伤害门槛',heroDamage:'对英雄伤害得分',heroKill:'击败英雄得分',survive:'生存得分',win:'获胜得分',minimumSeconds:'最低参与 · 秒',trainingMul:'训练奖励倍率',default:'默认局数',to:'截止名次',
  ...currencies,style:'外观版本',price:'价格',currency:'货币',shop:'可直接购买',enabled:'开放获取',order:'显示顺序'
}
const groups = [
  ['战斗规则', ['weapon','武器与刀'],['role','人物与外观'],['zombie','感染体'],['hero','英雄与生化'],['room','房间与人机']],
  ['资产与经济',['players','玩家管理'],['store','商城与背包'],['pool','抽奖池'],['rewards','积分与结算']],
  ['维护',['versions','版本与记录'],['performance','卡顿日志']]
]
const sections = Object.fromEntries(groups.flatMap(g=>g.slice(1)))
let state, draft, section='weapon', selected='rifle', choices=[], drawPage=0, messageTimer, searchTimer
let players=[], audit=[], currentUser, poolProfile, trialSeq=0
let playerPending=false, playerBusy=false
// SSH 转发沿用本机端口。云服发布包在 HTML 中标记所属环境，避免误恢复本地草稿。
const cloud = document.documentElement.dataset.cloud === 'tencent'
const draftKey = cloud ? 'bio-siege-editor-tencent-v1' : 'bio-siege-editor-v1'
// 浏览器草稿、旧文件和服务器发布记录都可能早于新增字段。
function upgradeDraft(config){
  if(config.rules.botFill===5)config.rules.botFill=6
  const heroes=config.rules.heroes.classes, economy=config.economy
  const ids=['leilong','chilong','longya']
  const defaults=state.defaults
  if(defaults.economy.pools.dragonkin && ids.every(id=>!config.weapons.weapons[id]) &&
      same(config.weapons.order,defaults.weapons.order.filter(id=>!ids.includes(id)))){
    config.weapons.order=clone(defaults.weapons.order)
    for(const id of ids)config.weapons.weapons[id]=clone(defaults.weapons.weapons[id])
    for(const [key,item] of Object.entries(defaults.economy.items)){
      if(ids.includes(item.weapon||key))economy.items[key]??=clone(item)
    }
    economy.pools.dragonkin??=clone(defaults.economy.pools.dragonkin)
  }
  if(state.defaults.rules.heroes.classes.falcon&&!Object.hasOwn(heroes,'falcon')&&!Object.hasOwn(economy.items,'falcon')){
    heroes.falcon=clone(state.defaults.rules.heroes.classes.falcon)
    economy.items.falcon=clone(state.defaults.economy.items.falcon)
    if(!economy.starter.includes('falcon'))economy.starter.push('falcon')
  }
  const bonus=config.rules.bulletBonus
  if(state.bounds.perInfection&&!Object.hasOwn(bonus,'perInfection')){
    bonus.perInfection=state.defaults.rules.bulletBonus.perInfection
  }
  if(state.bounds.bioBonus)for(const [id,weapon] of Object.entries(config.weapons.weapons)){
    if(weapon.slot!=='melee'&&!Object.hasOwn(weapon,'bioBonus')){
      weapon.bioBonus=state.defaults.weapons.weapons[id].bioBonus
    }
  }
  return config
}
const restartHint='当前服务端尚未加载生化加成。请等玩家离场后重启服务端，再刷新本页。'
function notice(message,bad=false) {
  clearTimeout(messageTimer)
  $('notice').hidden=false
  $('notice').textContent=message
  $('notice').classList.toggle('bad',bad)
  messageTimer=setTimeout(()=>$('notice').hidden=true,bad?12000:3500)
}
async function api(path,data,signal) {
  const response=await fetch('/api/'+path, data===undefined ? {cache:'no-store',signal} :
    {method:'POST',headers:{'Content-Type':'application/json','X-Bio-Editor':'local'},body:JSON.stringify(data)})
  const body=await response.json()
  if(!response.ok)throw Object.assign(Error(body.error||'请求未完成'),{status:response.status})
  return body
}
function guard(fn) {
  return async event=>{
    try { await fn(event) }catch(err){ notice(err.message,true) }
  }
}
function on(id,fn,type='click'){ if($(id))$(id).addEventListener(type,guard(fn)) }
function confirmBox(title,body,action,buttonText='确认'){
  $('dialogTitle').textContent=title
  $('dialogBody').innerHTML=body
  $('confirm').hidden=!action
  $('confirm').textContent=buttonText
  $('confirm').onclick=guard(async()=>{
    $('confirmDialog').close()
    if(action)await action()
  })
  $('confirmDialog').showModal()
}
function diff(a,b,path=''){
  if(same(a,b))return []
  if(a&&b&&typeof a==='object'&&typeof b==='object'){
    return [...new Set([...Object.keys(a),...Object.keys(b)])].flatMap(key=>diff(a[key],b[key],path?path+'.'+key:key))
  }
  return [[path,a,b]]
}
function compare(a,b){
  const changes=diff(a,b)
  return changes.length ? table(['字段','原值','新值'],changes.map(([k,x,y])=>[e(k),e(x??'—'),e(y??'—')])) : '<p>没有差异</p>'
}
function mark(){
  const editing=section==='players'
  $('ruleActions').hidden=editing||section==='performance'
  $('playerActions').hidden=!editing
  $('version').hidden=editing
  if(editing)return markPlayer()
  if(section==='performance'){
    $('dirty').textContent='卡顿日志 · 只读'
    $('publish').disabled=true
    return
  }
  const changes=diff(state.config,draft)
  $('dirty').textContent=changes.length?changes.length+' 项未发布':'规则已同步'
  $('publish').disabled=!changes.length
  $('discard').disabled=!changes.length
}
function input(path,label='',control=null){
  const v=get(path), base=get(path,state.defaults), k=path.split('.').at(-1)
  const name=label||words[k]||k
  const attr=' data-path="'+e(path)+'" title="'+e(path)+'" '
  const bounds=state.bounds[path]??state.bounds[k]
  let el
  if(!control){
    if(k==='style')control=[['fine','精致版'],['cute','可爱版']]
    if(k==='finish')control=[['any','任意刀杀'],['heavy','仅重击终结']]
    if(k==='currency')control=Object.entries(currencies)
    if(k==='botFill')control=[6,8,12,16].map(n=>[n,n===6?'6 人（枪战、爆破 5 人）':n+' 人'])
    if(k==='default')control=[1,3,5,7,9].map(n=>[n,n+' 局'])
    if(k==='model'){
      if(path.startsWith('weapons.'))return '<div class="field"><span>基础型号</span><small>'+e(v)+'</small></div>'
      const rows=Object.values(state.defaults.zombies.classes)
      control=[...new Set(rows.map(r=>r.model))].map(m=>[m,m])
    }
  }
  if(control)el='<select '+attr+'>'+opts(control,v)+'</select>'
  else if(typeof v==='boolean')el='<input type="checkbox" '+attr+(v?' checked':'')+'>'
  else if(typeof v==='number'){
    const limits=bounds?' min="'+bounds[0]+'" max="'+bounds[1]+'"':''
    el='<input type="number" required '+attr+limits+' step="'+(bounds?.[2]?1:'any')+'" value="'+v+'">'
  }else el='<input type="'+(k==='tint'?'color':'text')+'" '+attr+' value="'+e(v)+'">'
  const hint=typeof v==='number'?'默认 '+(base??'继承')+(bounds?' · '+bounds.slice(0,2).join('～'):''):''
  return '<label class="field '+(k==='desc'?'wide ':'')+(!same(v,get(path,state.config))?'changed':'')+'"><span>'+e(name)+'</span>'+el+'<small>'+e(hint)+'</small></label>'
}
function fields(path,include=null,exclude=[]){
  const obj=get(path)
  return row((include||Object.keys(obj)).filter(k=>!exclude.includes(k)&&obj[k]!==undefined&&
    typeof obj[k]!=='object'&&!['id','kind','weapon','slot','legendary','maxPlayers','maxHeroes','playersPerHero'].includes(k))
    .map(k=>input(path+'.'+k)).join(''))
}
function checklist(path, options) {
  const selected=get(path)
  return '<div class="checks">'+options.map(([k,n])=>'<label><input type="checkbox" data-set="'+path+'" value="'+e(k)+'" '+(selected.includes(k)?'checked':'')+'>'+e(n)+'</label>').join('')+'</div>'
}
function preview(id,skin=''){
  const params=new URLSearchParams({preview:id,style:draft.economy.items[id]?.style||'fine',skin})
  return '<iframe src="http://'+location.hostname+':'+state.gamePort+'/?'+e(params)+'" title="三维外观预览"></iframe>'
}
function listEntries(){
  const items=draft.economy.items
  switch(section){
    case 'weapon': return draft.weapons.order.map(k=>[k,draft.weapons.weapons[k].name,slotNames[draft.weapons.weapons[k].slot]])
    case 'role': return [['general','移动与碰撞'],...Object.keys(items).filter(k=>items[k].style).map(k=>[k,nameOf(k),kinds[items[k].kind]])]
    case 'zombie':return [['general','血量、抓击与母体'],['levels','感染等级'],...itemList(draft.zombies.order)]
    case 'hero':return [['tiers','人数档与名额'],['general','弹药与增伤'],...itemList(listOf('hero'))]
    case 'room':return [['game','公开房与计时'],['match','生化赛制'],['tdm','团队枪战'],['coop','合作守卫'],['bots','人机偏好'],['easy','休闲人机'],['normal','标准人机'],['hard','困难人机'],['maps','地图与导航']]
    case 'players':return players.map(p=>[String(p.playerId),p.nickname,'#'+p.playerId+' · '+p.username])
    case 'store':return [['starter','新号初始包'],...Object.keys(items).sort((a,b)=>items[a].order-items[b].order).map(k=>[k,nameOf(k),kinds[items[k].kind]+' · '+(items[k].shop&&items[k].enabled?'在售':'未上架')])]
    case 'pool':return Object.entries(draft.economy.pools).map(([k,v])=>[k,v.name,v.currency==='points'?'点券':'金币'])
    case 'rewards':return [['trial','个人积分与奖励试算'],['multiplayer','多人排名试算'],...Object.entries(modes).map(([id,m])=>['score-'+id,m+'积分']),...Object.keys(draft.rules.match.rewards).map(k=>[k,modes[k]||k+' 局制','奖励表'])]
    case 'versions':return [['backup','导入与导出'],['audit','资产调整记录'],...state.versions.map(v=>['v'+v.id,'版本 '+v.id,localTime(v.at)])]
  }
}
function sidebar(reset=false,keepPlayer=false){
  $('categories').innerHTML=groups.map(([title,...items])=>'<h4>'+title+'</h4>'+items.map(([k,text])=>
    '<button data-category="'+k+'" class="'+(section===k?'active':'')+'"><b>'+String(Object.keys(sections).indexOf(k)+1).padStart(2,'0')+'</b>'+text+'</button>').join('')).join('')
  $('module').textContent=sections[section]
  if(section==='performance'){
    $('search').placeholder='时间、地图、模式或原因'
    return
  }
  $('search').placeholder=section==='players'?'ID、昵称或登录名':'搜索名称或编号'
  const query=$('search').value.toLowerCase()
  choices=listEntries().filter(entry=>section==='players'||entry.join(' ').toLowerCase().includes(query))
  $('count').textContent=choices.length
  if(reset||(!keepPlayer&&!choices.some(([k])=>k===selected)))selected=choices[0]?.[0]
  $('list').innerHTML=choices.map(([k,n,h])=>'<button class="'+(k===selected?'active':'')+'" data-choice="'+e(k)+'"><span>'+e(n)+'<small>'+e(h||k)+'</small></span></button>').join('')||'<p>没有匹配条目</p>'
}
function updateName(path){
  const parts=path.split('.')
  const id=parts.at(-2)
  if(parts.at(-1)!=='name'||!draft.economy.items[id])return
  for(const root of ['weapons.weapons','zombies.classes','rules.heroes.classes','economy.items']){
    const target=get(root+'.'+id)
    if(target)target.name=get(path)
  }
}
function updateFields(event){
  const el=event.target, {path,set:group,starter}=el.dataset
  if(section==='players'){
    if(el.dataset.owned){
      const block=el.closest('details')
      const kind=draft.economy.items[el.dataset.owned].kind
      block.querySelector('summary').textContent=kinds[kind]+' · '+block.querySelectorAll(':checked').length
    }
    markPlayer()
    return
  }
  if(path){
    const before=get(path)
    const value=el.type==='checkbox'?el.checked:typeof before==='number'?Number(el.value):el.value
    if(el.type==='number'&&(!el.value||!Number.isFinite(value)))return
    set(path,value)
    updateName(path)
    el.closest('.field')?.classList.toggle('changed',!same(value,get(path,state.config)))
    if(path.endsWith('.style'))render()
    if(path.endsWith('.name')||path.endsWith('.shop')||path.endsWith('.enabled'))sidebar()
  }else if(group){
    const arr=get(group), k=group==='rules.match.options'?Number(el.value):el.value
    if(el.checked&&!arr.includes(k))arr.push(k)
    if(!el.checked)set(group,arr.filter(v=>v!==k))
    if(group==='rules.match.options')get(group).sort((a,b)=>a-b)
    if(group==='economy.starter'&&$('starterGear'))$('starterGear').innerHTML=starterGear()
  }else if(starter){
    const first=starterChoices(starter)[0], entries=draft.economy.starter
    const a=entries.indexOf(first), b=entries.indexOf(el.value)
    if(a<0||b<0)return
    entries[b]=first
    entries[a]=el.value
  }else return
  mark()
  calculate()
}
function split(content,side){return '<div class="columns"><div>'+content+'</div><div class="preview">'+side+'</div></div>'}
function intro(title,hint){
  return '<div class="title"><div><div class="eyebrow">'+e(section)+' / '+e(selected)+'</div><h1>'+e(title)+'</h1><p>'+e(hint)+'</p></div>'+primary(sections[section])+'</div>'
}


const stableKeys=['spread','spreadMove','spreadBloom','spreadMax','recoilPitch','recoilYaw','spreadRecovery','hipSpread']
function weaponPage(id) {
  const path='weapons.weapons.'+id
  const weapon=get(path), damage=draft.rules.tdm.damage
  const override=id in damage
  const knife=weapon.slot==='melee'
  let main=card(knife?'基础外观与移速':'基本参数',fields(path,knife?['name','desc','model','slow','speedMul']:['name','desc','model','mag','reserve','reload','damage','headMul','rpm','pellets','auto','knockback','slow','speedMul','scope','zoom']))
  if(id==='tianlong' && draft.rules.dragonBurst)main+=card('飞龙与龙爆',fields('rules.dragonBurst'),'只影响经典感染和合作守卫。龙爆不会重复伤害直击目标，随距离衰减，填 0 关闭。')
  if(knife && weapon.heavyDamage!==undefined){
    main+=card('普通人 · 感染与守卫',row(input(path+'.damage','轻击伤害')+input(path+'.heavyDamage','重击伤害')),
      '变身英雄后按专武计算。对人伤害、攻击节奏、距离和淘汰条件与'+nameOf('knife')+'共用。')
  }else if(knife){
    main+=card('淘汰与输入',fields('rules.knife'))
    for(const k of ['light','heavy'])main+=card(k==='light'?'轻击 · 左键':'重击 · 右键 / F',fields('rules.knife.'+k))
  }else{
    main+=card('经典感染 · 固定加成',state.bounds.bioBonus?row(input(path+'.bioBonus')):'<p class="danger">'+restartHint+'</p>',
      '仅当前这把枪生效，换枪立即切换。与击杀、感染加成相加。英雄仅可持刀，不使用枪械加成。填 0 可关闭。')
    main+=card('团队枪战',toggle('override','独立设置伤害',override)+(override?input('rules.tdm.damage.'+id,'覆盖值'):'<p>当前继承基础伤害</p>'))
    main+=card('稳定性','<label><input type="range" min="0" max="100" value="50" id="stability"></label><p id="stabilityText">中点为原始参数，向右更稳定。下方各项可以单独调整。</p>'+fields(path,stableKeys))
    main+=card('距离与衰减',fields(path,['range','falloffStart','falloffEnd','falloffMin']))
  }
  const side=card('装备预览',preview(id))+card('伤害试算',
    row(pick('target','目标',itemList(draft.zombies.order),'brute')+
    (knife?toggle('heavy','使用重击'):field('kills','本局击杀',0)+(state.bounds.perInfection?field('lostHumans','队友被感染人数',0):''))+
    toggle('skill','启用对方防御'))+'<div id="calc"></div>','按经典感染近距离单次命中试算，不计精准命中或英雄主动技能。')
  return split(main,side)
}

function ranksPage(id){
  if(id==='multiplayer'){
    return card('场次与名单',
      row(pick('mode','模式',Object.entries(modes),'infection')+pick('rounds','赛制',[1,3,5,7,9].map(k=>[k,k+' 局']),5)+
        field('completed','已打局数',4)+pick('participants','参赛人数',Array.from({length:16},(_,i)=>[i+1,(i+1)+' 人']),5)+toggle('training','训练折算'))+
      '<div id="roster">'+table(['编号','身份','整场积分','有效小局'],Array.from({length:16},(_,i)=>[
        '#'+(i+1),pick('bot-'+i,'',[[0,'真人'],[1,'人机']],i===0?1:0),
        field('score-'+i,'',[100,90,90,80,70][i]??Math.max(0,70-i*5)),field('played-'+i,'',i===2?2:4)]))+'</div>'+
      buttons(button('rankBoard','按分数排名并试算',true))+'<div id="result"></div>',
      '同分共享名次，后续名次顺延。人机占名次但不领钱。生化整场奖励按有效小局折算，合作与枪战每场计一局。')
  }
  if(id==='trial'){
    return card('个人排名试算',
      row(pick('mode','模式',Object.entries(modes),'infection')+pick('rounds','赛制',[1,3,5,7,9].map(k=>[k,k+' 局']),5)+
        field('completed','已打局数',4)+field('played','有效小局',2)+field('rank','名次（含人机）',2)+toggle('training','按训练折算'))+
      buttons(button('simulate','试算奖励',true))+'<div id="result"></div>','试算使用与真实发奖相同的服务端公式。人机参与排名但无收入。')+
      card('个人积分演算',row(field('humanHit','有效伤害',2400)+field('kills','击杀',1)+field('eliminated','淘汰',0)+field('infects','感染',1)+field('heroHit','对英雄伤害',0)+field('heroKill','击败英雄',0))+'<div id="calc"></div>','仅演算上述项目，伤害余数分别累计。')
  }
  if(id.startsWith('score-')){
    const path='rules.scoring.'+id.slice(6)
    return card('得分项目',row(Object.keys(get(path)).map(k=>input(path+'.'+k,k==='damage'?'伤害得分':'')).join('')),'门槛或分值填 0 可关闭对应得分。')
  }
  const path='rules.match.rewards.'+id
  return card('每个有效小局',fields(path,['coins','points']))+card('整场排名奖励',
    editableRows(path+'.ranks',['截止名次','金币','点券'],['to','coins','points']),
    '各行从前一段之后开始，最后一段要覆盖第 16 名。迟加入按有效参与比例折算。')
}
function editableRows(path,labels,keys){
  const arr=get(path)
  return table([...labels,''],arr.map((v,i)=>[...keys.map(k=>input(path+'.'+i+'.'+k)),
    '<button data-remove="'+path+'" data-i="'+i+'" '+(arr.length===1?'disabled':'')+'>移除</button>']))+
    buttons('<button data-add="'+path+'" '+(arr.length>=16?'disabled':'')+'>添加一行</button>')
}
function starterChoices(group){
  return draft.economy.starter.filter(id=>(draft.weapons.weapons[id]?.slot??draft.economy.items[id].kind)===group)
}
function starterGear(){
  return row(Object.entries({...slotNames,human:kinds.human,zombie:kinds.zombie}).map(([key,name])=>{
    const ids=starterChoices(key)
    return '<label class="field">'+name+'<select data-starter="'+key+'">'+
      (ids.length?opts(itemList(ids),ids[0]):'<option>请先勾选物品</option>')+'</select></label>'
  }).join(''))
}
function lookup(){
  return row(field('lookup','指定玩家 ID（留空按新账号）','', 'text'))+buttons(button('loadLookup','加载玩家'))
}
function heroSkills(id){
  const base='rules.heroes.classes.'+id, skill=base+'.ability'
  if(id!=='falcon')return card('主动技能',fields(skill),id==='overdrive'?'技能期间轻击和重击均享受增伤。':'')
  return card('短刀与瞬移',row(
    input(base+'.rangeMul','攻击距离倍率')+
    input(base+'.blinkEvery','常态每几次轻击瞬移')+
    input(skill+'.distance','每次瞬移 · 米')
  )+'<div id="falconCalc"></div>',
    '轻重击距离均为基础抓击距离乘以倍率，再加额外距离。轻击挥空也计数，达到次数时沿当前移动方向瞬移。站定时不移动。')+
    card('主动技能 · E',row(input(skill+'.name')+input(skill+'.bonus','轻击增伤 · %')+
      input(skill+'.blinkEvery','技能中每几次轻击瞬移')+input(skill+'.duration')+input(skill+'.cooldown')),
      '技能开启和结束时重新计数。重击不计次数，也不享受技能增伤。')
}
function pageBody(id){
  const r=draft.rules, item=draft.economy.items[id], p='economy.items.'+id
  switch(section){
    case 'weapon':return weaponPage(id)
    case 'role':
      if(id==='general')return card('基础生命',fields('rules.human'))+card('移动与碰撞',fields('rules.player'),'调整尺寸和跳跃后，在「房间与人机 → 地图与导航」检查可达性。')+card('命中区域',fields('rules.hitbox'))
      return split(card(kinds[item.kind]+' · 角色外观',fields(p,['name','style']),'同一角色的两种版本共用命中与碰撞规则。玩家只能选择已解锁的角色。')+
        card('获取方式',fields(p,['shop','enabled','currency','price'])+checklist('economy.starter',[[id,'注册时赠送']])),card('外观预览',preview(id)))
    case 'zombie':
      if(id==='general')return card('感染体血量 · 全职业',table(['感染体','基础生命上限'],draft.zombies.order.map(k=>[e(draft.zombies.classes[k].name),input('zombies.classes.'+k+'.hp')])),'发布后新对局生效。母体倍率在下方调整，合作守卫另受难度倍率影响。')+card('基础抓击',fields('zombies.attack'))+card('母体',fields('zombies.mother'))+card('脱战恢复',fields('rules.zombieRegen'))
      if(id==='levels')return card('升级规则',fields('rules.zombieLevels'))+card('感染成长表',editableRows('rules.zombieLevels.steps',['累计感染数','累计生命上限加成','当次回血'],['infects','bonus','heal']),'从 0 次感染起，每行对应一级。普通重生与助攻不触发升级。')
      return split(card('职业参数',fields('zombies.classes.'+id),'右侧预览使用当前已发布的骨架。更换基础骨架可能影响装饰和攻击姿势，建议保留原值。')+card('技能',fields('zombies.classes.'+id+'.ability'),'技能倍率 0.5 代表原值的一半，1.2 代表提升 20%。'),
        card('外观预览',preview(id))+card('属性试算',row(field('level','等级',1)+field('players','开局总人数',draft.rules.botFill)+toggle('mother','成为母体')+toggle('skill','技能开启'))+'<div id="calc"></div>',
          '经典感染的 6 人和 8 人局按开局总人数加血，其他人数按初始人类数加血。本局复活保留母体身份和开局加成。'))
    case 'hero':
      if(id==='tiers')return card('每局按开局人数锁定',
        table(['开局人数','人数门槛','名额','基础生命','抓击伤害'],Object.keys(r.heroes.tiers).map(n=>[n+' 人',...['trigger','slots','hp','claw'].map(k=>input('rules.heroes.tiers.'+n+'.'+k))])),
        '剩余人类数小于等于门槛时可主动变身，名额为 0 表示关闭。')
      if(id==='general')return card('弹药规则',fields('rules.heroes'))+
        card('累计增伤',fields('rules.bulletBonus')+(state.bounds.perInfection?'':'<p class="danger">'+restartHint+'</p>'),
          '经典感染中，队友被感染后，其余存活人类获得枪械增伤。短刀不享受累计增伤。与个人击杀共用上限，每小局清零。设为 0 可关闭对应来源。')
      return split(card('英雄属性',fields('rules.heroes.classes.'+id,['name','hpMul','meleeMul','speedMul','reachBonus']), '变身后自动装备对应的英雄专属刀。轻击和重击伤害均乘以近战倍率，不叠加个人或枪械增伤。')+heroSkills(id)+
        card('获取方式',fields(p,['shop','enabled','currency','price'])+checklist('economy.starter',[[id,'注册时赠送']])),
        card('英雄预览',preview(id))+card('生命演算','<div id="calc"></div>','承受普通基础抓击，不计临时护盾。'))
    case 'room':
      if(id==='game')return card('公开房与时间',fields('rules',['botFill','motherPerPlayers','prepTime','roundTime','endTime','zombieRespawn']),
        '经典感染按准备结束时的实际人数分配。6 人局固定 1 名母体和 1 名普通感染体，8 人局固定 1 名母体和 2 名普通感染体。其他人数超过阈值时出现双母体。')+
        card('网络同步',fields('rules',['snapshotRate','lagCompMax','interpDelay']),'服务器逻辑频率由启动配置决定。')
      if(id==='match')return card('可选赛制',fields('rules.match')+checklist('rules.match.options',[1,3,5,7,9].map(n=>[n,n+' 局 '+Math.ceil(n/2)+' 胜'])))
      if(id==='tdm')return card('团队枪战',fields('rules.tdm'),'武器的团队枪战伤害覆盖值在「武器与刀」里设置。')
      if(id==='coop')return card('合作守卫',fields('rules.coop'))+card('敌方生命倍率',fields('rules.coop.hpScale'))
      if(id==='bots')return card('人机可选装备',checklist('rules.bots.weapons',itemList(draft.weapons.order)),'每个槽位至少保留一件装备。')+card('人机可选职业',checklist('rules.bots.classes',itemList(draft.zombies.order)))
      if(id==='maps')return card('地图可达性',buttons(button('navigation','检查全部地图',true))+'<div id="result"></div>','按草稿中的移动参数生成导航，检查第一个人类出生点可到达的节点、双方出生点和守点。检查不会影响当前对局。')
      return card('决策参数',fields('rules.bots.'+id))
    case 'rewards':return ranksPage(id)
    case 'store':
      if(id==='starter')return card('初始余额',fields('economy',['coins','points']),'调整只影响新注册的账号。')+
        card('初始出战搭配','<div id="starterGear">'+starterGear()+'</div>','在下面的清单勾选赠品后，就能从中选择新玩家默认使用的三槽装备和两种角色。')+
        Object.entries(kinds).map(([k,n])=>card(n,checklist('economy.starter',itemList(listOf(k).filter(i=>!limitedWeapon(i)))))).join('')
      return split(card('商品属性',fields(p,['name','order','price','currency','enabled',...(limitedWeapon(id)?[]:['shop'])]),
        '关闭获取后不能购买或抽中，已拥有的物品仍可装备。'+(item.weapon?'需要先拥有 '+nameOf(item.weapon)+' 才能直接购买。':'')+
        (limitedWeapon(id)?'该英雄武器为抽奖限定。':''))+
        card('购买与使用资格',lookup()+'<div id="calc"></div>')+card('所在奖池','<p>'+e(Object.values(draft.economy.pools).filter(v=>v.weights[id]>0).map(v=>v.name).join('、')||'不参与抽奖')+'</p>'),
        card('商品预览',preview(item.weapon||id,item.weapon?id:'')))
    case 'pool':{
      const pool=draft.economy.pools[id], path='economy.pools.'+id
      return card('抽取消耗',fields(path),'按当前背包去重。停用物品或权重为 0 时不参与抽取。单抽皮肤不附带本体。')+
        card('概率与模拟',lookup()+buttons(button('trialDraw','模拟 10,000 次首抽',true))+'<div id="calc"></div><div id="result"></div>',
          '每次模拟都从同一份背包开始，试算不会写入任何资产。')+
        card('奖品权重',table(['物品','权重','实际概率',''],Object.keys(pool.weights).map(k=>[e(nameOf(k)),input(path+'.weights.'+k,'权重'),'<div id="prob-'+k+'"></div>','<button data-drop="'+k+'">移出</button>']))+
          buttons(pick('poolItem','添加奖品',itemList(Object.keys(draft.economy.items).filter(k=>!(k in pool.weights))))+button('addItem','加入奖池')))
    }
    case 'versions':
      if(id==='backup')return card('规则快照',buttons(button('export','导出当前草稿',true)+button('selectFile','从文件载入草稿')),'导入先校验并替换当前草稿，确认发布后才会生效。不会影响账号余额、背包或交易记录。')+
        card('资产恢复','<p>从「玩家管理」的历史调整中可将某笔修改之前的资产载入表单。提交前请注意之后的正常交易。完整服档请在停服后备份数据库文件。</p>')
      if(id==='audit')return card('近期人工调整',table(['时间','玩家','金币变动','点券变动','备注'],audit.map(a=>[localTime(a.at),'#'+a.playerId,a.coins,a.points,e(a.details.note)])))
      return card('已发布版本','<div id="versionDiff"></div>')
  }
}
function calculate(){
  const calc=$('calc'), id=selected
  if(!calc)return
  const n=(key,lo=0,hi=1000000)=>Math.max(lo,Math.min(Number($(key)?.value)||0,hi))
  const check=key=>$(key)?.checked
  const r=draft.rules
  if(section==='weapon'){
    const w=draft.weapons.weapons[id], knife=w.slot==='melee', t=r.tdm.damage[id]
    const z=draft.zombies.classes[$('target').value]
    const fixed=w.bioBonus??0
    const bonus=knife?0:Math.min(Math.trunc(n('kills'))*r.bulletBonus.perKill+
      Math.trunc(n('lostHumans'))*(r.bulletBonus.perInfection??0),r.bulletBonus.cap)
    const skill=check('skill')?z.ability:{}
    const attack=knife?r.knife[check('heavy')?'heavy':'light']:w
    const base=knife&&w.heavyDamage!==undefined?(check('heavy')?w.heavyDamage:w.damage):attack.damage
    const multiplier=knife?1:1+(bonus+fixed)/100
    calc.innerHTML=metric([['基础值',base],['团队枪战',knife?attack.tdmDamage:t??w.damage],
      ...(knife?[]:[['本枪固定加成','+'+fixed+'%']]),
      [knife?'近战倍率':'累计增伤',knife?multiplier:bonus+'%'],['目标承伤倍率',skill.damageMul??1],
      ['实际伤害',fmt(base*multiplier*(skill.damageMul??1))],['实际击退',fmt(attack.knockback*z.kbResist*(skill.knockbackMul??1))]])
  }else if(section==='zombie'){
    const z=draft.zombies.classes[id], a=check('skill')?z.ability:{}, levels=r.zombieLevels.steps
    const m=check('mother'), cfg=draft.zombies.mother, level=Math.floor(n('level',1,levels.length))
    const players=Math.floor(n('players',2,16))
    const hpCount=[6,8].includes(players)?players:players-(players>Math.max(2,r.motherPerPlayers)?2:1)
    const hp=m?z.hp*cfg.hpMul+cfg.hpPerHuman*hpCount:z.hp
    calc.innerHTML=metric([['生命上限',fmt(hp+levels[level-1].bonus)],['移动速度',fmt(z.speed*(m?cfg.speedMul:1)*(a.speedMul||1))],
      ['100 伤害后扣血',fmt(100*(a.damageMul??1))],['6 单位击退后',fmt(6*z.kbResist*(a.knockbackMul??1))]])
  }else if(section==='hero'){
    const spec=r.heroes.classes[id]
    if(id==='falcon'){
      const light=r.knife.light.damage*spec.meleeMul
      $('falconCalc').innerHTML=metric([
        ['轻重击距离 · 米',fmt(draft.zombies.attack.range*spec.rangeMul+(spec.reachBonus??0))],
        ['重击伤害',fmt(r.knife.heavy.damage*spec.meleeMul)],
        ['常态轻击伤害',fmt(light)],['技能中轻击伤害',fmt(light*(1+spec.ability.bonus/100))]
      ])
    }
    calc.innerHTML=table(['人数','生命','出局抓击数'],Object.entries(r.heroes.tiers).filter(([,t])=>t.slots>0).map(([num,t])=>{
      const hp=Math.round(t.hp*spec.hpMul);return [num,hp,Math.ceil(hp/t.claw)]
    }))
  }else if(section==='rewards'){
    const mode=$('mode').value, cfg=r.scoring[mode], score=(key,num)=>num*(cfg[key]||0)
    const hit=cfg.damageStep?score('damage',Math.floor(n('humanHit')/cfg.damageStep)):0
    const hero=cfg.heroDamageStep?score('heroDamage',Math.floor(n('heroHit')/cfg.heroDamageStep)):0
    const kills=score('kill',n('kills'))+score('elimination',n('eliminated'))
    const infect=score('infect',n('infects'))+score('heroKill',n('heroKill'))
    calc.innerHTML=metric([['有效伤害得分',hit+hero],['击杀和淘汰',kills],['感染和击败英雄',infect],['累计积分',hit+hero+kills+infect]])
  }else if(section==='store'){
    const c=draft.economy,a=c.items[id]
    const bag=poolProfile?owned(poolProfile):c.starter
    const wallet=poolProfile||c, balance=wallet[a.currency]
    const missing=a.weapon&&!bag.includes(a.weapon)
    const msg=bag.includes(id)?(missing?'已拥有，取得 '+nameOf(a.weapon)+' 后可装备':'已拥有，可使用'):
      !a.enabled?'已停用':!a.shop?'未开放直购':missing?'缺少本体 '+nameOf(a.weapon):
      balance<a.price?'还差 '+(a.price-balance)+' '+currencies[a.currency]:'可直接购买，购买后剩余 '+(balance-a.price)+' '+currencies[a.currency]
    const who=poolProfile?'#'+poolProfile.playerId+' '+poolProfile.nickname:'新账号'
    calc.innerHTML=metric([['金币',wallet.coins],['点券',wallet.points]])+'<p>'+e(who+' · '+msg)+'</p>'
  }else if(section==='pool'){
    const table=poolOdds(), who=poolProfile?'#'+poolProfile.playerId+' '+poolProfile.nickname:'新账号'
    calc.innerHTML=metric([['初始权重合计',table.base],['剩余奖品',table.entries.length]])+'<p>'+e(who)+' · '+(table.sum?'剩余权重 '+table.sum:'无可抽奖品')+'</p>'
    $('trialDraw').disabled=!table.sum
    for(const [k,v] of Object.entries(draft.economy.pools[id].weights)){
      const ratio=table.entries.some(([key])=>key===k)?v/table.sum*100:0
      $('prob-'+k).innerHTML=fmt(ratio)+'%<div class="bar"><div style="width:'+ratio+'%"></div></div>'
    }
  }
}
function poolOdds(){
  const eco=draft.economy, pool=eco.pools[selected], excluded=poolProfile?owned(poolProfile):eco.starter
  const active=Object.entries(pool.weights).filter(([k,w])=>w>0&&eco.items[k].enabled&&pool.enabled)
  const entries=active.filter(([k])=>!excluded.includes(k))
  const sum=rows=>rows.reduce((s,[,v])=>s+v,0)
  return {entries,sum:sum(entries),base:sum(active)}
}


const historyLabels={register:'注册',reward:'发奖',buy:'购买',draw:'抽奖',admin:'后台调整',equip:'更换搭配'}
function playerForm(player,before){
  const inv=owned(player)
  const skinOptions=player.weapons.map(w=>{
    const options=player.ownedSkins.filter(k=>draft.economy.items[k].weapon===w)
    return options.length?pick('skin-'+w,nameOf(w),[['','原皮'],...itemList(options)],player.skins[w]||''):''
  }).join('')
  const gear=Object.entries(slotNames).map(([slot,label],i)=>pick('slot-'+i,label,
    itemList(player.weapons.filter(k=>draft.weapons.weapons[k].slot===slot)),player.loadout[i])).join('')
  const html=card('账号与余额',row(field('nickname','昵称',player.nickname,'text')+
    field('coins','金币',player.coins)+field('points','点券',player.points))+
    buttons(pick('currency','快捷调整',Object.entries(currencies),'coins')+field('delta','增减量（可为负）',0)+button('adjust','应用到表单')),'直接填目标余额，或填增减量。核对时会计入尚未应用的增减量。')+
    card('三槽与出战角色',row(gear+pick('human','人类',itemList(player.humans),player.human)+pick('zclass','感染体',itemList(player.zombies),player.zclass))+(skinOptions?row(skinOptions):''))+
    card('永久资产',Object.entries(kinds).map(([k,n])=>details(n+' · '+listOf(k).filter(i=>inv.includes(i)).length,
      '<div class="checks">'+listOf(k).map(id=>'<label><input data-owned="'+id+'" type="checkbox" '+(inv.includes(id)?'checked':'')+'>'+e(nameOf(id))+'</label>').join('')+'</div>')).join('')+
      buttons(button('repair','刷新可选搭配')),'勾选只发到背包。要同时换上，请刷新可选搭配，再到上方选择出战装备。收回在用物品会自动回退。')+
    card('提交给 #'+before.playerId,field('reason','调整说明（选填）','', 'text')+
      buttons(button('saveUser','核对并提交',true)+button('refreshUser','放弃表单并刷新')),'核对后点「写入玩家账号」才生效。大厅约 5 秒同步，局内配装在下次入场或下一整场更新。')
  return html
}
function playerHistory(){
  return card('最近 100 笔流水',
    table(['时间','类型','金币','点券','内容'],currentUser.history.map(({kind,at,coins,points,details:d},i)=>{
      let info=e([d.note,d.poolName,d.mode&&modes[d.mode],d.round&&'第 '+d.round+' 局',d.rank&&'第 '+d.rank+' 名',
        ...(d.prizes||[]).map(k=>'＋'+nameOf(k)),...(d.removed||[]).map(k=>'−'+nameOf(k))].filter(Boolean).join(' · '))
      if(d.before)info+=buttons('<button data-restore="'+i+'">载入修改前的资产</button>')
      return [localTime(at),historyLabels[kind]||e(kind),coins,points,info]
    })))
}
function playerFields(){
  const checked=new Set([...document.querySelectorAll('[data-owned]:checked')].map(n=>n.dataset.owned))
  // 保留已持有物品的顺序，以免仅打开表单就造成背包变化。
  const inventory=[...new Set([...owned(currentUser.profile),...checked])].filter(k=>checked.has(k))
  const weapons=inventory.filter(i=>draft.economy.items[i].kind==='weapon')
  const skins={}
  for(const w of weapons){
    const selectedSkin=$('skin-'+w)?.value
    if(selectedSkin&&inventory.includes(selectedSkin))skins[w]=selectedSkin
  }
  const data={revision:currentUser.profile.revision, note:$('reason').value, nickname:$('nickname').value,
    inventory,coins:Number($('coins').value),points:Number($('points').value),skins}
  for(const k of ['human','zclass'])if(inventory.includes($(k).value))data[k]=$(k).value
  const loadout=[0,1,2].map(i=>$('slot-'+i).value)
  if(loadout.every(k=>weapons.includes(k)))data.loadout=loadout
  if(!$('coins').value||!$('points').value)throw Error('请填写两种余额')
  if(![data.coins,data.points].every(n=>Number.isSafeInteger(n)&&n>=0))throw Error('余额须为非负整数')
  return data
}
function markPlayer(){
  const p=$('playerForm')&&currentUser?.profile
  playerPending=false
  if(p){
    try{
      const d=playerFields()
      playerPending=!!(d.note||$('delta').valueAsNumber!==0||
        !same(d.inventory,owned(p))||!same(d.loadout,p.loadout)||diff(d.skins,p.skins).length||
        ['nickname','coins','points','human','zclass'].some(k=>d[k]!==p[k]))
    }catch{playerPending=true}
  }
  $('dirty').textContent=!p?'玩家管理':'#'+p.playerId+' · '+(playerBusy?'处理中…':playerPending?'未写入':'已读取存档')
  $('reviewUser').disabled=playerBusy||!playerPending
  if($('saveUser'))$('saveUser').disabled=$('reviewUser').disabled
}
function leavePlayer(action){
  if(playerBusy)return
  if(!playerPending)return action()
  confirmBox('放弃 #'+currentUser.profile.playerId+' 的修改？','<p>余额、背包和配装尚未写入。关闭此窗口可以继续编辑。</p>',action,'放弃修改')
}
window.addEventListener('beforeunload',event=>{
  if(playerPending||playerBusy){event.preventDefault();event.returnValue=true}
})
function playerDiff(before,after){
  const rows=[]
  const add=(title,a,b)=>{ if(a!==b)rows.push([e(title),e(a),e(b)]) }
  for(const [k,label] of Object.entries({nickname:'昵称',...currencies}))add(label,before[k],after[k])
  const oldBag=owned(before), newBag=owned(after)
  for(const id of newBag)if(!oldBag.includes(id))add(nameOf(id),'未拥有','发到背包')
  for(const id of oldBag)if(!newBag.includes(id))add(nameOf(id),'已拥有','收回')
  Object.values(slotNames).forEach((label,i)=>add(label,nameOf(before.loadout[i]),nameOf(after.loadout[i])))
  for(const [k,label] of [['human','普通人'],['zclass','感染体']])add(label,nameOf(before[k]),nameOf(after[k]))
  for(const w of new Set([...Object.keys(before.skins),...Object.keys(after.skins)])){
    add(nameOf(w)+' · 皮肤',nameOf(before.skins[w])||'原皮',nameOf(after.skins[w])||'原皮')
  }
  return rows.length?table(['项目','原值','新值'],rows):''
}
function adjustBalance(){
  const target=$($('currency').value), delta=$('delta').valueAsNumber
  if(!Number.isSafeInteger(delta))throw Error('增减量须为整数')
  if(delta===0)return
  const amount=target.valueAsNumber+delta
  if(!Number.isSafeInteger(amount)||amount<0)throw Error('调整后的余额须为非负整数')
  target.value=amount
  $('delta').value=0
  markPlayer()
}
function loadPlayerForm(player){
  $('playerForm').innerHTML=playerForm(player,currentUser.profile)
  on('adjust',adjustBalance)
  on('refreshUser',()=>leavePlayer(render))
  on('repair',()=>reviewPlayer(true))
  on('saveUser',()=>reviewPlayer(false))
  markPlayer()
}
function showPlayer(result){
  currentUser=result
  const p=result.profile
  const item=players.find(row=>row.playerId===p.playerId)
  if(item)item.nickname=p.nickname
  sidebar(false,true)
  $('page').innerHTML=intro(p.nickname+'  #'+p.playerId,'修改后点「核对并提交」，确认写入这个账号。无需发布全服规则。')+
    '<div id="playerForm"></div><div id="playerHistory">'+playerHistory()+'</div>'
  loadPlayerForm(p)
}
async function playerRequest(action){
  if(playerBusy||!$('playerForm'))return
  const before=currentUser.profile
  playerBusy=true
  $('page').inert=true
  markPlayer()
  try{
    await action(before)
  }catch(err){
    if(err.status!==409)throw err
    const latest=await api('users/'+before.playerId)
    const p=latest.profile
    // 只合并未编辑的余额。发生同字段冲突时，不能让旧表单覆盖新存档。
    const changes=diff(before,p).filter(([key])=>key!=='revision')
    const merge=changes.every(([key,old])=>Object.hasOwn(currencies,key)&&$(key).valueAsNumber===old)
    confirmBox('账号刚刚发生变动，本次未写入',playerDiff(before,p)+
      (merge?'<p>可载入最新余额，保留其他修改。请重新核对后提交。</p>':
        '<p>请核对上面的变动，避免覆盖玩家刚收到的奖励或装备。关闭可保留表单，重新加载会放弃本次修改。</p>'),()=>{
      if(!merge)return showPlayer(latest)
      for(const [k] of changes)$(k).value=p[k]
      currentUser=latest
      $('playerHistory').innerHTML=playerHistory()
      markPlayer()
      notice('已载入最新余额，其他修改尚未写入，请重新核对')
    },merge?'保留修改并更新余额':'放弃修改并载入新存档')
  }finally{
    playerBusy=false
    $('page').inert=false
    markPlayer()
  }
}
function reviewPlayer(repair){
  return playerRequest(async before=>{
    adjustBalance()
    const data=playerFields(), path='users/'+before.playerId
    const result=await api(path,{...data,preview:true})
    if(repair){
      loadPlayerForm(result.profile)
      $('reason').value=data.note
      notice('可选搭配已刷新，尚未写入玩家账号')
      return
    }
    const changes=playerDiff(before,result.profile)
    if(!changes)return notice('与当前存档一致，没有可写入的修改')
    confirmBox('核对 '+before.nickname+' #'+before.playerId+' 的调整',changes+
      '<p>确认后立即写入该账号。发到背包的物品不会自动换上，出战搭配以表中变更为准。</p>',
      ()=>playerRequest(async()=>{
        const saved=await api(path,data)
        if(saved.profile.revision===before.revision)return notice('存档未变化，未重复写入')
        showPlayer(saved)
        document.querySelector('main').scrollTop=0
        notice('账号已更新 · #'+before.playerId+' · 大厅约 5 秒同步，局内配装下次入场或下一整场生效')
      }),'写入玩家账号')
  })
}
on('reviewUser',()=>reviewPlayer(false))
function bindPage(){
  if($('stability')){
    const path='weapons.weapons.'+selected, base=get(path,state.defaults)
    on('stability',()=>{
      const factor=2-Number($('stability').value)/50
      for(const k of stableKeys){
        if(base[k]===undefined)continue
        const value=Number((base[k]*(k==='spreadRecovery'?Math.max(0.2,factor):factor)).toFixed(5))
        set(path+'.'+k,value)
        const input=document.querySelector('[data-path="'+path+'.'+k+'"]')
        input.value=value
        input.closest('.field').classList.toggle('changed',value!==get(path+'.'+k,state.config))
      }
      $('stabilityText').textContent='散布与偏移为初始参数的 '+Math.round(factor*100)+'%，恢复时间至少为初始值的 20%。'
      mark()
    },'input')
    on('override',()=>{
      if($('override').checked)draft.rules.tdm.damage[selected]=get(path).damage
      else delete draft.rules.tdm.damage[selected]
      mark()
      render()
    },'change')
  }
  for(const id of ['target','kills','lostHumans','heavy','skill','mother','level','players','humanHit','eliminated','infects','heroHit','heroKill','mode'])on(id,calculate,'input')
  calculate()
  on('simulate',async()=>{
    const data={config:draft,mode:$('mode').value,training:$('training').checked}
    for(const key of ['rank','completed','played','rounds'])data[key]=Number($(key).value)
    if(data.mode!=='infection')Object.assign(data,{rounds:1,completed:1,played:Math.min(data.played,1)})
    const seq=++trialSeq
    const result=await api('trial',data)
    if(seq!==trialSeq||selected!=='trial')return
    $('result').innerHTML=metric([['小局金币 × '+data.played,result.roundCoins],['小局点券 × '+data.played,result.roundPoints],
      ['排名金币',result.coins],['排名点券',result.points],['合计金币',result.totalCoins],['合计点券',result.totalPoints]])
  })
  if($('roster')){
    const syncRoster=()=>{
      const multi=$('mode').value==='infection'
      $('rounds').disabled=$('completed').disabled=!multi
      const rounds=Number($('rounds').value)
      if(!multi)$('completed').value=1
      else if(Number($('completed').value)>rounds)$('completed').value=rounds
      const count=Number($('participants').value)
      $('roster').querySelectorAll('tbody tr').forEach((tr,i)=>{
        tr.hidden=i>=count
        const val=$('played-'+i)
        if(Number(val.value)>Number($('completed').value))val.value=$('completed').value
      })
      $('result').innerHTML=''
    }
    for(const k of ['mode','participants','rounds','completed'])on(k,syncRoster,'change')
    syncRoster()
    on('rankBoard',async()=>{
      const seq=++trialSeq, mode=$('mode').value
      const data={config:draft,mode,training:$('training').checked,
        rounds:mode==='infection'?Number($('rounds').value):1,completed:Number($('completed').value),
        board:Array.from({length:Number($('participants').value)},(_,i)=>({
          bot:$('bot-'+i).value==='1',score:Number($('score-'+i).value),played:Number($('played-'+i).value)
        }))}
      const {board}=await api('trial',data)
      if(seq!==trialSeq||selected!=='multiplayer')return
      $('result').innerHTML='<h3>预计结算</h3>'+table(['名次','身份','积分','有效小局','排名金币 / 点券','合计金币 / 点券'],
        board.map(p=>[p.rank,(p.bot?'人机':'真人')+' #'+p.id,p.score,p.played+' / '+data.completed,
          p.reward?p.reward.coins+' / '+p.reward.points:'—',p.reward?p.reward.totalCoins+' / '+p.reward.totalPoints:'—']))
    })
  }
  on('navigation',async()=>{
    $('result').innerHTML='<p>正在检查各地图的导航节点…</p>'
    const {maps}=await api('navigation',{config:draft})
    if(selected==='maps')$('result').innerHTML=table(['地图','可达节点','人类出生点','感染体出生点','守点'],
      maps.map(m=>[e(m.name),m.reachable+' / '+m.nodes,...[m.humans,m.zombies,m.holds].map(v=>v.join(' / '))]))
  })
  on('addItem',()=>{
    const id=$('poolItem').value
    if(!id)return
    draft.economy.pools[selected].weights[id]=10
    mark()
    render()
  })
  on('loadLookup',async()=>{
    const seq=drawPage
    const target=$('lookup').value.trim().replace(/^#/,'')
    if(target&&!/^\d{1,10}$/.test(target))throw Error('请输入有效玩家 ID')
    const profile=target?(await api('users/'+target)).profile:null
    if(seq!==drawPage)return
    poolProfile=profile
    calculate()
    if($('result'))$('result').textContent=''
  })
  on('trialDraw',()=>{
    const {entries,sum}=poolOdds()
    if(!sum)return
    const counts=new Map(entries.map(([k])=>[k,0]))
    for(let i=0;i<10000;i++){
      let n=Math.random()*sum
      for(const [k,weight] of entries){
        n-=weight
        if(n<0){counts.set(k,counts.get(k)+1);break}
      }
    }
    $('result').innerHTML=table(['物品','理论概率','抽中次数','实测占比'],entries.map(([k,w])=>
      [e(nameOf(k)),fmt(w/sum*100)+'%',counts.get(k),counts.get(k)/100+'%']))
  })
  on('export',()=>downloadJson('bio-siege-v'+state.version+'-draft.json',draft))
  on('selectFile',()=>$('import').click())
}
function downloadJson(name,data){
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
  const link=document.createElement('a')
  link.href=url
  link.download=name
  link.click()
  setTimeout(()=>URL.revokeObjectURL(url),2000)
}

const reportMaps={
  tideport:'潮汐天文港',cordon:'封锁街区',terminus:'零号终站',silo:'孢子冷却塔',alpine:'雪岭索道',
  crown:'王冠圣庭',astral:'星穹仪宫',forge:'熔火王座',solstice:'落日天穹',warehouse:'寂静仓库',
  lab:'深层实验室',dock:'午夜码头',greenhouse:'潮汐温室',bastion:'赤霞要塞'
}
const reportReasons={stall:'长帧卡顿',fps:'帧率偏低',rtt:'网络延迟偏高',snapshot:'快照间隔过长',server:'服务器更新慢'}
const reportModes={...modes,tdm:'真人枪战',defuse:'爆破模式'}
const reportQuality={smooth:'流畅',full:'高清'}
const reportPhase={waiting:'等待',prep:'准备',playing:'战斗',ended:'结算'}
const reportNum=value=>Number.isFinite(value)?fmt(value):'—'
function reportBody(report){
  const {id,at,map,reason,mode,quality,samples}=report
  const last=samples.at(-1)
  const title=[reportMaps[map]||map,reportModes[mode]||mode,reportQuality[quality]||quality].join(' · ')
  const meta=[localTime(at)+' 收到','#'+id,last.players+' 人',last.width+' × '+last.height].join('　')
  const summary=metric([['帧率 · FPS',reportNum(last.fps)],['最长帧 · ms',reportNum(last.gapMs)],
    ['往返延迟 · ms',reportNum(last.rttMs)],['服务器 · Hz',reportNum(last.serverHz)]])
  const timeline=(labels,cells)=>table(['局内秒数',...labels],samples.map(s=>[reportNum(s.atMs/1000),...cells(s)]))
  const overview=timeline(['阶段','人数','FPS','P95','最长帧','往返延迟','快照间隔','服务器间隔'],
    s=>[e(reportPhase[s.phase]||s.phase),...[s.players,s.fps,s.p95Ms,s.gapMs,s.rttMs,s.snapshotMs,s.serverGapMs].map(reportNum)])
  const client=timeline(['转向','帧数','超过 33 ms','更新','提交','GPU','绘制次数','三角形数','新增着色程序'],
    s=>[s.turning?'是':'否',...[s.frames,s.over33ms,s.updateMs,s.submitMs,s.gpuMs,s.drawCalls,s.triangles,s.programAdds].map(reportNum)])
  const server=timeline(['往返延迟','快照间隔','发送间隔','位置纠正次数','频率 · Hz','更新间隔','处理耗时'],
    s=>[s.rttMs,s.snapshotMs,s.sendMs,s.corrections,s.serverHz,s.serverGapMs,s.serverWorkMs].map(reportNum))
  return '<section><div class="toolbar"><div><h2>'+e(title)+'</h2><p>'+e(meta)+'</p></div>'+button('reportDownload','下载 JSON')+'</div>'+
    '<div class="row">'+primary(reportReasons[reason]||reason)+'<small>触发上报时的采样</small></div>'+summary+'</section>'+
    card('最近 '+samples.length+' 次采样',overview+details('客户端渲染',client)+details('网络与服务器',server),
      '每秒约采样一次，最后一行为触发时刻。耗时和间隔单位为毫秒，— 表示未采集。')
}
let stopReports
function openReports(){
  let reports=[], current, busy=false, failed=false, closed=false
  $('page').innerHTML='<div id="performance"><div class="title"><div><h1>卡顿日志</h1>'+
    '<p>最近 100 条，每 15 秒刷新。服务器保留 7 天，最多 1,000 条。</p>'+
    '<p>玩家刷新游戏页面，加载新版本后才会自动上报。</p></div>'+button('reportRefresh','刷新列表',true)+'</div>'+
    '<p role="status" id="reportStatus"></p><div id="reportDetail"></div></div>'
  const detail=$('reportDetail'), status=$('reportStatus'), refresh=$('reportRefresh')
  const list=$('list')
  list.innerHTML='<p>正在读取日志…</p>'
  $('count').textContent='—'
  async function readReport(id){
    current=id
    failed=false
    for(const btn of list.querySelectorAll('button'))btn.classList.toggle('active',btn.dataset.report===id)
    document.querySelector('main').scrollTop=0
    detail.innerHTML='<p>正在读取采样…</p>'
    const seq=++drawPage
    try{
      const report=await api('performance/'+encodeURIComponent(id),undefined,AbortSignal.timeout(10000))
      if(seq!==drawPage)return
      detail.innerHTML=reportBody(report)
      on('reportDownload',()=>downloadJson('bio-siege-performance-'+id+'.json',report))
    }catch(err){
      if(seq!==drawPage)return
      failed=true
      detail.innerHTML=card('无法读取这条日志',buttons(button('reportRetry','重试')),
        err.status===404?'日志已过期或被清理，请刷新列表。':'请检查编辑器连接后重试。')
      on('reportRetry',()=>readReport(id))
    }
  }
  function showList(automatic=false){
    const query=$('search').value.trim().toLowerCase()
    const rows=reports.filter(r=>[r.id,localTime(r.at),r.map,reportMaps[r.map],r.reason,reportReasons[r.reason],
      r.mode,reportModes[r.mode],r.quality,reportQuality[r.quality]].join(' ').toLowerCase().includes(query))
    $('count').textContent=rows.length
    const focused=list.contains(document.activeElement)?document.activeElement.dataset.report:null
    list.innerHTML=rows.map(r=>'<button data-report="'+e(r.id)+'" class="'+(r.id===current?'active':'')+'"><span>'+
      e(localTime(r.at))+'<small>'+e(reportMaps[r.map]||r.map)+' · '+e(reportModes[r.mode]||r.mode)+'</small>'+
      '<small>'+e(reportReasons[r.reason]||r.reason)+' · '+reportNum(r.last.fps)+' FPS</small></span></button>').join('')||
      '<p>'+(reports.length?'没有匹配条目':'暂无日志')+'</p>'
    if(focused)Array.from(list.children).find(el=>el.dataset.report===focused)?.focus({preventScroll:true})
    // 自动更新只替换列表，即使所选日志已排到百条之外，也保留正在查看的采样。
    if(current&&((automatic&&!failed)||rows.some(r=>r.id===current)))return
    if(rows.length)return readReport(rows[0].id)
    ++drawPage
    current=undefined
    detail.innerHTML=reports.length?card('没有匹配的日志','<p>请更换搜索词或清空搜索框。</p>'):
      card('暂无卡顿日志','<p>收到玩家上报后，最新记录会显示在这里。</p>')
  }
  async function refreshList(automatic=false){
    if(document.hidden||busy||closed)return
    busy=true
    refresh.disabled=true
    try{
      const result=await api('performance',undefined,AbortSignal.timeout(10000))
      if(closed)return
      const next=result.reports.map(r=>({...r,id:String(r.id)}))
      const changed=!same(next,reports)
      reports=next
      status.className=''
      status.textContent='上次刷新　'+new Date().toLocaleTimeString('zh-CN',{hour12:false})
      if(changed||!automatic||!current)showList(automatic)
    }catch{
      if(closed)return
      status.className='danger'
      status.textContent='刷新失败，请检查编辑器连接及服务端版本。稍后将自动重试。'
      if(!reports.length)list.innerHTML='<p>日志读取失败</p>'
    }finally{busy=false;refresh.disabled=false}
  }
  function choose(ev){
    const id=ev.target.closest('button')?.dataset.report
    if(id&&(current!==id||failed))readReport(id)
  }
  const filter=()=>showList()
  const poll=()=>refreshList(true)
  const timer=setInterval(poll,15000)
  document.addEventListener('visibilitychange',poll)
  list.addEventListener('click',choose)
  $('search').addEventListener('input',filter)
  on('reportRefresh',()=>refreshList())
  stopReports=()=>{
    closed=true
    clearInterval(timer)
    document.removeEventListener('visibilitychange',poll)
    list.removeEventListener('click',choose)
    $('search').removeEventListener('input',filter)
  }
  refreshList()
}
async function render(){
  const seq=++drawPage
  const id=selected
  const entry=choices.find(x=>x[0]===id)
  if(section==='players'){
    currentUser=null
    markPlayer()
  }
  if(!entry){
    $('page').innerHTML=card(sections[section],'<p>'+(section==='players'?'没有找到玩家。请先在游戏端注册账号。':'请调整搜索条件。')+'</p>')
    return
  }
  if(section==='players'){
    $('page').innerHTML='<p>读取存档…</p>'
    const result=await api('users/'+id)
    if(seq!==drawPage)return
    showPlayer(result)
    return
  }
  const message=section==='store'||section==='pool'?'发布后刷新商城。已持有资产保留。':'更改将先写入草稿，发布后从下一场比赛生效。'
  $('page').innerHTML=intro(entry[1],message)+pageBody(id)
  bindPage()
  if(section==='versions'&&id.startsWith('v')){
    const previous=await api('versions/'+id.slice(1))
    if(seq!==drawPage)return
    const version=state.versions.find(v=>v.id===Number(id.slice(1)))
    $('versionDiff').innerHTML='<p>'+e(localTime(version.at)+' · '+version.note)+'</p>'+
      buttons(button('restore','以此版本替换草稿'))+'<h3>当前配置与此版本的差异</h3>'+compare(state.config,previous)
    on('restore',()=>confirmBox('恢复版本 '+version.id,'<p>会替换现有草稿。点击发布后生效，不会回滚玩家资产。</p>',()=>{
      draft=clone(previous)
      mark()
      notice('旧版本已载入草稿')
    }))
  }
}
async function switchSection(next,reset=true){
  const seq=++drawPage
  clearTimeout(searchTimer)
  stopReports?.()
  stopReports=undefined
  if(reset){
    $('search').value=''
    $('list').scrollTop=0
    poolProfile=null
  }
  section=next
  currentUser=null
  playerPending=false
  mark()
  const query=$('search').value
  if(section==='players'||section==='versions'){
    $('list').innerHTML=''
    $('page').innerHTML='<p>正在读取'+e(sections[next])+'…</p>'
    const result=await api(section==='players'?'users?q='+encodeURIComponent(query):'audit')
    if(seq!==drawPage||query!==$('search').value)return
    if(section==='players')players=result
    else audit=result
  }
  sidebar(reset)
  document.querySelector('main').scrollTop=0
  if(section==='performance')return openReports()
  await render()
}
function saveDraft(){
  localStorage.setItem(draftKey,JSON.stringify({version:state.version,config:draft}))
  notice('已保存到本机浏览器，未发布')
}
async function init(restore=false){
  state=await api('config')
  draft=clone(state.config)
  $('version').textContent=(cloud?'腾讯云 · V':'LIVE · V')+state.version
  $('local').textContent=state.memory?'内存测试模式':cloud?'云服 · 正式存档':'仅开服机访问'
  if(restore){
    try{
      const raw=localStorage.getItem(draftKey)
      if(raw){
        const saved=JSON.parse(raw)
        if(saved.version===state.version){
          draft=upgradeDraft(saved.config)
          mark()
          await switchSection(section)
          notice('已恢复本机草稿，发布前请先检查改动')
          return
        }else notice('旧草稿基于不同版本，未自动加载',true)
      }
    }catch{
      draft=clone(state.config)
      notice('无法读取旧草稿，已加载线上配置',true)
    }
  }
  mark()
  await switchSection(section)
}
on('categories',async ev=>{
  const category=ev.target.closest('button')?.dataset.category
  if(category)await leavePlayer(()=>switchSection(category))
})
on('list',async ev=>{
  const choice=ev.target.closest('button')?.dataset.choice
  if(!choice||choice===selected)return
  await leavePlayer(async()=>{
    selected=choice
    poolProfile=null
    sidebar()
    document.querySelector('main').scrollTop=0
    await render()
  })
})
on('search',()=>{
  if(section==='performance')return
  clearTimeout(searchTimer)
  searchTimer=setTimeout(guard(async()=>{
    if(section!=='players')return switchSection(section,false)
    const query=$('search').value, seq=drawPage
    const result=await api('users?q='+encodeURIComponent(query))
    if(seq!==drawPage||query!==$('search').value)return
    players=result
    // 搜索只过滤列表，不丢掉正在编辑的玩家，也不把改动带到另一个 ID。
    sidebar(false,playerPending||playerBusy)
    if(!playerPending&&!playerBusy)await render()
  }),180)
},'input')
on('page',updateFields,'input')
on('page',ev=>{
  const el=ev.target
  if(el.type==='number'&&el.dataset.path&&!el.value){
    el.value=get(el.dataset.path)
    notice('数值不能为空，已恢复为上次输入的值',true)
  }
},'focusout')
on('page',ev=>{
  const data=ev.target.closest('button')?.dataset
  if(!data)return
  if(data.drop)delete draft.economy.pools[selected].weights[data.drop]
  else if(data.remove)get(data.remove).splice(Number(data.i),1)
  else if(data.add){
    const list=get(data.add), row=clone(list.at(-1))
    if(data.add.endsWith('steps'))row.infects++
    else if(row.to===16&&list.length<16){
      const i=list.findIndex((r,i)=>r.to-(list[i-1]?.to||0)>1)
      if(i>=0){const existing=clone(list[i]);existing.to--;list.splice(i,0,existing);mark();render();return}
    }else row.to++
    list.push(row)
  }else if(data.restore!==undefined){
    return leavePlayer(()=>{
      loadPlayerForm(currentUser.history[Number(data.restore)].details.before)
      notice('已载入变更前的资产，提交会覆盖后续变动，请审慎核对。',true)
      document.querySelector('main').scrollTop=0
    })
  }else return
  mark()
  render()
})
on('cancel',()=>$('confirmDialog').close())
on('save',saveDraft)
on('discard',()=>confirmBox('撤销全部草稿','<p>将重新加载线上配置，本机未发布的修改会丢失。</p>',async()=>{
  localStorage.removeItem(draftKey);await init()
}))
on('validate',async()=>{
  await api('validate',{config:draft})
  notice('规则结构、引用、属性范围和经济配置均已通过校验')
})
on('diff',()=>confirmBox('草稿与线上配置',compare(state.config,draft)))
on('publish',async()=>{
  if(section==='performance')return
  await api('validate',{config:draft})
  if(section==='performance')return
  confirmBox('确认发布新版本',compare(state.config,draft)+'<p>下一场比赛使用新规则。价格和奖池实时生效，已确认的交易保留。</p><input id="note" placeholder="发布说明（选填）" maxlength="100">',async()=>{
    $('publish').disabled=true
    try{
      await api('publish',{config:draft,base:state.version,note:$('note').value})
      localStorage.removeItem(draftKey)
      await init()
      notice('版本 '+state.version+' 已发布')
    }finally{mark()}
  },'确认发布')
})
on('import',async()=>{
  const file=$('import').files[0]
  $('import').value=''
  if(!file)return
  if(file.size>900000)throw Error('文件过大')
  const config=JSON.parse(await file.text())
  await api('validate',{config})
  upgradeDraft(config)
  confirmBox('导入配置草稿',compare(draft,config),async()=>{draft=config;mark();await render();notice('已载入，尚未发布')})
},'change')
guard(()=>init(true))()

