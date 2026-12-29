// 战斗录音和设计音打包成一条音轨，进房时异步解码一次。技能与界面音由 Web Audio 合成。
import type * as THREE from 'three'
import type { MedalKind } from './hud'
import bankUrl from './audio/combat.mp3'
import { cues } from './audio/cues'

type Cue = keyof typeof cues
const shots: Record<string, readonly Cue[]> = {
  leilong:['pulse','carbineB'], chilong:['heavy'], longya:['knife'],
  rifle: ['rifle', 'rifleB', 'rifleC'], smg: ['smg', 'smgB', 'smgC'], mg: ['mg', 'mgB', 'mgC'],
  carbine: ['carbine', 'carbineB', 'carbineC'], auto: ['auto', 'autoB', 'autoC'],
  shotgun: ['shotgun'], sniper: ['sniper'], pulse: ['pulse'], dmr: ['dmr'],
  yanlong: ['yanlong'], tianlong: ['tianlong'], pistol: ['pistol'], heavy: ['heavy'], knife: ['knife'],
}
const boots = ['step0', 'step1', 'step2', 'step3'] as const
const pads = ['pad0', 'pad1', 'pad2', 'pad3'] as const
const snarls = ['snarl', 'growl', 'grit'] as const
const vary = (spread: number) => 1 + (Math.random() * 2 - 1) * spread

export class Sound {
  private ctx: AudioContext | null = null
  private master: GainNode | null = null
  private combat!: GainNode
  private feedback!: GainNode
  private reloadBus?: GainNode
  private medalBus?: GainNode
  private noise: AudioBuffer | null = null
  private bank?: AudioBuffer
  private loading?: Promise<void>
  private volume = 0.6
  private lastTake = new Map<readonly Cue[], number>()
  private listener = { x: 0, y: 0, z: 0 }

  /** 浏览器规定：必须在用户点击之后才能开始出声。 */
  resume(): void {
    if (!this.ctx) {
      const ctx = new AudioContext({ latencyHint: 'interactive' })
      this.ctx = ctx
      const comp = ctx.createDynamicsCompressor()
      comp.threshold.value = -11
      comp.knee.value = 9
      comp.ratio.value = 10
      comp.attack.value = .002
      comp.release.value = .14
      this.combat = ctx.createGain()
      this.feedback = ctx.createGain()
      this.combat.connect(comp)
      this.feedback.connect(comp)
      this.master = ctx.createGain()
      this.master.gain.value = this.volume
      comp.connect(this.master).connect(ctx.destination)
      this.noise = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate)
      const data = this.noise.getChannelData(0)
      for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1
    }
    if (this.ctx.state === 'suspended') void this.ctx.resume()
  }

  ready(): Promise<void> {
    const ctx = this.ctx
    if (!ctx) return Promise.resolve()
    return this.loading ??= fetch(bankUrl)
      .then(response => {
        if (!response.ok) throw new Error(String(response.status))
        return response.arrayBuffer()
      })
      .then(bytes => ctx.decodeAudioData(bytes))
      .then(buffer => { this.bank = buffer })
      .catch(error => {
        this.loading = undefined
        console.warn('战斗音效未加载，暂用合成音', error)
      })
  }

  setVolume(v: number): void {
    this.volume = Math.max(0, Math.min(v, 1))
    if (this.master) this.master.gain.value = this.volume
  }

  /** 每种动作独立选取不同录音，避免连续两次取到同一个片段。 */
  private pick(takes: readonly Cue[]): Cue {
    if (takes.length === 1) return takes[0]
    const prev = this.lastTake.get(takes)
    const next = prev === undefined ? 0 : (prev + 1 + Math.floor(Math.random() * (takes.length - 1))) % takes.length
    this.lastTake.set(takes, next)
    return takes[next]
  }

  /** 每次只创建声源和音量节点。start 的时长是原音轨中的秒数，变调不会串到后一段。 */
  private play(dest: AudioNode, key: Cue, level: number, rate = 1, delay = 0): boolean {
    if (!this.bank) return false
    const ctx = this.ctx!
    const src = ctx.createBufferSource()
    src.buffer = this.bank
    src.playbackRate.value = rate
    const gain = ctx.createGain()
    gain.gain.value = level
    src.connect(gain).connect(dest)
    const [start, duration] = cues[key]
    src.start(ctx.currentTime + delay, start, duration)
    return true
  }

  setListener(pos: THREE.Vector3, forward: THREE.Vector3): void {
    const ctx = this.ctx
    if (!ctx) return
    this.listener.x = pos.x; this.listener.y = pos.y; this.listener.z = pos.z
    const l = ctx.listener
    if (l.positionX) {
      l.positionX.value = pos.x; l.positionY.value = pos.y; l.positionZ.value = pos.z
      l.forwardX.value = forward.x; l.forwardY.value = forward.y; l.forwardZ.value = forward.z
      l.upX.value = 0; l.upY.value = 1; l.upZ.value = 0
    } else {
      l.setPosition(pos.x, pos.y, pos.z)
      l.setOrientation(forward.x, forward.y, forward.z, 0, 1, 0)
    }
  }

  /** 声音的出口：给了位置就是 3D 音（有方位、越远越小），没给就是贴在耳边的 UI 音。 */
  private out(pos?: THREE.Vector3 | null, ref = 5): AudioNode | null {
    if (!this.ctx || !this.volume) return null
    if (!pos) return this.combat
    const p = this.ctx.createPanner()
    p.panningModel = 'equalpower'
    p.distanceModel = 'inverse'
    p.refDistance = ref
    p.rolloffFactor = 1.3
    p.maxDistance = 120
    p.positionX.value = pos.x; p.positionY.value = pos.y; p.positionZ.value = pos.z
    // 远处的声音削弱高频，让近处动作与自己的反馈更清楚。
    const distance = Math.hypot(pos.x - this.listener.x, pos.y - this.listener.y, pos.z - this.listener.z)
    if (distance > 8) {
      const filter = this.ctx.createBiquadFilter()
      filter.type = 'lowpass'
      filter.frequency.value = Math.max(1350, 92000 / distance)
      filter.Q.value = -.8
      p.connect(filter).connect(this.combat)
    } else p.connect(this.combat)
    return p
  }

  private burst(dest: AudioNode, when: number, dur: number, gain: number,
                filter: BiquadFilterType, freq: number, freqEnd?: number, q = 0.8): void {
    const ctx = this.ctx!
    const src = ctx.createBufferSource()
    src.buffer = this.noise
    src.loopStart = Math.random() * 0.5
    src.loop = true
    const f = ctx.createBiquadFilter()
    f.type = filter
    f.Q.value = q
    f.frequency.setValueAtTime(freq, when)
    if (freqEnd) f.frequency.exponentialRampToValueAtTime(freqEnd, when + dur)
    const g = ctx.createGain()
    g.gain.setValueAtTime(0.0001, when)
    g.gain.exponentialRampToValueAtTime(gain, when + 0.004)
    g.gain.exponentialRampToValueAtTime(0.0001, when + dur)
    src.connect(f).connect(g).connect(dest)
    src.start(when, Math.random() * 0.4)
    src.stop(when + dur + 0.02)
  }

  private tone(dest: AudioNode, when: number, dur: number, gain: number, type: OscillatorType,
               freq: number, freqEnd?: number, attack = 0.005): OscillatorNode {
    const ctx = this.ctx!
    const o = ctx.createOscillator()
    o.type = type
    o.frequency.setValueAtTime(freq, when)
    if (freqEnd) o.frequency.exponentialRampToValueAtTime(freqEnd, when + dur)
    const g = ctx.createGain()
    g.gain.setValueAtTime(0.0001, when)
    g.gain.exponentialRampToValueAtTime(gain, when + attack)
    g.gain.exponentialRampToValueAtTime(0.0001, when + dur)
    o.connect(g).connect(dest)
    o.start(when)
    o.stop(when + dur + 0.02)
    return o
  }

  menu(id:string):void{
    if(!this.ctx||!this.volume)return
    const t=this.ctx.currentTime
    const notes=id==='prize'?[392,493.88,587.33,783.99,1174.66,1568]:id==='buy'?[523,784,1046]:[720]
    const click=id==='click'
    for(const [i,f] of notes.entries()){
      const at=t+i*(id==='buy'?.063:.092)
      this.tone(this.feedback,at,click?.055:.62,click?.052:.092,'sine',f,click?520:f*.999)
      if(!click)this.tone(this.feedback,at+.026,.36,.027,'triangle',f*2.01,f*2)
    }
    if(id==='prize'){
      this.burst(this.feedback,t,.7,.13,'bandpass',550,6300,.75)
      this.tone(this.feedback,t+.31,1.12,.16,'sine',196,98,.045)
    }
  }

  dragonBurst(pos: THREE.Vector3 | null): void {
    const dest = this.out(pos, 7)
    if (!dest) return
    if (!this.play(dest, 'dragon', .47, vary(.045))) this.tone(dest, this.ctx!.currentTime, .42, .39, 'sine', 144, 32)
  }

  shot(weapon: string, pos?: THREE.Vector3 | null): void {
    const dest = this.out(pos, weapon === 'knife' || weapon === 'longya' ? 3.5 : 6)
    if (!dest) return
    const t = this.ctx!.currentTime
    if (weapon === 'guardian' || weapon === 'dash' || weapon === 'overdrive') {
      const ice = weapon === 'dash', star = weapon === 'overdrive'
      const pitch = ice ? 740 : star ? 392 : 147
      const dur = star ? .16 : .39
      this.play(dest, ice ? 'knife' : star ? 'pulse' : 'strike', pos ? .22 : .37, ice ? .88 : 1.12)
      this.burst(dest,t,dur,.24,'bandpass',pitch*6,pitch*1.3,1.1)
      this.tone(dest,t,dur,.21,'sine',pitch*1.5,pitch*.52)
      this.tone(dest,t+.014,dur*1.3,.075,'triangle',pitch*2,pitch*2.005,.018)
      if (ice) this.tone(dest,t+.06,.49,.055,'sine',2217,1478)
      return
    }
    const key = this.pick(shots[weapon] ?? shots.rifle)
    const level = pos ? .32 : key === 'knife' ? .38 : .62
    if (this.play(dest, key, level, vary(key === 'knife' ? .07 : .035))) return
    this.burst(dest, t, .19, level, 'lowpass', 4600, 650)
    this.tone(dest, t, .14, level * .65, 'sine', 158, 50, .002)
  }

  swing(hit: boolean, heavy: boolean, gain: number): void {
    const dest = this.out()
    if (!dest || !hit) return
    if (!this.play(dest, 'strike', gain * .48, heavy ? .76 : vary(.07))) {
      this.tone(dest, this.ctx!.currentTime, .14, gain * .5, 'sine', heavy ? 136 : 252, 50)
    }
  }

  empty(): void {
    const dest = this.out()
    if (dest && !this.play(dest, 'click', .42, vary(.04))) this.burst(dest, this.ctx!.currentTime, .03, .25, 'highpass', 3500)
  }

  cancelReload(): void {
    this.reloadBus?.disconnect()
    this.reloadBus = undefined
  }

  reload(dur: number): void {
    this.cancelReload()
    const dest = this.out()
    if (!dest) return
    const bus = this.reloadBus = this.ctx!.createGain()
    bus.connect(dest)
    const rate = vary(.055)
    for (const [key, at] of [['release', .09], ['insert', .54], ['lock', .81]] as const) {
      if (!this.play(bus, key, .45, rate, dur * at)) {
        this.burst(bus, this.ctx!.currentTime + dur * at, .082, .3, 'bandpass', 2300, 940, 2)
      }
    }
  }

  switchWeapon(): void {
    this.cancelReload()
    const dest = this.out()
    if (dest && !this.play(dest, 'equip', .33, vary(.08))) this.burst(dest, this.ctx!.currentTime, .13, .2, 'bandpass', 1500, 700)
  }

  step(zombie: boolean, pos?: THREE.Vector3 | null): void {
    const dest = this.out(pos, 3)
    if (!dest) return
    const level = pos ? .31 : .16
    if (!this.play(dest, this.pick(zombie ? pads : boots), level, vary(.085))) {
      this.burst(dest, this.ctx!.currentTime, .1, level, 'lowpass', zombie ? 350 : 610, 150)
    }
  }

  land(strength: number): void {
    const dest = this.out()
    if (dest && !this.play(dest, 'land', Math.min(.53, strength * .04), vary(.06))) {
      this.tone(dest, this.ctx!.currentTime, .1, .27, 'sine', 90, 45)
    }
  }

  claw(pos?: THREE.Vector3 | null): void {
    const dest = this.out(pos, 4)
    if (dest && !this.play(dest, 'claw', .38, vary(.1))) this.burst(dest, this.ctx!.currentTime, .2, .5, 'bandpass', 500, 2600)
  }

  growl(pos?: THREE.Vector3 | null, big = false): void {
    const dest = this.out(pos, 5)
    if (!dest) return
    if (!this.play(dest, big ? 'roar' : this.pick(snarls), big ? .56 : .37, vary(.09))) {
      this.burst(dest, this.ctx!.currentTime, .75, .49, 'bandpass', 590, 120)
    }
  }

  fall(pos: THREE.Vector3): void {
    const dest = this.out(pos, 4)
    if (dest) this.play(dest, 'fall', .26, vary(.14))
  }

  infect(pos?: THREE.Vector3 | null): void {
    const dest = this.out(pos, 6)
    if (dest && !this.play(dest, 'turn', pos ? .31 : .57, vary(.045))) {
      this.tone(dest, this.ctx!.currentTime, .7, .3, 'triangle', 520, 110, .02)
    }
  }

  hitmarker(head: boolean): void {
    if (!this.ctx || !this.volume) return
    if (!this.play(this.feedback, head ? 'head' : 'hit', head ? .72 : .65, vary(.04))) {
      this.tone(this.feedback, this.ctx.currentTime, .06, .19, 'triangle', head ? 2100 : 1300)
    }
  }

  medal(kind: MedalKind, head: boolean, chain: number): void {
    if (!this.ctx || !this.volume) return
    const t = this.ctx.currentTime
    // 让战场声短暂退后，保留脚步方位。范围伤害同一刻多杀只突出最后一枚。
    const gain = this.combat.gain
    gain.cancelScheduledValues(t)
    gain.setTargetAtTime(.57, t, .012)
    gain.setTargetAtTime(1, t + .16, .094)
    this.medalBus?.gain.setTargetAtTime(0, t, .007)
    const bus = this.medalBus = this.ctx.createGain()
    bus.connect(this.feedback)
    const tier = Math.min(4, Math.max(0, chain - 1))
    const pitch = 2 ** ([0, 2, 4, 5, 7][tier] / 12)
    if (!this.play(bus, kind, .66, pitch)) {
      this.tone(bus, t, .28, .27, 'sine', 523 * pitch)
      this.tone(bus, t + .07, .31, .2, 'sine', 784 * pitch)
    }
    if (head) this.play(bus, 'glint', .29, 1, .015)
    if (tier >= 2) this.tone(bus, t + .195, .47, .113, 'sine', 1046 * pitch, 1046 * pitch, .012)
  }

  hurt(): void {
    const dest = this.out()
    if (dest && !this.play(dest, 'hurt', .49, vary(.09))) this.tone(dest, this.ctx!.currentTime, .13, .45, 'sine', 130, 60)
  }

  ability(id: string, pos?: THREE.Vector3 | null): void {
    const dest = this.out(pos, 6)
    if (!dest) return
    const t = this.ctx!.currentTime
    if (id === 'blink') {
      // 短促破风与双音尾声，给下一次挥刀留出空间。
      this.burst(dest, t, .16, .31, 'bandpass', 3900, 310, 1.5)
      this.tone(dest, t, .12, .18, 'sine', 340, 82)
      this.tone(dest, t + .03, .19, .06, 'sine', 1175, 880)
    } else if (id === 'falcon') {
      this.burst(dest, t, .44, .24, 'bandpass', 370, 4800, 1.8)
      this.tone(dest, t, .4, .22, 'sine', 170, 65)
      for (const [i,f] of [440, 587, 880, 1175].entries()) {
        this.tone(dest, t + .05 * i, .47, .14 - i * .02, 'triangle', f * .94, f, .014)
      }
    } else if (id==='dash' || id==='overdrive' || id==='guardian') {
      const ice=id==='dash', star=id==='overdrive'
      const chord=ice?[880,1318,1760,2217]:star?[220,329.63,415.3,622.25]:[293.66,440,587.33,739.99]
      chord.forEach((f,i)=>{
        const at=t+i*(star?.068:.031)
        this.tone(dest,at,ice?.42:.68,.19-i*.027,'sine',f*(star?.8:1.01),f,.015)
        this.tone(dest,at,.24,.048,'triangle',f*2.01,f*2,.004)
      })
      this.burst(dest,t,.32,.24,'bandpass',ice?870:190,ice?6200:1350,1.4)
      this.tone(dest,t,.34,.25,'sine',star?240:150,star?56:83)
    } else if (id === 'hook') {
      this.burst(dest, t, .3, .48, 'bandpass', 600, 4200, 2)
      this.tone(dest, t, .22, .21, 'triangle', 400, 1380)
    } else if (id === 'frenzy' || id === 'brute') {
      this.growl(pos, true)
      this.tone(dest, t, .52, .17, 'triangle', 90, 165, .05)
    } else if (id === 'leap') {
      this.burst(dest, t, 0.35, 0.5, 'bandpass', 400, 1800, 1.2)
    } else if (id === 'ironhide') {
      this.play(dest, 'lock', .44, .73)
      this.tone(dest, t, .5, .18, 'triangle', 620, 600)
      this.tone(dest, t, 0.5, 0.15, 'sine', 930, 900)
      this.burst(dest, t, 0.08, 0.5, 'highpass', 2000)
    } else {
      this.burst(dest, t, 0.6, 0.3, 'bandpass', 2400, 300, 2)
    }
  }

  beep(high = false): void {
    const dest = this.out()
    if (dest) this.tone(dest, this.ctx!.currentTime, high ? 0.5 : 0.12, 0.2, 'sine', high ? 880 : 660)
  }

  horn(): void {
    const dest = this.out()
    if (!dest) return
    const t = this.ctx!.currentTime
    this.play(dest, 'strike', .31, .6)
    for (const f of [110, 165, 220.5]) {
      this.tone(dest, t, 1.65, .16, 'triangle', f * .94, f, .063)
      this.tone(dest, t + .04, 1.49, .058, 'sine', f * 2.01, f * 2, .095)
    }
  }

  jingle(win: boolean): void {
    const dest = this.out()
    if (!dest) return
    const t = this.ctx!.currentTime
    const notes = win ? [523, 659, 784, 1047] : [392, 330, 262, 196]
    notes.forEach((f, i) => {
      this.tone(dest, t + i * .16, .65, .14, 'sine', f)
      this.tone(dest, t + i * .16, .86, .068, 'triangle', f / 2)
    })
  }
}
