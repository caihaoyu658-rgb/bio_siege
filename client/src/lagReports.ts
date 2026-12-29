import type { PerformanceSample } from './performance'
import type { Mode } from './types'

interface Match {
  map: string
  mode: Mode
  tickRate: number
  snapshotRate: number
}

const reasons = {
  stall: '画面停顿', fps: '持续低帧率', rtt: '持续高延迟',
  snapshot: '位置更新中断', server: '服务端更新变慢',
}
type Reason = keyof typeof reasons

// 只投影允许上传的指标。完整导出中的操作事件、时间戳等始终留在浏览器内。
function metrics(row: PerformanceSample, rttMs: number | null) {
  return {
    atMs: row.atMs, phase: row.phase, players: row.players, width: row.width, height: row.height,
    frames: row.frames, fps: row.fps, p95Ms: row.p95Ms, gapMs: row.worst.gapMs,
    over33ms: row.over33ms, turning: row.worst.turning,
    updateMs: row.maxUpdateMs, submitMs: row.maxSubmitMs, gpuMs: row.gpuPeakMs,
    rttMs, snapshotMs: Math.max(row.maxSnapshotGapMs, row.snapAgeMs ?? 0),
    sendMs: row.maxServerSendGapMs, corrections: row.corrections,
    drawCalls: row.maxDrawCalls, triangles: row.maxTriangles, programAdds: row.programAdds,
    serverHz: row.server?.hz ?? null, serverGapMs: row.server?.gapMs ?? null,
    serverWorkMs: row.server?.workMs ?? null,
  }
}
type Metrics = ReturnType<typeof metrics>

function detect(history: Metrics[], match: Match): Reason | undefined {
  const last = history[history.length-1]
  if (last.gapMs >= 120) return 'stall'
  // 低频自定义服需按实际发送频率放宽阈值。
  if ((last.serverGapMs ?? 0) >= Math.max(150, 3000 / match.tickRate)) return 'server'
  if (last.snapshotMs >= Math.max(400, 4000 / match.snapshotRate)) return 'snapshot'
  if (history.length >= 3 && history.slice(-3).every(s => s.fps < 30)) return 'fps'
  // 心跳间隔约 2 秒。只统计本段操作内实际收到的新回包，不能重复统计面板的平滑值。
  const pings = history.filter(s => s.rttMs !== null)
  if (last.rttMs !== null && pings.length >= 3 && pings.slice(-3).every(s => s.rttMs! >= 200)) return 'rtt'
}

// 同一页面跨房间共享发送冷却。每次只处理一个异常包，不与装备、资产请求共用队列。
export class LagReporter {
  private samples: Metrics[] = []
  private next = 0
  private enabled = false
  private pending?: AbortController
  private retry?: number

  constructor(private endpoint: string, private token: () => string, private status: (text: string) => void) {}

  reset(): void { this.samples = [] }

  configure(enabled: boolean): void {
    this.enabled = enabled
    this.reset()
    this.pending?.abort()
    this.pending = undefined
    window.clearTimeout(this.retry)
    this.status(enabled ? '已开启，登录后仅在对局卡顿时上传' : '自动上传已关闭，仅在本机记录')
  }

  record(match: Match, smooth: boolean, row: PerformanceSample, pingMs: number | null): void {
    const token = this.token()
    if (!this.enabled || !token) return
    this.samples.push(metrics(row, pingMs))
    if (this.samples.length > 10) this.samples.shift()
    if (this.pending || performance.now() < this.next) return
    const reason = detect(this.samples, match)
    if (!reason) return
    this.next = performance.now() + 60_000
    const body = JSON.stringify({map: match.map, mode: match.mode, reason,
      quality: smooth ? 'smooth' : 'full', samples: this.samples})
    this.pending = new AbortController()
    void this.send(body, reason, token, this.pending, 0)
  }

  private async send(body: string, reason: Reason, token: string, pending: AbortController, attempt: number) {
    if (pending !== this.pending) return
    if (!this.enabled || token !== this.token()) {
      this.pending = undefined
      return
    }
    const label = reasons[reason]
    const controller = new AbortController()
    const abort = () => controller.abort()
    const timeout = window.setTimeout(abort, 5000)
    pending.signal.addEventListener('abort', abort)
    let code = 0
    try {
      const res = await fetch(this.endpoint, {
        method: 'POST', body, cache: 'no-store', credentials: 'omit', referrerPolicy: 'no-referrer',
        redirect: 'error', keepalive: true, signal: controller.signal,
        headers: {'Content-Type':'application/json', Authorization:'Bearer '+token},
      })
      code = res.status
    } catch { /* 网络中断不影响游戏 */ }
    finally {
      window.clearTimeout(timeout)
      pending.signal.removeEventListener('abort', abort)
    }
    if (pending !== this.pending) return
    if ((!code || code >= 500) && attempt < 2) {
      this.status(label + ' · 等待重试')
      this.retry = window.setTimeout(() => void this.send(body, reason, token, pending, attempt+1),
        attempt === 0 ? 5000 : 15000)
      return
    }
    this.pending = undefined
    const time = new Date().toLocaleTimeString('zh-CN', { hour12: false })
    const result = code >= 200 && code < 300 ? '已上传' : code === 429 ? '已限流' : '上传失败，可手动导出'
    this.status(time + ' · ' + label + ' · ' + result)
  }
}
