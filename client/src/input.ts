// 整个房间防误导航，只有指针锁定时接管战斗输入。保留 Esc、F11 和系统切换窗口。
const browserKeys = ['BrowserBack', 'BrowserForward', 'BrowserRefresh', 'BrowserHome', 'BrowserStop',
  'BrowserSearch', 'BrowserFavorites', 'F5', 'Backspace']
const gameKeys = [
  'KeyH', 'KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyC', 'KeyX', 'KeyV', 'KeyE', 'KeyF', 'KeyG', 'KeyQ', 'KeyR',
  'Digit1', 'Digit2', 'Digit3', 'Digit4', 'Tab', 'Space', 'Enter', 'NumpadEnter',
  'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'ShiftLeft', 'ShiftRight',
  'ControlLeft', 'ControlRight', 'AltLeft', 'AltRight', 'F1', 'F3', 'F4', 'F6', 'F7', 'F10', 'ContextMenu',
  'KeyL', 'KeyT', 'KeyN', 'KeyO', 'KeyP', 'KeyJ', 'KeyK', 'KeyU', 'KeyB',
  'Digit5', 'Digit6', 'Digit7', 'Digit8', 'Digit9', 'Digit0', 'PageUp', 'PageDown',
  'BracketLeft', 'BracketRight', 'Home', 'End', 'Equal', 'Minus', ...browserKeys,
]
const captured = new Set([...gameKeys, 'Shift', 'Control', 'Alt'])
const shortcuts = new Set(['KeyW', 'KeyR', 'KeyT', 'KeyN', 'KeyL', 'KeyO', 'KeyQ', 'KeyP', 'F4',
  'Tab', 'PageUp', 'PageDown', 'BracketLeft', 'BracketRight', 'ArrowLeft', 'ArrowRight'])
const mouseButtons = [1, 4, 2, 8, 16]

type KeyboardLock = { lock(codes: string[]): Promise<void>; unlock(): void }
const navigation = (window as Window & { navigation?: EventTarget }).navigation

function mayNavigate(e: KeyboardEvent): boolean {
  const code = e.code || (e.key?.length === 1 ? 'Key' + e.key.toUpperCase() : e.key)
  if (browserKeys.includes(code) || browserKeys.includes(e.key)) return true
  if (e.altKey && ['ArrowLeft', 'ArrowRight', 'Home', 'KeyD'].includes(code)) return true
  return (e.ctrlKey || e.metaKey) && (shortcuts.has(code) || /^Digit[1-9]$/.test(code))
}

function guardTraversal(e: Event & { navigationType?: string }): void {
  // 只取消可撤销的前进/后退，不插入假历史，也不清空玩家的前进记录。
  if (e.cancelable && e.navigationType === 'traverse') e.preventDefault()
}

function confirmRoomExit(e: BeforeUnloadEvent): void {
  e.preventDefault()
  e.returnValue = true
}

export class Input {
  private down = new Set<string>()
  private pressed = new Set<string>()
  private keyboard = (navigator as Navigator & { keyboard?: KeyboardLock }).keyboard
  private keyboardRequested = false
  private inRoom = false
  mouseDX = 0
  mouseDY = 0
  wheel = 0
  locked = false
  onLockChange: ((locked: boolean) => void) | null = null
  onCancel: (() => void) | null = null

  enterRoom(): void {
    this.inRoom = true
    document.documentElement.classList.add('in-room')
    window.addEventListener('beforeunload', confirmRoomExit)
    navigation?.addEventListener('navigate', guardTraversal)
  }

  leaveRoom(): void {
    this.inRoom = false
    document.documentElement.classList.remove('in-room')
    window.removeEventListener('beforeunload', confirmRoomExit)
    navigation?.removeEventListener('navigate', guardTraversal)
    this.reset()
    this.locked = false
    this.syncKeyboard()
    this.unlock()
  }

  private reset(): void {
    if (this.locked) this.onCancel?.()
    this.down.clear()
    this.endFrame()
  }

  // Keyboard Lock 只在网页全屏且浏览器允许时使用。局域网 HTTP 仍走普通键盘事件。
  private syncKeyboard(): void {
    const keyboard = this.keyboard
    if (!keyboard?.lock) return
    const want = this.locked && !!document.fullscreenElement && !document.hidden && document.hasFocus()
    if (want === this.keyboardRequested) return
    this.keyboardRequested = want
    if (!want) {
      keyboard.unlock()
      return
    }
    void keyboard.lock(gameKeys).catch(() => { this.keyboardRequested = false })
  }

  private setButton(code: string, held: boolean): void {
    if (held) {
      if (!this.down.has(code)) this.pressed.add(code)
      this.down.add(code)
    } else this.down.delete(code)
  }

  constructor(private canvas: HTMLCanvasElement) {
    const key = (e: KeyboardEvent) => {
      if (!this.inRoom || e.code === 'Escape' || e.code === 'F11' || (e.altKey && e.code === 'F4')) return
      if (!this.locked) {
        // 等候、换装、暂停时保留复制、焦点切换、下拉框和滑块。
        if (!mayNavigate(e)) return
        if (e.code === 'Backspace' && e.target instanceof HTMLElement &&
            (e.target.isContentEditable || e.target.matches('textarea,input:not([type=range])'))) return
        e.preventDefault()
        e.stopPropagation()
        return
      }
      if (!captured.has(e.code) && !captured.has(e.key) && !e.ctrlKey && !e.metaKey && !e.altKey) return
      e.preventDefault()
      // F3 的性能面板由 main.ts 处理，其他游戏键不传给页面控件。
      if (e.code !== 'F3') e.stopPropagation()
      if (e.type === 'keyup' || !e.repeat) this.setButton(e.code, e.type === 'keydown')
    }
    window.addEventListener('keydown', key, true)
    window.addEventListener('keyup', key, true)

    const consume = (e: Event) => {
      if (e.cancelable) e.preventDefault()
      e.stopPropagation()
    }
    for (const type of ['contextmenu', 'auxclick', 'dragstart', 'selectstart', 'dblclick', 'click']) {
      window.addEventListener(type, e => {
        if (!this.inRoom || (type === 'click' && !e.isTrusted)) return
        if (this.locked || type === 'auxclick' || type === 'contextmenu') consume(e)
      }, true)
    }

    // 取消 pointerdown 可能抑制后续兼容鼠标事件。组合按键以 buttons 位图为准，
    // 按住右键再按左键时，第二次按下通常只发 pointermove。
    const pointer = (e: PointerEvent) => {
      if (!this.inRoom || e.pointerType !== 'mouse') return
      if (!this.locked) {
        if (e.button > 0 || (e.buttons & 30)) consume(e)
        return
      }
      consume(e)
      if (e.type !== 'pointermove' || e.button !== -1) {
        for (let i = 0; i < mouseButtons.length; i++) {
          this.setButton('Mouse' + i, !!(e.buttons & mouseButtons[i]))
        }
      }
      if (e.type === 'pointermove') {
        this.mouseDX += e.movementX
        this.mouseDY += e.movementY
      }
    }
    const pointers = typeof PointerEvent !== 'undefined'
    if (pointers) {
      window.addEventListener('pointerdown', pointer, true)
      window.addEventListener('pointerup', pointer, true)
      window.addEventListener('pointermove', pointer, true)
      window.addEventListener('pointercancel', () => this.reset(), true)
    }
    const mouse = (e: MouseEvent) => {
      if (!this.inRoom) return
      if (!this.locked) {
        if (e.button > 0 || (e.buttons & 30)) consume(e)
        return
      }
      consume(e)
      if (pointers) return
      if (e.type === 'mousemove') {
        this.mouseDX += e.movementX
        this.mouseDY += e.movementY
      } else this.setButton('Mouse' + e.button, e.type === 'mousedown')
    }
    window.addEventListener('mousedown', mouse, true)
    window.addEventListener('mouseup', mouse, true)
    window.addEventListener('mousemove', mouse, true)
    window.addEventListener('wheel', (e) => {
      if (!this.inRoom) return
      // 双指横划、Shift+滚轮及触控板捏合不能触发换枪或网页导航。
      const gesture = e.shiftKey || e.ctrlKey || e.metaKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)
      if (!this.locked && !gesture) return
      consume(e)
      if (this.locked && !gesture) this.wheel += Math.sign(e.deltaY)
    }, { passive: false, capture: true })

    document.addEventListener('pointerlockchange', () => {
      this.reset()
      if (!this.inRoom) this.unlock()
      this.locked = this.inRoom && document.pointerLockElement === canvas
      if (this.locked) canvas.focus({ preventScroll: true })
      this.syncKeyboard()
      this.onLockChange?.(this.locked)
    })
    document.addEventListener('fullscreenchange', () => this.syncKeyboard())
    const focusChanged = () => {
      this.reset()
      this.syncKeyboard()
    }
    window.addEventListener('blur', focusChanged)
    window.addEventListener('focus', focusChanged)
    document.addEventListener('visibilitychange', focusChanged)
  }

  /** 锁定鼠标（必须在点击之类的用户操作里调用，浏览器才允许）。 */
  lock(): void {
    if (!this.canvas.requestPointerLock) return
    this.canvas.requestPointerLock()?.catch?.(() => this.onLockChange?.(false))
  }

  unlock(): void {
    if (document.pointerLockElement === this.canvas) document.exitPointerLock()
  }

  held(code: string): boolean {
    return this.down.has(code)
  }

  take(code: string): boolean {
    return this.pressed.delete(code)
  }

  hit(code: string): boolean {
    return this.pressed.has(code)
  }

  endFrame(): void {
    this.pressed.clear()
    this.mouseDX = 0
    this.mouseDY = 0
    this.wheel = 0
  }

  debugSet(code: string, isDown: boolean): void {
    this.setButton(code, isDown)
  }

  debugLock(): void {
    this.locked = true
    this.onLockChange?.(true)
  }
}
