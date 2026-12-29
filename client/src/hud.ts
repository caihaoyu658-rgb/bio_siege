// 战斗界面：血量、弹药、准星、计时、击杀信息……全部是普通的网页元素盖在 3D 画面上面。
import { HUMAN, ZOMBIE, type MeMsg, type PlayerInfo, type WeaponsFile, type Rules } from './types'
import { armorSpecs } from './protection'
import './protectionHud.css'
import './medal.css'
import { sight } from './optics'

export type MedalKind = 'mutant' | 'human' | 'infect' | 'hero'
const medalTitles = { mutant: '击杀感染体', human: '击杀对手', infect: '感染成功', hero: '击败英雄' }

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T

function esc(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]!))
}

interface DmgNum {
  el: HTMLSpanElement
  life: number
  x: number
  y: number
}

export class Hud {
  private root = $('hud')
  private crosshair = $('crosshair')
  private hitmarkerEl = $('hitmarker')
  private vignette = $('vignette')
  private banner = $('banner')
  private bannerUntil = 0
  private hitUntil = 0
  private guardNotice = document.createElement('span')
  private guardTime = 0
  private guardTeam = HUMAN
  private hurt = 0
  private hurtDirection: number | null = null
  private streakUntil = 0
  private chain = 0
  private streak = $('streak')
  private dmg: DmgNum[] = []
  private last: Record<string, string> = {}

  constructor() {
    $('hp').insertAdjacentHTML('beforeend', `
      <div id="guard-meter" hidden>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
          <path d="M12 2 3 5v6q0 7 9 11 9-4 9-11V5Z"/>
          <path class="bio" d="M12 7v9M7.5 11.5h9"/>
          <path class="vest" d="m7 8 5 3 5-3m-10 5 5 3 5-3"/>
        </svg>
        <span id="guard-name"></span><b id="guard-value"></b>
        <div aria-hidden="true"><i id="guard-fill"></i></div>
      </div>`)
    this.guardNotice.id = 'guard-notice'
    this.guardNotice.hidden = true
    $('hp').append(this.guardNotice)
    // 预绘到固定尺寸的透明图层。受伤时只改透明度和角度，避免首次触发全屏渐变和遮罩合成。
    const edge = (id: string, start: number, center: string, rim: string) => {
      const canvas = $<HTMLCanvasElement>(id)
      const ctx = canvas.getContext('2d')!
      const r = canvas.width / 2
      const fade = ctx.createRadialGradient(r, r, 0, r, r, r * Math.SQRT2)
      fade.addColorStop(start, center)
      fade.addColorStop(1, rim)
      ctx.fillStyle = fade
      ctx.fillRect(0, 0, canvas.width, canvas.height)
    }
    edge('zvision', 0.4, '#78ff5005', '#4dd74748')
    edge('vignette', 0.45, '#c8140000', '#c81400bf')
    const ctx = $<HTMLCanvasElement>('direction').getContext('2d')!
    const arc = ctx.createLinearGradient(95, 0, 295, 0)
    arc.addColorStop(0, '#ff442700')
    arc.addColorStop(0.5, '#ff4427')
    arc.addColorStop(1, '#ff442700')
    ctx.strokeStyle = arc
    ctx.lineWidth = 17
    ctx.beginPath()
    ctx.arc(195, 195, 185, -Math.PI / 2 - 0.58, -Math.PI / 2 + 0.58)
    ctx.stroke()
  }

  show(on: boolean): void {
    this.root.hidden = !on
    if (!on) this.clearGuard()
  }

  /** 只有内容真的变了才去动网页元素（每帧都改 DOM 很费）。 */
  private text(id: string, value: string): void {
    if (this.last[id] !== value) {
      this.last[id] = value
      $(id).textContent = value
    }
  }

  setTeam(team: number): void {
    this.root.classList.toggle('zombie', team === ZOMBIE)
    this.crosshair.classList.toggle('claw', team === ZOMBIE)
    $('ability').hidden = team !== ZOMBIE
    this.text('hp-label', team === ZOMBIE ? '感染体' : '生命')
  }

  setHp(hp: number, max: number): void {
    this.text('hp-num', String(Math.max(0, Math.round(hp))))
    const w = `${Math.max(0, Math.min(100, (hp / max) * 100)).toFixed(1)}%`
    if (this.last.hpw !== w) {
      this.last.hpw = w
      $('hp-bar').style.width = w
    }
  }

  protection(me: MeMsg, self: PlayerInfo): void {
    if (this.guardTime && (!self.alive || self.hero || self.eliminated || this.guardTeam !== self.team)) {
      this.guardNotice.hidden = true
      this.guardTime = 0
    }
    const eligible = self.alive && !self.eliminated && !self.hero && self.team === HUMAN
    const bio = !self.side && me.bioSuit
    const armor = self.side && me.armor ? me.armor : 'none'
    const spec = armorSpecs[armor]
    const points = bio ? Number(!!me.bioReady) : Math.max(0, Math.ceil(me.armorPoints ?? 0))
    const key = eligible && (bio || armor !== 'none') ? (bio ? 'bio' : armor) + '/' + points : ''
    if (this.last.guard === key) return
    this.last.guard = key
    const meter = $('guard-meter')
    meter.hidden = !key
    if (!key) return
    meter.classList.toggle('suit', !!bio)
    meter.classList.toggle('spent', !points)
    this.text('guard-name', bio ? '防化服' : spec.name)
    this.text('guard-value', bio ? (points ? '1 次' : '已失效') : points ? points + ' / ' + spec.points : '已破碎')
    $('guard-fill').style.transform = `scaleX(${bio ? points : Math.min(1, points / spec.points)})`
  }

  protectionHit(kind: 'bio' | 'armor', broken: boolean, absorbed: number, outgoing: boolean): void {
    // 射手已有逐发伤害数字，只有击破防具才额外提示。
    const minor = kind === 'armor' && !broken
    if (minor && (outgoing || (this.guardTime && !this.guardNotice.classList.contains('minor')))) return
    this.guardTeam = kind === 'bio' && outgoing ? ZOMBIE : HUMAN
    this.guardNotice.textContent = kind === 'bio'
      ? (outgoing ? '对方防化服已破' : '防化服挡住了抓击')
      : minor ? '吸收 ' + Math.ceil(absorbed) : outgoing ? '击破对方护甲' : '护甲已破碎'
    this.guardNotice.className = minor ? 'minor' : outgoing ? 'outgoing' : 'broken'
    this.guardNotice.hidden = false
    this.guardTime = minor ? 0.65 : 1.25
  }

  private clearGuard(): void {
    this.last.guard = ''
    $('guard-meter').hidden = this.guardNotice.hidden = true
    this.guardTime = 0
  }

  setAmmo(name: string, mag: number, res: number, magSize: number, infinite: boolean, melee: boolean): void {
    this.text('w-name', name)
    this.text('mag', melee ? '∞' : String(mag))
    this.text('res', melee ? '近战' : infinite ? '/ ∞' : `/ ${res}`)
    $('mag').classList.toggle('low', !melee && mag <= magSize * 0.25)
  }

  invalidateSlots(): void {
    delete this.last.slots
  }

  setBlade(knife: Rules['knife'], power:number, heavyPower = power): void {
    const light = Math.round(knife.light.damage * power)
    const heavy = Math.round(knife.heavy.damage * heavyPower)
    const key = 'hero/' + light + '/' + heavy
    if (this.last.slots === key) return
    this.last.slots = key
    $('slots').innerHTML = `<span class="on">英雄专属</span><span>轻击 ${light}</span><span>重击 ${heavy}</span>`
  }

  setSlots(weapons: WeaponsFile, current: string, ammo: Record<string, { mag: number; res: number }>): void {
    const key = current + '|' + weapons.order.map((w) => (ammo[w].mag + ammo[w].res > 0 ? 1 : 0)).join('')
    if (this.last.slots === key) return
    this.last.slots = key
    $('slots').innerHTML = weapons.order.map((w, i) => {
      const cls = [w === current ? 'on' : '', i === 2 || ammo[w].mag + ammo[w].res > 0 ? '' : 'dry'].join(' ')
      return `<span class="${cls}">${i + 1} ${esc(weapons.weapons[w].name)}</span>`
    }).join('')
  }

  /** gapPx：准星四条线离中心多远，跟着散布变大变小。 */
  setCrosshair(gapPx: number, visible: boolean): void {
    this.crosshair.classList.toggle('off', !visible)
    this.crosshair.style.setProperty('--gap', `${gapPx.toFixed(1)}px`)
  }

  setScope(id: string, zoom=1): void {
    const key = id ? id+'/'+zoom : ''
    if (key === this.last.scope) return
    this.last.scope = key
    const scope = $('scope')
    scope.classList.toggle('on', !!id)
    if (id && scope.dataset.sight !== key) {
      scope.dataset.sight = key
      scope.dataset.weapon = id
      scope.innerHTML = sight(id, zoom)
    }
  }

  setReload(progress: number | null): void {
    $('reload').hidden = progress === null
    if (progress !== null) $('reload-bar').style.width = `${Math.min(100, progress * 100).toFixed(0)}%`
  }

  setAbility(name: string, cooldownLeft: number, cooldownTotal: number, activeLeft: number): void {
    this.text('abl-name', name)
    const el = $('ability')
    el.classList.toggle('cooling', cooldownLeft > 0 && activeLeft <= 0)
    el.classList.toggle('active', activeLeft > 0)
    $('abl-bar').style.width = `${(100 * (1 - Math.min(1, cooldownLeft / cooldownTotal))).toFixed(0)}%`
    this.text('abl-cd', activeLeft > 0 ? '生效' : cooldownLeft > 0 ? cooldownLeft.toFixed(0) : '就绪')
  }

  setRound(phase: string, seconds: number, humans: number, zombies: number, urgent: boolean): void {
    const s = Math.max(0, Math.ceil(seconds))
    this.text('timer', `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`)
    $('timer').classList.toggle('urgent', urgent)
    this.text('phase', phase)
    this.text('n-human', String(humans))
    this.text('n-zombie', String(zombies))
  }

  setWave(fraction: number | null): void {
    const el = $('wave-progress')
    el.hidden = fraction === null
    if (fraction !== null) el.style.transform = `scaleX(${Math.max(0,Math.min(1,fraction))})`
  }

  setPower(info: PlayerInfo, cap: number, fixedBonus: number): void {
    const key = [info.team, info.side, info.heroId, info.bonus, cap, info.eliminated, fixedBonus].join('/')
    if (this.last.power === key) return
    this.last.power = key
    this.root.classList.toggle('hero', info.hero)
    this.root.dataset.hero = info.heroId
    this.root.classList.toggle('eliminated', info.eliminated)
    $('power').hidden = info.team !== HUMAN || !!info.side
    this.text('label-human', info.side ? (info.side === 'blue' ? '蓝队 · 我' : '蓝队') : '人类')
    this.text('label-zombie', info.side ? (info.side === 'red' ? '红队 · 我' : '红队') : '感染体')
    $('hero-badge').hidden = !info.hero
    this.text('boost-value', `+${info.bonus}%`)
    this.text('boost-max', cap===0 ? '已关闭' : info.bonus >= cap ? '已满' : `上限 +${cap}%`)
    $('weapon-boost').hidden = fixedBonus === 0
    if (fixedBonus) this.text('weapon-boost', `本枪另加 +${fixedBonus}%`)
    $('boost-bar').style.width = `${100 * info.bonus / Math.max(1, cap)}%`
  }

  setSpectating(eliminated: boolean, name?: string, noTarget = '等待队友重生'): void {
    $('spectating').hidden = !eliminated
    if (eliminated) this.text('spectator-target', name ? `观战  ${name}　·　空格切换队友` : noTarget)
  }

  medal(now: number, kind: MedalKind, head: boolean, eliminated: boolean): number {
    // 延续原本的 4.6 秒连杀窗口。感染单独计连击，不增加击杀数。
    const infection = kind === 'infect'
    const same = infection === (this.streak.dataset.kind === 'infect')
    this.chain = same && now < this.streakUntil + 3 ? this.chain + 1 : 1
    this.streakUntil = now + 1.6
    this.streak.dataset.kind = kind
    this.streak.dataset.chain = String(this.chain)
    this.streak.classList.toggle('head', head)
    const result = eliminated ? '淘汰' : '击杀'
    this.text('medal-result', head ? '爆头' + result : eliminated ? '彻底淘汰' : medalTitles[kind])
    this.text('medal-chain', this.chain === 1 ? '' : infection ? '×' + this.chain : this.chain + ' 连杀')
    if (this.streak.hidden) this.streak.hidden = false
    else for (const a of this.streak.getAnimations({ subtree: true })) a.currentTime = 0
    return this.chain
  }

  clearMedal(): void {
    this.streak.hidden = true
    this.streakUntil = this.chain = 0
  }

  showingMedal(now: number): boolean {
    return now < this.streakUntil
  }

  setRespawn(seconds: number): void {
    $('respawn').hidden = seconds <= 0
    if (seconds > 0) this.text('respawn', `你被击倒了 · ${Math.ceil(seconds)} 秒后重生`)
  }

  setHint(text: string): void {
    this.text('hint', text)
  }

  setInteraction(action:string, progress=0): void {
    const box = $('bomb-action')
    box.hidden = !action
    if (!action) return
    const title = box.querySelector('strong')!
    if (title.textContent !== action) title.textContent = action
    box.querySelector('i')!.style.transform = `scaleX(${Math.min(1,Math.max(0,progress))})`
  }

  setNet(text: string): void {
    this.text('net', text)
  }

  showBanner(main: string, sub: string, color: 'red' | 'green' | 'blue' | 'gold' | '', seconds: number, now: number): void {
    this.banner.className = `on ${color}`
    this.banner.querySelector('.main')!.textContent = main
    this.banner.querySelector('.sub')!.textContent = sub
    this.bannerUntil = now + seconds
  }

  /** 右上角的击杀 / 感染信息。 */
  feed(left: string, leftTeam: number, verb: string, right: string, rightTeam: number): void {
    const box = $('feed')
    const row = document.createElement('div')
    const cls = (t: number) => (t === HUMAN ? 'h' : 'z')
    row.innerHTML = `<span class="${cls(leftTeam)}">${esc(left)}</span><span class="x">${esc(verb)}</span><span class="${cls(rightTeam)}">${esc(right)}</span>`
    box.appendChild(row)
    while (box.children.length > 6) box.firstElementChild!.remove()
    window.setTimeout(() => row.remove(), 6000)
  }

  hitmarker(head: boolean, now: number): void {
    this.hitUntil = now + 0.16
    this.hitmarkerEl.classList.toggle('head', head)
  }

  damageNumber(x: number, y: number, amount: number, head: boolean): void {
    const el = document.createElement('span')
    el.textContent = String(amount)
    if (head) el.className = 'head'
    $('dmgnums').appendChild(el)
    this.dmg.push({ el, life: 0.8, x: x + (Math.random() - 0.5) * 30, y })
  }

  hurtFlash(strength: number, direction?: number): void {
    this.hurt = Math.min(1, this.hurt + strength)
    this.hurtDirection = direction ?? null
  }

  scoreboard(visible: boolean, title: string, players: PlayerInfo[], myId: number, zombieNames: Record<string, string>, ranks?: Map<number,number>): void {
    const el = $('scoreboard')
    el.hidden = !visible
    if (!visible) return
    const key = title + players.map(p => [p.id, ranks?.get(p.id), p.playerId, p.level, p.team, p.side, p.deaths, p.alive, p.kills, p.infects, p.score, p.zc,
      p.bonus, p.hero, p.eliminated, p.mother].join('/')).join()
    if (this.last.sb === key) return
    this.last.sb = key
    this.text('sb-title', title)
    const tdm = !!players[0]?.side
    this.text('sb-status', tdm ? '状态' : '累计增伤')
    this.text('sb-deaths', tdm ? '阵亡' : '感染')
    const sorted = [...players].sort((a, b) => b.score - a.score || a.id - b.id)
    let rank = 0
    $('sb-body').innerHTML = sorted.map((p, index) => {
      if (!index || p.score !== sorted[index - 1].score) rank = index + 1
      const team = p.side === 'blue' ? '<span class="h">蓝队</span>' : p.side === 'red' ? '<span class="z">红队</span>'
        : p.eliminated ? '<span class="z">已淘汰</span>'
        : p.hero ? '<span class="gold">★ 人类英雄</span>'
        : p.team === HUMAN ? '<span class="h">人类</span>'
        : `<span class="z">${p.mother ? '母体·' : ''}${esc(zombieNames[p.zc] ?? '丧尸')} Lv.${p.level}</span>`
      const bonus = p.side ? (p.alive ? '存活' : '阵亡') : p.team === HUMAN ? `+${p.bonus}%` : '—'
      const cls = [p.id === myId ? 'me' : '', p.alive ? '' : 'dead'].join(' ')
      return `<tr class="${cls}"><td>${ranks?.get(p.id) ?? rank}</td><td>${esc(p.name)}${p.bot ? ' <small style="opacity:.5">机器人</small>' : ''}</td><td>${p.bot ? '' : '#'}${esc(p.playerId)}</td><td>${team}</td><td>${bonus}</td><td>${p.kills}</td><td>${p.side ? p.deaths : p.infects}</td><td>${p.score}</td></tr>`
    }).join('')
  }

  update(dt: number, now: number, yaw: number): void {
    if (this.guardTime > 0) {
      this.guardTime = Math.max(0, this.guardTime - dt)
      if (!this.guardTime) this.guardNotice.hidden = true
    }
    if (this.bannerUntil && now > this.bannerUntil) {
      this.bannerUntil = 0
      this.banner.classList.remove('on')
    }
    this.hitmarkerEl.style.opacity = now < this.hitUntil ? '1' : '0'
    if (this.hurt > 0) {
      this.hurt = Math.max(0, this.hurt - dt * 0.95)
      this.vignette.style.opacity = this.hurt.toFixed(2)
      const el = $('direction')
      el.hidden = this.hurtDirection === null || !this.hurt
      if (this.hurtDirection !== null) el.style.transform = `rotate(${this.hurtDirection+yaw}rad)`
    }
    if (!this.streak.hidden && !this.showingMedal(now)) this.streak.hidden = true
    for (let i = this.dmg.length - 1; i >= 0; i--) {
      const d = this.dmg[i]
      d.life -= dt
      if (d.life <= 0) {
        d.el.remove()
        this.dmg.splice(i, 1)
        continue
      }
      d.y -= dt * 46
      d.el.style.transform = `translate(${d.x.toFixed(0)}px, ${d.y.toFixed(0)}px) translate(-50%, -50%)`
      d.el.style.opacity = Math.min(1, d.life * 2.5).toFixed(2)
    }
  }

  reset(): void {
    this.last = {}
    this.clearGuard()
    this.hitUntil = 0
    this.clearMedal()
    $('direction').hidden = true
    $('feed').innerHTML = ''
    for (const d of this.dmg) d.el.remove()
    this.dmg.length = 0
    this.banner.classList.remove('on')
    this.bannerUntil = 0
    this.hurt = 0
    this.vignette.style.opacity = '0'
    this.setScope('')
    this.setInteraction('')
    this.setReload(null)
    this.setRespawn(0)
    $('scoreboard').hidden = true
  }
}
