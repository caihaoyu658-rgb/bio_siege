// 和服务端的 WebSocket 连接，外加"对表"。
//
// 对表是什么：服务端的每条消息都带着服务器时间。客户端要知道"现在服务器是几点"，
// 才能把别人的位置晚 0.1 秒平滑地播出来、才能告诉服务端"我开枪时看到的是哪一刻的画面"。
// 做法是每隔两秒发一个 ping，服务端回带上它的时间；假设来回路上花的时间一样，
// 就能算出两边时钟差多少。取延迟最小的那几次样本，最准。

type Handler = (msg: any) => void

export class Net {
  private ws: WebSocket | null = null
  private handlers = new Map<string, Handler>()
  private offset = 0 // 服务器时间 - 本地时间（秒）
  private bestRtt = Infinity
  private pingTimer = 0
  rtt = 0
  onClose: (() => void) | null = null

  static localNow(): number {
    return performance.now() / 1000
  }

  serverNow(): number {
    return Net.localNow() + this.offset
  }

  on(type: string, handler: Handler): void {
    this.handlers.set(type, handler)
  }

  connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      const endpoint = new URL(import.meta.env.BASE_URL + 'ws', location.href)
      endpoint.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
      const ws = new WebSocket(endpoint)
      this.ws = ws
      const timeout = window.setTimeout(() => {
        reject(new Error('连接超时，请检查服务器地址'))
        ws.close()
      }, 10000)
      ws.onopen = () => {
        clearTimeout(timeout)
        this.ping()
        this.pingTimer = window.setInterval(() => this.ping(), 2000)
        resolve()
      }
      ws.onerror = () => reject(new Error('连不上服务器'))
      ws.onclose = () => {
        clearTimeout(timeout)
        reject(new Error('连接已断开'))
        window.clearInterval(this.pingTimer)
        this.ws = null
        this.onClose?.()
      }
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data as string)
        if (msg.t === 'pong') {
          this.onPong(msg)
        }
        this.handlers.get(msg.t)?.(msg)
      }
    })
  }

  private ping(): void {
    this.send({ t: 'ping', c: Net.localNow() })
  }

  private onPong(msg: { c: number; s: number }): void {
    const now = Net.localNow()
    const rtt = now - msg.c
    this.rtt = this.rtt ? this.rtt * 0.7 + rtt * 0.3 : rtt
    // 延迟越小，"来回各占一半"这个假设越准。只在样本够好的时候才更新时钟差；
    // bestRtt 每次稍微放宽一点，这样网络状况变了以后还能重新校准。
    if (rtt <= this.bestRtt * 1.2) {
      this.bestRtt = Math.min(this.bestRtt, rtt)
      this.offset = msg.s + rtt / 2 - now
    }
    this.bestRtt *= 1.05
  }

  /** 收到 welcome 时先用它带的时间粗略对一下，免得第一个 pong 回来之前时间是乱的。 */
  roughSync(serverTime: number): void {
    if (this.bestRtt === Infinity) this.offset = serverTime - Net.localNow()
  }

  send(msg: object): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(msg))
  }

  close(): void {
    this.onClose = null
    this.send({t:'leave'})
    this.ws?.close()
  }
}
