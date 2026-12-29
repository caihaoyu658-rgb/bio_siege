// 只在前台操作期间采样。完整记录留在浏览器，异常指标由 LagReporter 单独筛选。
import type { WebGLRenderer } from 'three'
import type { WelcomeMsg } from './types'
import type { LagReporter } from './lagReports'

export type PerformanceSample = ReturnType<PerformanceLog['summarize']>

const key = 'bioSiege.performance.v1'
const round = (v: number) => Math.round(v * 10) / 10
const peak = (values: number[]) => values.length ? round(Math.max(...values)) : null
const panel = () => document.getElementById('perf')!
type ServerSample = { hz: number; workMs: number; gapMs: number }
type TimerExt = { TIME_ELAPSED_EXT: number; GPU_DISJOINT_EXT: number }

export function lastSummary(): string {
  try { return JSON.parse(localStorage.getItem(key) ?? '{}').summary || '' }
  catch { return '' }
}

export function downloadPerformance(json?: string): boolean {
  if (!json) {
    try { json = localStorage.getItem(key) ?? undefined } catch { return false }
  }
  if (!json) return false
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([json], { type: 'application/json' }))
  a.download = 'bio-siege-' + new Date().toISOString().replaceAll(':', '-') + '.json'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  return true
}

// 每 250ms 最多发起一次 GPU 计时，不等待结果，不支持扩展的浏览器仍可记录其他指标。
class GpuTimer {
  private ext: TimerExt | null
  private query: WebGLQuery | null = null
  private next = 0
  private measuring = false

  constructor(private gl: WebGL2RenderingContext) {
    this.ext = gl.getExtension('EXT_disjoint_timer_query_webgl2')
  }

  begin(now: number, samples: number[]): void {
    const { gl, ext } = this
    if (!ext || now < this.next || gl.isContextLost()) return
    if (this.query) {
      if (!gl.getQueryParameter(this.query, gl.QUERY_RESULT_AVAILABLE)) return
      if (!gl.getParameter(ext.GPU_DISJOINT_EXT)) {
        samples.push(gl.getQueryParameter(this.query, gl.QUERY_RESULT) / 1e6)
      }
      this.clear()
    }
    this.next = now + 250
    this.query = gl.createQuery()
    if (this.query) {
      gl.beginQuery(ext.TIME_ELAPSED_EXT, this.query)
      this.measuring = true
    }
  }

  end(): void {
    if (this.measuring) this.gl.endQuery(this.ext!.TIME_ELAPSED_EXT)
    this.measuring = false
  }

  clear(): void {
    if (this.query) this.gl.deleteQuery(this.query)
    this.query = null
  }
}

function bucket() {
  return { gaps: [] as number[], turns: [] as number[], still: [] as number[], gpu: [] as number[],
    events: [] as {atMs:number; type:string}[],
    maxSnapshotGapMs: 0, maxServerSendGapMs: 0, corrections: 0, maxUpdateMs: 0, maxSubmitMs: 0,
    maxDrawCalls: 0, maxTriangles: 0, programAdds: 0 }
}

export class PerformanceLog {
  private started = performance.now()
  private gpu: GpuTimer
  private meta
  private rows: ReturnType<PerformanceLog['summarize']>[] = []
  private data = bucket()
  private inputEvents: { atMs: number; type: string }[] = []

  // 与帧采样分开存放，切到后台或最后一帧尚未采样时也能看清先后顺序。
  private inputChange = (e: Event): void => {
    const type = e.type === 'pointerlockchange' ? (document.pointerLockElement ? 'pointer-lock' : 'pointer-unlock')
      : e.type === 'fullscreenchange' ? (document.fullscreenElement ? 'fullscreen' : 'exit-fullscreen')
      : e.type === 'visibilitychange' ? document.visibilityState : e.type
    this.inputEvents.push({ atMs: Math.round(performance.now() - this.started), type })
    if (this.inputEvents.length > 40) this.inputEvents.shift()
  }
  private server?: ServerSample
  private snapAt = 0
  private sentAt = 0
  private last = 0
  private turning = false
  private programs = 0
  private renderStart = 0
  private lastRtt = 0
  private activeSince = 0
  private pingMs: number | null = null
  private players = 0
  private phase = ''
  private worst = { gapMs: 0, updateMs: 0, submitMs: 0, turning: false, atMs: 0 }
  private updateMs = 0
  private submitMs = 0

  constructor(private renderer: WebGLRenderer, welcome: WelcomeMsg,
              private reporter: LagReporter, private settings: {smooth: boolean}) {
    const gl = renderer.getContext() as WebGL2RenderingContext
    this.gpu = new GpuTimer(gl)
    this.programs = renderer.info.programs?.length ?? 0
    this.meta = { startedAt: new Date().toISOString(), map: welcome.map.id, mode: welcome.room.mode,
      tickRate: welcome.rules.tickRate, snapshotRate: welcome.rules.snapshotRate,
      gpuTimer: !!gl.getExtension('EXT_disjoint_timer_query_webgl2') }
    this.players = welcome.players.length
    this.phase = welcome.round.state
    panel().hidden = true
    document.getElementById('perf-text')!.textContent = '采样中…'
    document.getElementById('perf-hint')!.textContent = ''
    document.getElementById('perf-bars')!.replaceChildren()
    for (const type of ['focus', 'blur']) window.addEventListener(type, this.inputChange)
    for (const type of ['pointerlockchange', 'pointerlockerror', 'fullscreenchange', 'visibilitychange']) {
      document.addEventListener(type, this.inputChange, true)
    }
    window.addEventListener('pagehide', this.pause)
    window.addEventListener('blur', this.pause)
    document.addEventListener('visibilitychange', this.pause)
  }

  toggle(): void { panel().hidden = !panel().hidden }
  serverTick(sample: ServerSample): void { if (this.last) this.server = sample }
  pong(sentMs: number): void {
    if (this.last && sentMs >= this.activeSince) this.pingMs = round(performance.now() - sentMs)
  }
  corrected(): void { if (this.last) this.data.corrections++ }
  mark(type: 'infected' | 'hurt' | 'hero' | 'round' | 'respawn'): void {
    if (this.last && this.data.events.length < 16) {
      this.data.events.push({ atMs: Math.round(performance.now() - this.started), type })
    }
  }

  snapshot(time: number): void {
    if (!this.last) return
    const now = performance.now()
    if (this.sentAt) {
      this.data.maxSnapshotGapMs = Math.max(this.data.maxSnapshotGapMs, round(now - this.snapAt))
      this.data.maxServerSendGapMs = Math.max(this.data.maxServerSendGapMs, round(time * 1000 - this.sentAt))
    }
    this.snapAt = now
    this.sentAt = time * 1000
  }

  begin(now: number, active: boolean, turning: boolean, players: number, phase: string, rtt: number): void {
    if (!active || document.hidden || !document.hasFocus()) {
      if (this.last) this.pause()
      return
    }
    // 间隔对应上一帧的工作，不能拿下一帧的耗时解释上一帧的停顿。
    if (this.last) {
      const gap = now - this.last
      const d = this.data
      d.gaps.push(gap)
      const group = this.turning ? d.turns : d.still
      group.push(gap)
      if (gap > this.worst.gapMs) {
        this.worst = { gapMs: gap, atMs: Math.round(this.last - this.started), turning: this.turning,
          updateMs: round(this.updateMs), submitMs: round(this.submitMs) }
      }
      if (now - this.windowStart >= 1000) this.flush(true)
    }
    // 从恢复操作开始计时，首个快照一直未到时也能识别网络停顿。
    if (!this.last) this.snapAt = this.activeSince = now
    if (!this.last || !this.data.gaps.length) this.windowStart = now
    this.last = now
    this.lastRtt = round(rtt * 1000)
    this.turning = turning
    this.players = players
    this.phase = phase
  }

  private windowStart = 0

  beforeDraw(): void {
    if (!this.last) return
    this.renderStart = performance.now()
    this.gpu.begin(this.renderStart, this.data.gpu)
  }

  afterDraw(): void {
    if (!this.last) return
    this.gpu.end()
    const info = this.renderer.info
    this.updateMs = this.renderStart - this.last
    this.submitMs = performance.now() - this.renderStart
    const d = this.data
    d.maxUpdateMs = Math.max(d.maxUpdateMs, round(this.updateMs))
    d.maxSubmitMs = Math.max(d.maxSubmitMs, round(this.submitMs))
    d.maxDrawCalls = Math.max(d.maxDrawCalls, info.render.calls)
    d.maxTriangles = Math.max(d.maxTriangles, info.render.triangles)
    const count = info.programs?.length ?? 0
    d.programAdds += Math.max(0, count - this.programs)
    this.programs = count
  }

  private summarize() {
    const { gaps, turns, still, gpu, ...stats } = this.data
    const ms = gaps.reduce((a,b) => a+b, 0)
    gaps.sort((a,b) => a-b)
    const canvas = this.renderer.domElement
    const gpuMs = peak(gpu)
    const p95 = round(gaps[Math.ceil(gaps.length * 0.95)-1])
    const worst = { ...this.worst, gapMs: round(this.worst.gapMs) }
    const now = performance.now()
    const snapAgeMs = this.snapAt ? round(now - this.snapAt) : null
    const hint =
      worst.submitMs > 16 && stats.programAdds ? '渲染变慢 · 新着色程序' :
      worst.updateMs > 16 ? '客户端更新耗时偏高' :
      worst.submitMs > 16 ? '渲染提交耗时偏高' :
      (gpuMs ?? 0) > 16.7 ? 'GPU 采样耗时偏高' :
      (this.server?.gapMs ?? 0) > 2000 / this.meta.tickRate ? '服务端更新间隔偏长' :
      worst.gapMs > 33.3 ? '有慢帧 · 检查帧间等待' :
      Math.max(stats.maxSnapshotGapMs, snapAgeMs ?? 0) > 3000 / this.meta.snapshotRate ? '位置更新间隔偏长' :
      this.lastRtt > 100 ? '网络延迟偏高' : p95 > 18 ? '帧间隔偏长' : '采样正常'
    return { atMs: Math.round(now - this.started), phase: this.phase, players: this.players,
      width: canvas.width, height: canvas.height, frames: gaps.length, fps: round(1000 * gaps.length / ms),
      p95Ms: p95, worst, over33ms: gaps.filter(g => g > 1000/30).length,
      turnFrames: turns.length, turnPeakMs: peak(turns), stillPeakMs: peak(still),
      gpuPeakMs: gpuMs, gpuSamples: gpu.length, rttMs: this.lastRtt || null, snapAgeMs,
      server: this.server ?? null, ...stats, hint }
  }

  private flush(complete = false): void {
    if (!this.data.gaps.length) return
    const row = this.summarize()
    this.rows.push(row)
    if (this.rows.length > 120) this.rows.shift()
    this.data = bucket()
    this.worst.gapMs = 0
    if (complete) this.reporter.record(this.meta, this.settings.smooth, row, this.pingMs)
    this.pingMs = null
    const bars = document.getElementById('perf-bars')!
    const bar = document.createElement('i')
    bar.style.height = Math.min(100, Math.max(4, row.worst.gapMs * 2)) + '%'
    if (row.over33ms) bar.className = 'slow'
    bars.appendChild(bar)
    if (bars.childElementCount > 40) bars.firstElementChild?.remove()
    const n = (v?: number | null) => v == null ? '—' : v.toFixed(1)
    document.getElementById('perf-text')!.textContent = [
      Math.round(row.fps) + ' FPS   P95 ' + n(row.p95Ms) + '   峰值 ' + n(row.worst.gapMs),
      '转头峰值 ' + n(row.turnPeakMs) + '   慢帧 ' + row.over33ms,
      '更新 ' + n(row.maxUpdateMs) + '   提交 ' + n(row.maxSubmitMs) + '   GPU ' + n(row.gpuPeakMs),
      '往返 ' + n(row.rttMs) + '   快照间隔 ' + n(row.maxSnapshotGapMs) + '   纠偏 ' + row.corrections,
      '服务器 ' + n(row.server?.hz) + ' Hz   更新 ' + n(row.server?.workMs),
    ].join('\n')
    const hint = document.getElementById('perf-hint')!
    hint.textContent = row.hint
    hint.classList.toggle('slow', row.hint !== '采样正常')
  }

  summary(): string {
    if (!this.rows.length) return '暂无操作记录'
    const slow = this.rows.reduce((n, r) => n + r.over33ms, 0)
    const worst = this.rows.reduce((a,b) => a.worst.gapMs >= b.worst.gapMs ? a : b)
    return '慢帧 ' + slow + ' 次 · ' + (worst.worst.turning ? '转头时' : '') + '最长 ' +
      worst.worst.gapMs + ' ms · ' + worst.hint
  }

  json(): string | undefined {
    if (this.rows.length) return JSON.stringify({ ...this.meta, summary: this.summary(), inputEvents: this.inputEvents, samples: this.rows })
  }

  pause = (): void => {
    if (!this.last) return
    this.flush()
    // 若暂停恰逢采样边界，可能仅收到快照而没有新帧，flush 不会消费这个桶。
    this.data = bucket()
    this.pingMs = null
    this.snapAt = this.sentAt = this.last = 0
    this.server = undefined
    this.reporter.reset()
    this.gpu.clear()
    const report = this.json()
    if (report) {
      try { localStorage.setItem(key, report) } catch { /* 禁止本地存储时仍可直接下载 */ }
    }
  }

  dispose(): void {
    this.pause()
    for (const type of ['focus', 'blur']) window.removeEventListener(type, this.inputChange)
    for (const type of ['pointerlockchange', 'pointerlockerror', 'fullscreenchange', 'visibilitychange']) {
      document.removeEventListener(type, this.inputChange, true)
    }
    window.removeEventListener('pagehide', this.pause)
    window.removeEventListener('blur', this.pause)
    document.removeEventListener('visibilitychange', this.pause)
    panel().hidden = true
  }
}
