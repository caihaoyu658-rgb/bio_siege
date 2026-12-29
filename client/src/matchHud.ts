import type { Input } from './input'
import { bladeNames } from './heroBlades'
import type { PlayerInfo, RoundMsg, Rules } from './types'
import './matchHud.css'

const $ = (id: string) => document.getElementById(id)!
const html = (value: string) => value.replace(/[&<>"']/g, c => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;' }[c]!))
const sides: Record<string,string> = {human:'人类',zombie:'感染体',red:'红队',blue:'蓝队',draw:'平局'}
const events: Record<string,string> = {damage:'对感染体伤害',kill:'击杀',elimination:'淘汰',infect:'感染',heroDamage:'对英雄伤害',heroKill:'击败英雄',win:'胜利',survive:'存活'}

export function playerLabel(p: PlayerInfo | undefined): string {
  if (!p) return '未知玩家'
  return (p.name.length > 9 ? p.name.slice(0,8)+'…' : p.name) + (p.bot ? ' · ' : ' #') + p.playerId
}

const breakdown = (items: Record<string,number>) => Object.entries(items)
  .filter(([,v])=>v).map(([k,v])=>html(events[k]??k)+' +'+v).join('　') || '暂无积分'

interface Result {
  n: number; rounds: number; winner: string; final: boolean; played: number; rank: number
  wallet: boolean; failed: boolean; balance?: {coins:number;points:number}
  history: {n:number; side:string; winner:string; valid:boolean; score:number; heroId:string; contributions:Record<string,number>}[]
  board: {id:number; name:string; playerId:string; rank:number; score:number; bot:boolean; left:boolean; contributions:Record<string,number>}[]
  reward: {roundCoins:number;roundPoints:number;coins:number;points:number;totalCoins:number;totalPoints:number;multiplier:number}
}

export class MatchHud {
  choosing = false
  owned: string[] = []
  sources: Record<string,string> = {}
  ranks = new Map<number,number>()
  private ended = false
  private lastChoice = ''
  private lastState = ''
  private lastProgress = -1
  private dialog = document.createElement('dialog')
  private reportLinks: HTMLButtonElement[] = []

  constructor() {
    $('hud').insertAdjacentHTML('beforeend', `
      <div id="identity-tag"></div><div id="battle-series" hidden></div>
      <div id="hero-select" hidden></div><div id="skill-meter" hidden></div>
      <div id="round-receipt" hidden></div>`)
    document.querySelector('#spectating b')!.textContent = '本局已淘汰 · 下局回归'
    document.querySelector('#scoreboard th')!.insertAdjacentHTML('beforebegin','<th>名次</th>')
    document.querySelector('#scoreboard th:nth-child(2)')!.insertAdjacentHTML('afterend','<th>玩家 ID</th>')
    this.dialog.id = 'match-report'
    document.body.append(this.dialog)
    for (const menu of ['pause','waiting']) {
      const b = document.createElement('button')
      b.textContent = '查看战报与奖励'
      b.className = 'ghost'
      b.hidden = true
      b.onclick = () => this.dialog.showModal()
      this.reportLinks.push(b)
      $(menu).querySelector('[data-leave]')!.before(b)
    }
    this.dialog.onclick = async e => {
      const button = (e.target as Element).closest('button')
      if (!button) return
      const uid = button.dataset.uid
      if (!uid) return this.dialog.close()
      try {
        await navigator.clipboard.writeText(uid)
        button.textContent = '已复制'
      } catch {
        const range = new Range()
        range.selectNodeContents(button)
        window.getSelection()?.removeAllRanges()
        window.getSelection()?.addRange(range)
      }
    }
  }

  reset(): void {
    this.choosing = this.ended = false
    this.lastChoice = this.lastState = ''
    this.ranks.clear()
    this.dialog.replaceChildren()
    $('round-receipt').textContent = ''
    this.dialog.close()
    this.reportLinks.forEach(b => b.hidden = true)
    for (const id of ['round-receipt','hero-select','skill-meter','battle-series']) $(id).hidden = true
    $('hud').classList.remove('blinded')
  }

  phase(round: RoundMsg, infection: boolean): void {
    this.ended = round.state === 'ended'
    if (round.state === 'prep') {
      this.lastChoice = this.lastState = ''
      this.ranks.clear()
      $('round-receipt').textContent = ''
    }
    $('round-receipt').hidden = !this.ended || !$('round-receipt').textContent
    const series = $('battle-series')
    series.hidden = !infection || round.state === 'waiting'
    if (!series.hidden) {
      series.textContent = `人类 ${round.wins.human || 0} ∶ ${round.wins.zombie || 0} 感染体  ·  ${round.rounds} 局 ${Math.ceil(round.rounds/2)} 胜`
    }
  }

  choose(input: Input, active: boolean, self: PlayerInfo, rules: Rules, round: RoundMsg, send: (id:string) => void): void {
    if (!active || !self.canTransform) this.choosing = false
    else if (input.take('KeyH')) this.choosing = !this.choosing
    const panel = $('hero-select')
    panel.hidden = !this.choosing
    if (!this.choosing) return
    const list = Object.entries(rules.heroes.classes)
    const key = round.heroHP + '/' + this.owned.join(',') + '/' + round.n
    if (this.lastChoice !== key) {
      this.lastChoice = key
      panel.innerHTML = '<div>选择变身 · 仅限本局一次　 H 收起</div>' + list.map(([id,h],i) => {
        const open = this.owned.includes(id)
        const skill = h.ability
        const benefit = h.blinkEvery ? `轻击 +${skill.bonus}%` :
          skill.shield ? skill.shield+' 护盾' : skill.distance ? skill.distance+' 米' : '+'+(skill.bonus ?? 0)+'% 刀伤'
        return `<article data-hero="${html(id)}" class="${open?'ready':'locked'}"><b>${open?i+1:'×'}</b>
          <strong>${html(h.name)} · ${html(bladeNames[id])}</strong><small>${open ? Math.round(h.hpMul*round.heroHP)+' HP · 刀伤 ×'+h.meleeMul : '未解锁'}</small>
          <span>${open ? 'E ' + html(skill.name) + ' · ' + benefit + (h.blinkEvery ? ' · '+skill.cooldown+'s' : '') : html(this.sources[id] || '未开放')}</span>
          ${open && !h.blinkEvery ? `<span>持续 ${skill.duration} 秒 · 冷却 ${skill.cooldown} 秒</span>` : ''}
          ${open && h.blinkEvery ? `<span>轻击瞬移 · ${h.blinkEvery} 次 → ${skill.blinkEvery} 次</span>` : ''}</article>`
      }).join('')
    }
    list.forEach(([id],i) => {
      if (input.take('Digit'+(i+1)) && this.owned.includes(id)) {
        this.choosing = false
        panel.hidden = true
        send(id)
      }
    })
  }

  status(self: PlayerInfo, rules: Rules, cooldown: number, active: number, shield: number, blind: boolean, blinkCount: number): void {
    const hero = rules.heroes.classes[self.heroId]
    if (hero && self.alive) {
      // 持续期间消耗，进入冷却后再蓄满。只更新进度，避免每帧重建文字。
      const ratio = active > 0 ? active / hero.ability.duration
        : cooldown > 0 ? 1 - cooldown / hero.ability.cooldown : 1
      const progress = Math.round(Math.max(0,Math.min(ratio,1))*100)
      if (progress !== this.lastProgress) {
        this.lastProgress = progress
        $('skill-meter').style.setProperty('--progress',String(progress/100))
      }
    }
    const key = [self.id,self.heroId,self.level,self.team,self.alive,Math.max(0,Math.ceil(cooldown)),Math.max(0,Math.ceil(active)),shield,blind,blinkCount].join('/')
    if (key === this.lastState) return
    this.lastState = key
    $('identity-tag').textContent = playerLabel(self)
    $('hud').classList.toggle('blinded', blind)
    const meter = $('skill-meter')
    meter.hidden = !self.alive || (!hero && !self.team)
    if (hero) {
      const every = active > 0 ? hero.ability.blinkEvery : hero.blinkEvery
      const boost = hero.ability.bonus ? (every ? ' · 轻击 +' : ' · 刀伤 +')+hero.ability.bonus+'%' : ''
      const running = hero.ability.duration < 1 ? '发动中' : Math.ceil(active)+'s'
      const state = active > 0 ? running+(shield?' · 护盾 '+shield:boost) : cooldown > 0 ? '冷却 '+Math.ceil(cooldown)+'s' : 'E 发动'
      meter.classList.toggle('charged', active > 0 || cooldown <= 0)
      meter.textContent = `${hero.name}  ·  ${hero.ability.name}  ·  ${state}`
      if (every) {
        const counter = document.createElement('span')
        counter.className = 'blink-count'
        counter.textContent = blinkCount + 1 === every ? '下次轻击可瞬移' : `轻击 ${blinkCount}/${every} · 瞬移`
        for (let i = 0; i < every; i++) {
          const bar = document.createElement('i')
          if (i < blinkCount) bar.className = 'lit'
          counter.append(bar)
        }
        meter.append(counter)
      }
    } else meter.textContent = '感染等级 Lv.'+self.level + (blind?'  ·  盲怒中 · 听声辨位':'')
  }

  result(m: Result, rules: Rules): void {
    this.ranks.clear()
    for (const p of m.board) this.ranks.set(p.id, p.rank)
    $('round-receipt').hidden = !this.ended
    const r = m.reward
    const last = m.history[m.history.length - 1]
    const summary = m.failed ? '发奖异常 · 请联系开服者' : !m.wallet ? '体验模式 · 不发放货币' :
      m.final ? `本场 +${r.totalCoins} 金币　+${r.totalPoints} 点券` :
      last.valid ? `本局 +${r.roundCoins} 金币　+${r.roundPoints} 点券` : '本局未达到参与门槛'
    const title = m.final ? '整场结束' : `第 ${m.n} 局结算`
    $('round-receipt').textContent = `${title} · 排名 #${m.rank}　${summary}　｜　Esc 查看战报`
    this.dialog.innerHTML = `<header><h2>${title} · ${sides[m.winner]}${m.winner==='draw'?'':'胜利'}</h2><button aria-label="关闭战报">关闭</button></header>
      <h3>${summary}</h3><p>有效参赛 ${m.played} / ${m.n} 局　房间系数 ×${r.multiplier}　个人排名 #${m.rank}</p>
      ${m.wallet && m.final ? `<p>整场排名奖　+${r.coins} 金币　+${r.points} 点券</p>` : ''}
      ${m.balance ? `<p>当前余额　${m.balance.coins} 金币　${m.balance.points} 点券</p>` : ''}
      <div class="round-history">${m.history.map(entry=>`<div>第 ${entry.n} 局 · ${html(rules.heroes.classes[entry.heroId]?.name ?? sides[entry.side])} · ${entry.winner==='draw'?'平':entry.side===entry.winner?'胜':'负'}　
        +${entry.score} 分　${entry.valid ? (m.wallet?'+'+r.roundCoins+' 金币　+'+r.roundPoints+' 点券':''):'未达参与门槛'}<small>${breakdown(entry.contributions)}</small></div>`).join('')}</div>
      <p>点击名次查看积分来源 · 点击真人 ID 复制</p>
      ${m.board.map(p => `<div class="result-row"><details><summary>${p.rank}　${html(p.name)}${p.left ? '（已离场）' : ''} · ${p.score} 分</summary>
        <small>${breakdown(p.contributions)}</small></details>
        ${p.bot ? '人机 · '+html(p.playerId) : `<button data-uid="${html(p.playerId)}">${html(p.playerId)}</button>`}</div>`).join('')}`
    this.reportLinks.forEach(b=>b.hidden=false)
  }
}
