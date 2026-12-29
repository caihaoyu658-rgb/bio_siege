import './roomLobby.css'
import { esc } from './account'
import { icon } from './icons'
import type { Difficulty, PlayerInfo, RoomCommand, RoomInfo } from './types'

const modes = { infection: '经典感染', coop: '合作守卫', tdm: '真人枪战', defuse: '爆破模式' }
const levels = { easy: '休闲', normal: '标准', hard: '困难' }
const teams = { blue: '蓝队', red: '红队' }

type Seat = number | Difficulty | null

export function closeSeatPicker(): void {
  document.querySelector<HTMLDialogElement>('#seat-picker[open]')?.close()
}

function seat(index: number, occupant: Seat, members: PlayerInfo[], me: number, room: RoomInfo): string {
  const number = `<small>${String(index + 1).padStart(2, '0')}</small>`
  if (typeof occupant !== 'number') {
    const host = me === room.host && !!room.seats
    const label = occupant ? `${levels[occupant]}人机` : host ? '添加人机' : '空位'
    const action = host ? 'aria-haspopup="dialog" aria-controls="seat-picker"' : 'disabled'
    const content = occupant
      ? `${icon('bot')}人机<span class="bot-${occupant}">${levels[occupant]}</span>${host ? icon('edit') : ''}`
      : host ? '<span class="seat-plus">+</span>添加人机' : '空位'
    return `<li class="${occupant ? 'seat-bot' : 'seat-empty'}">
      <button data-seat="${index + 1}" ${action} aria-label="${index + 1} 号位，${label}">${number}${content}</button>
    </li>`
  }
  // 玩家资料与席位通过两条消息更新，两者到齐前不能把真人位置当作空位。
  const player = members.find(p => p.id === occupant)
  if (!player) return `<li>${number}正在同步…</li>`
  const self = player.id === me
  const name = esc(player.name)
  const uid = esc(String(player.playerId || player.id))
  const team = player.side ? `<em class="${player.side}">${teams[player.side]}</em>` : ''
  return `<li class="${self ? 'seat-me' : ''}" title="${name} #${uid}">
    ${number}<strong>${name}</strong><span>#${uid}</span>${self ? '<i>我</i>' : ''}
    ${player.id === room.host ? '<i class="seat-host">房主</i>' : ''}${team}
  </li>`
}

/** 房间设置以服务端回传为准。只更新席位和控件状态，保留焦点与尚未提交的配装。 */
export function createRoomLobby(send: (command: RoomCommand) => void) {
  const root = document.getElementById('waiting')!
  root.innerHTML = `
    <div class="box room-lobby" role="region" aria-label="组队房间">
      <div id="room-banner">
        <span class="landscape" aria-hidden="true"><span class="sheet"></span></span>
        <div>
          <p>${icon('signal')}组队房间<span id="room-description"></span></p>
          <h2 id="room-map"></h2>
        </div>
        <button class="copy" data-copy title="复制房间码，邀请好友加入">
          房间码<strong id="room-code"></strong>${icon('copy')}
        </button>
      </div>
      <div class="room-body">
        <section class="room-roster">
          <h3>${icon('create')}房间成员<small id="room-population"></small></h3>
          <ol id="members" aria-label="房间席位"></ol>
        </section>
        <section class="room-options">
          <h3>${icon('gear')}房间设置<small id="room-role"></small></h3>
          <div class="room-line">
            <span>房间人数</span>
            <div id="room-sizes" role="group" aria-label="房间人数"></div>
          </div>
          <div class="room-line">
            <span id="bot-label">人机</span>
            <div class="room-bots" role="group" aria-labelledby="bot-label">
              <button id="bot-remove" aria-label="减少人机">−</button>
              <output id="bot-count" aria-label="人机数量"></output>
              <button id="bot-add" aria-label="添加人机">+</button>
              <button id="bot-fill">补满</button><button id="bot-clear">清空</button>
            </div>
          </div>
          <div id="room-infection">
            <div class="room-line">
              <label for="initial-zombies">开局僵尸</label>
              <select id="initial-zombies"></select>
            </div>
            <p id="opening-preview" role="status"></p>
            <div id="opening-ratio" aria-hidden="true"></div>
          </div>
          <div id="room-teams">
            <div class="room-line">
              <span>我的队伍</span>
              <div role="group" aria-label="我的队伍">
                <button data-side="blue"></button><button data-side="red"></button>
              </div>
            </div>
            <p id="room-team-hint"></p>
          </div>
          <p id="room-coop">人机与玩家一同守卫，敌人数量随守卫人数和波次变化。</p>
          <div class="room-gear">
            <h3>${icon('armory')}我的配装</h3>
            <div id="waiting-kit"></div>
          </div>
        </section>
      </div>
      <div class="room-actions">
        <button class="ghost" data-leave>${icon('left')}离开房间</button>
        <p id="room-hint" role="status"></p>
        <button id="start" class="primary"></button>
      </div>
    </div>
    <dialog id="seat-picker" aria-labelledby="seat-title" aria-describedby="seat-note">
      <h2 id="seat-title"></h2>
      <p id="seat-note"></p>
      <div class="seat-levels">
        ${Object.entries(levels).map(([difficulty, label]) => `
          <button data-difficulty="${difficulty}" class="bot-${difficulty}">
            <i aria-hidden="true"></i>${label}
          </button>`).join('')}
      </div>
      <div class="seat-actions">
        <button id="seat-remove">移除人机</button>
        <button id="seat-cancel">取消</button>
      </div>
    </dialog>`

  const get = (id: string) => root.querySelector<HTMLElement>('#' + id)!
  const button = (id: string) => root.querySelector<HTMLButtonElement>('#' + id)!
  const zombies = root.querySelector<HTMLSelectElement>('#initial-zombies')!
  zombies.onchange = () => send({ t: 'roomSettings', initialZombies: Number(zombies.value) })
  const sizes = get('room-sizes')
  const sides = root.querySelectorAll<HTMLButtonElement>('[data-side]')
  const seats = get('members')
  const picker = root.querySelector<HTMLDialogElement>('#seat-picker')!
  const choices = picker.querySelectorAll<HTMLButtonElement>('[data-difficulty]')
  let editing: { code: string; seat: number; previous: Difficulty | null } | undefined
  let rows: string[] = []

  function applySeat(difficulty: Difficulty | null) {
    if (!picker.open || !editing) return
    const { seat, previous } = editing
    picker.close()
    if (previous !== difficulty) send({ t: 'botSeat', seat, previous, difficulty })
  }
  for (const b of choices) b.onclick = () => applySeat(b.dataset.difficulty as Difficulty)
  button('seat-remove').onclick = () => applySeat(null)
  button('seat-cancel').onclick = () => picker.close()

  return (room: RoomInfo, id: number, members: PlayerInfo[], map: string, mapId?: string) => {
    const host = room.host === id
    const coop = room.mode === 'coop'
    const infection = room.mode === 'infection'
    const capacity = room.capacity ?? 8
    const slots: Seat[] = room.seats ?? Array.from({ length: capacity }, (_, i) =>
      members[i]?.id ?? (i < room.fill ? room.difficulty : null))
    const real = slots.filter(s => typeof s === 'number').length
    const total = slots.filter(s => s !== null).length
    const bots = total - real
    get('room-banner').dataset.mapid = mapId || (room.mode === 'defuse' ? 'bastion' : '')
    get('room-description').textContent = modes[room.mode] + (infection ? ` · 最多 ${room.rounds} 局` : '')
    get('room-map').textContent = map
    get('room-code').textContent = room.code
    get('room-population').textContent = `真人 ${real}　人机 ${bots}　空位 ${capacity - total}`
    seats.classList.toggle('double', capacity > 8)
    // 开着难度面板时，若席位已被好友占用或已取消，不能把操作发给新成员。
    if (picker.open && editing && (!host || room.code !== editing.code || slots[editing.seat - 1] !== editing.previous)) {
      picker.close()
    }
    const focusedSeat = seats.querySelector<HTMLButtonElement>('button:focus')?.dataset.seat
    const next = slots.map((s, i) => seat(i, s, members, id, room))
    while (seats.childElementCount > next.length) seats.lastElementChild!.remove()
    next.forEach((row, i) => {
      if (i >= rows.length) seats.insertAdjacentHTML('beforeend', row)
      else if (row !== rows[i]) seats.children[i].outerHTML = row
    })
    rows = next
    if (focusedSeat) seats.querySelector<HTMLButtonElement>(`[data-seat="${focusedSeat}"]:enabled`)?.focus({ preventScroll: true })
    seats.onclick = e => {
      if (!host || !room.seats || picker.open || !(e.target instanceof Element)) return
      const b = e.target.closest<HTMLButtonElement>('button[data-seat]')
      if (!b) return
      const pos = Number(b.dataset.seat)
      const previous = slots[pos - 1]
      if (typeof previous === 'number') return
      editing = { code: room.code, seat: pos, previous }
      get('seat-title').textContent = `${pos} 号位 · ${previous ? '设置人机' : '添加人机'}`
      get('seat-note').textContent = previous
        ? `当前难度为${levels[previous]}，选择新难度即可切换。`
        : '选择难度，将人机添加到这个空位。'
      for (const choice of choices) {
        choice.setAttribute('aria-pressed', String(choice.dataset.difficulty === previous))
        choice.autofocus = choice.dataset.difficulty === (previous ?? room.difficulty)
      }
      button('seat-remove').hidden = !previous
      picker.showModal()
    }
    get('room-role').textContent = host ? '你是房主 · 修改后自动同步' : '人数和规则由房主设置'

    const options = room.sizes ?? [capacity]
    if (sizes.dataset.options !== options.join()) {
      sizes.dataset.options = options.join()
      sizes.replaceChildren(...options.map(n => {
        const b = document.createElement('button')
        b.dataset.capacity = String(n)
        b.textContent = n + ' 人'
        b.onclick = () => send({ t: 'roomSettings', capacity: n })
        return b
      }))
    }
    for (const b of sizes.querySelectorAll('button')) {
      const n = Number(b.dataset.capacity)
      b.disabled = !host || n < real || options.length === 1
      b.setAttribute('aria-pressed', String(capacity === n))
    }

    get('bot-label').textContent = coop ? '友方人机' : '人机数量'
    get('bot-count').textContent = String(bots)
    button('bot-add').title = `添加 1 名${levels[room.difficulty]}人机`
    button('bot-fill').title = `用${levels[room.difficulty]}人机补齐空位，保留已有难度`
    const setBots = (name: string, count: number, limit: boolean) => {
      const b = button('bot-' + name)
      b.disabled = !host || limit
      b.onclick = () => send({ t: 'roomSettings', fill: count > 0 ? real + count : 0 })
    }
    setBots('add', bots + 1, total >= capacity)
    setBots('remove', bots - 1, !bots)
    setBots('fill', capacity - real, total >= capacity)
    setBots('clear', 0, !room.fill)

    get('room-infection').hidden = !infection
    get('room-teams').hidden = coop || infection
    get('room-coop').hidden = !coop
    let blocked = !coop && total < 2 ? '还差一人，可加人机或邀请好友' : ''
    if (infection) {
      if (zombies.length !== capacity) {
        zombies.replaceChildren(...Array.from({ length: capacity }, (_, n) =>
          new Option(n ? `${n} 只（含母体）` : '自动分配', String(n))))
      }
      zombies.disabled = !host
      zombies.value = String(room.initialZombies ?? 0)
      const n = room.openingZombies ?? 0
      get('opening-preview').textContent = n
        ? `开局 ${total - n} 名人类 · ${n} 只僵尸（含母体）${n < (room.initialZombies ?? 0) ? '，已保留 1 名人类' : ''}`
        : '至少 2 人才能分配开局身份'
      get('opening-ratio').hidden = !n
      get('opening-ratio').style.setProperty('--humans', (100 * (total - n) / total) + '%')
    } else if (!coop) {
      const mine = members.find(p => p.id === id)?.side
      for (const b of sides) {
        const side = b.dataset.side as keyof typeof teams
        const present = side === mine
        b.textContent = (present ? '已在' : '加入') + teams[side]
        b.disabled = present
        b.setAttribute('aria-pressed', String(present))
        b.onclick = () => send({ t: 'switchTeam', side })
      }
      const blue = members.filter(p => p.side === 'blue').length
      const red = real - blue
      if (!blocked && !bots && (!blue || !red)) blocked = '两队都需要成员，请换队或添加人机'
      const roles = room.mode === 'defuse' ? '蓝守红攻' : '真人分队'
      get('room-team-hint').textContent = `${roles} · 蓝队 ${blue} 人，红队 ${red} 人${bots ? '，人机自动分队' : ''}`
    }
    const start = button('start')
    start.disabled = !host || !!blocked
    start.textContent = !host ? '等待房主开始' : blocked ? '等待对手加入' : '开始作战'
    const hint = !room.seats ? '分享房间码，邀请好友加入' :
      host ? '点空位添加人机，点人机调难度或移除' : '房主可调整人机，成员可查看每个位置的难度'
    get('room-hint').textContent = blocked || hint
  }
}
