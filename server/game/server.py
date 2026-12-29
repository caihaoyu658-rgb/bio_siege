"""网络层：管理 WebSocket 连接，把消息转给房间，并驱动游戏主循环。

整个服务端是单线程的：所有连接的收发、所有房间的逻辑，都跑在同一个 asyncio 事件循环里。
好处是游戏逻辑里完全不用加锁——任何时刻只有一段代码在执行。
代价是任何一处都不能"卡住"（不能有耗时很长的计算，也不能有阻塞的 IO），否则所有人一起卡。
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time

from aiohttp import WSMsgType, web

from .config import Config, default_fill, room_sizes, valid_protection
from .entity import Player
from .room import Room, WAITING
from .gunfight import GunfightRoom
from .defuse import DefuseRoom

log = logging.getLogger("bio_siege")


class Connection:
    """一个客户端连接。

    发消息不直接写 socket，而是先放进这个连接自己的队列，由专门的协程慢慢往外发。
    这样某个玩家网络很差时，只会堵住他自己的队列，游戏主循环不会被他拖住。
    队列满了（积压太多）就认定这个人掉线，直接断开。
    """

    QUEUE_LIMIT = 512

    def __init__(self, ws: web.WebSocketResponse):
        self.ws = ws
        self.queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=self.QUEUE_LIMIT)
        self.player: Player | None = None
        self.room: Room | None = None
        self.dead = False

    def send(self, text: str) -> None:
        if self.dead:
            return
        try:
            self.queue.put_nowait(text)
        except asyncio.QueueFull:
            self.dead = True

    async def writer(self) -> None:
        try:
            while True:
                text = await self.queue.get()
                if text is None:
                    break
                await self.ws.send_str(text)
        except (ConnectionError, asyncio.CancelledError, RuntimeError):
            pass
        finally:
            self.dead = True


class GameServer:
    def __init__(self, cfg: Config, bot_fill: int | None = None):
        self.cfg = cfg
        self._next_id = 0
        self.store = None
        self.fill_override = bot_fill
        self.reserved: dict[int, tuple[Room, Player, float]] = {}
        self.start = time.monotonic()
        # 公开房始终存在，私房以房间码索引，单人练习以独立内部键索引。
        self.rooms: dict[str, Room] = {
            map_id: (DefuseRoom(gmap, cfg, self.new_id, self._public_fill("defuse"))
                     if map_id == DefuseRoom.map_id else Room(gmap, cfg, self.new_id, self._public_fill("infection")))
            for map_id, gmap in cfg.maps.items()}
        self.connections: set[Connection] = set()

    def new_id(self) -> int:
        self._next_id += 1
        return self._next_id

    def now(self) -> float:
        """服务器时间：从启动开始算的秒数。所有带时间的消息都用它，客户端会和它对表。"""
        return time.monotonic() - self.start

    # ---------- HTTP ----------

    @property
    def account_required(self) -> bool:
        return self.store is not None and not self.store.memory

    async def handle_info(self, request: web.Request) -> web.Response:
        info = self.cfg.public_info()
        info["accountRequired"] = self.account_required
        for m in info["maps"]:
            room = self.rooms[m["id"]]
            m["players"] = room.real_count()
            gun = self.rooms.get("tdm-" + m["id"])
            m["gunPlayers"] = gun.real_count() if gun else 0
            m["total"] = len(room.players)
            m["state"] = room.state
        return web.json_response(info, headers={"Cache-Control": "no-store"})

    # ---------- WebSocket ----------

    async def handle_ws(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=20.0, max_msg_size=64 * 1024)
        await ws.prepare(request)
        conn = Connection(ws)
        self.connections.add(conn)
        writer = asyncio.create_task(conn.writer())
        try:
            async for msg in ws:
                if conn.dead:
                    break
                if msg.type == WSMsgType.TEXT:
                    self.on_message(conn, msg.data)
                elif msg.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                    break
        finally:
            self.on_disconnect(conn)
            try:
                conn.queue.put_nowait(None)
            except asyncio.QueueFull:
                writer.cancel()
            await asyncio.gather(writer, return_exceptions=True)
            self.connections.discard(conn)
        return ws

    def on_message(self, conn: Connection, raw: str) -> None:
        # 一条坏消息只应该影响发它的那个人，绝不能让整个服务器崩掉，所以这里兜住所有异常
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            return
        try:
            if not isinstance(data, dict):
                return
            kind = data.get("t")
            if kind == "ping":
                conn.send(json.dumps({"t": "pong", "c": data.get("c"), "s": round(self.now(), 4)}))
            elif kind == "hello":
                self.on_hello(conn, data)
            elif kind == "leave":
                self.on_disconnect(conn, explicit=True)
            elif conn.player is not None and conn.room is not None and isinstance(kind, str):
                conn.room.handle(conn.player, kind, data)
        except Exception:
            log.exception("处理游戏消息出错")

    def _attach(self, room: Room) -> Room:
        room.store = self.store
        room.refresh_config = lambda: self._refresh_room(room)
        if not room.players:
            self._refresh_room(room)
        return room

    @staticmethod
    def _profile(p: Player, profile: dict) -> None:
        # 请求里只带凭据。实际三槽、皮肤以及角色权限以持久存档为准。
        p.player_id = str(profile["playerId"])
        p.name = profile["nickname"]
        allowed = p.allowed_loadout = set(profile["weapons"])
        loadout = p.cfg.loadout(profile["loadout"])
        for i, choices in enumerate(p.cfg.slots):
            if loadout[i] not in allowed:
                loadout[i] = next((wid for wid in choices if wid in allowed), choices[0])
        p.loadout = loadout
        p.weapon = loadout[0]
        p.bio_suit = profile.get("bioSuit", True)
        p.armor = profile.get("armor", "none")
        p.human_id = profile["human"]
        p.owned_heroes = set(profile["heroes"])
        p.owned_zombies = set(profile["zombies"])
        p.zclass = profile["zclass"]
        items = p.cfg.economy["items"]
        p.skins = {w: s for w, s in profile["skins"].items()
                   if s in profile["ownedSkins"] and items.get(s, {}).get("weapon") == w and w in allowed}

    def _refresh_room(self, room: Room) -> None:
        # 只允许空房与整场交界处切换规则。准备中的老房间沿用已选赛制。
        cfg = self.cfg
        changed = room.cfg is not cfg
        if changed:
            room.cfg = cfg
            room.rules = cfg.rules
            room.map = cfg.maps[room.map.id]
            if isinstance(room, GunfightRoom):
                room.limits = cfg.rules["tdm"]
            if room.coop:
                room.waves = cfg.rules["coop"]["waves"]
                room.resize_seats(max(room.real_count(), cfg.rules["coop"]["maxHumans"]))
                if not room.code:
                    room.bot_fill = cfg.rules["coop"]["minDefenders"]
            if room.key in (room.map.id, "tdm-" + room.map.id):
                room.rounds = cfg.rules["match"]["default"] if room.mode == "infection" else 1
                room.bot_fill = self._public_fill(room.mode)
                room.capacity = cfg.rules["maxPlayers"]
        for p in room.players.values():
            p.cfg = cfg
            p.styles = {k: v["style"] for k, v in cfg.economy["items"].items() if "style" in v}
            if self.store and p.player_id.isdecimal():
                self._profile(p, self.store.profile(int(p.player_id)))
        if changed and room.players:
            room.broadcast({"t": "config", "version": cfg.version, "rules": cfg.rules,
                            "weapons": cfg.weapons_raw, "zombies": cfg.zombies_raw, "room": room.room_info()})

    def _public_fill(self, mode: str) -> int:
        if self.fill_override is not None:
            if mode == "infection" and self.fill_override == 5:
                return 6
            return self.fill_override
        return default_fill(self.cfg.rules, mode)

    def on_hello(self, conn: Connection, data: dict) -> None:
        if conn.player is not None:
            return
        try:
            profile = self.store.profile_for_token(data.get("token")) if self.store else None
            if profile is None and (self.account_required or data.get("token")):
                raise ValueError("请先登录账号，登录已过期时需重新登录")
            pid = profile and profile["playerId"]
            if data.get("action") == "join" and data.get("previewActive") is True:
                # 预览不占席、不释放原有重连资格。确认时再次校验身份、容量和房间状态。
                room = self._select_room(data)
                if room.state != WAITING:
                    conn.send(json.dumps({"t": "roomPreview", "room": room.room_info(), "state": room.state,
                                          "map": room.map.name, "real": room.real_count(),
                                          "total": len(room.players)}, ensure_ascii=False))
                    return
            if pid and pid in self.reserved:
                room, p, deadline = self.reserved.pop(pid)
                if data.get("reconnect") and deadline > self.now() and room.players.get(p.id) is p:
                    conn.player, conn.room, p.conn = p, room, conn
                    room.now = self.now()
                    room.reconnect(p)
                    return
                self._depart(room, p)
            if pid and any(c.player and c.player.player_id == str(pid) for c in self.connections):
                raise ValueError("此账号正在另一场对局中，请先离开原房间")
            if data.get("reconnect"):
                raise ValueError("原房间已结束或重连时间已过")
            room = self._attach(self._select_room(data))
        except ValueError as exc:
            conn.send(json.dumps({"t": "err", "text": str(exc)}, ensure_ascii=False))
            return
        name = str(data.get("name", "")).strip()[:12] or "幸存者"
        player = Player(self.new_id(), name, conn, room.cfg)
        if profile:
            self._profile(player, profile)
        else:
            player.loadout = room.cfg.loadout(data.get("loadout"))
            player.weapon = player.loadout[0]
            bio_suit, armor = data.get("bioSuit", player.bio_suit), data.get("armor", player.armor)
            if valid_protection(bio_suit, armor):
                player.bio_suit, player.armor = bio_suit, armor
            zclass = data.get("zclass")
            if isinstance(zclass, str) and zclass in room.cfg.zombies:
                player.zclass = zclass
        conn.player = player
        conn.room = room
        room.now = self.now()
        room.join(player)
        log.info("%s 进入 %s（房间现有 %d 人）", player.name, room.map.name, len(room.players))

    def _select_room(self, data: dict) -> Room:
        action = data.get("action", "quick")
        if action == "join":
            code = str(data.get("code", "")).strip().upper()
            room = self.rooms.get(code)
            if not room or not room.code:
                raise ValueError("房间码无效或房间已解散")
        else:
            mode = data.get("mode", "infection")
            map_id = DefuseRoom.map_id if mode == "defuse" else str(data.get("map", ""))
            if map_id == DefuseRoom.map_id and mode != "defuse":
                raise ValueError("此地图仅在爆破模式开放")
            if map_id not in self.cfg.maps:
                raise ValueError("没有这张地图")
            gmap = self.cfg.maps[map_id]
            if action == "quick" and mode == "tdm":
                key = "tdm-" + map_id
                if key not in self.rooms:
                    room = GunfightRoom(gmap, self.cfg, self.new_id, bot_fill=self._public_fill(mode))
                    room.key = key
                    room.capacity = self.cfg.rules["maxPlayers"]
                    self.rooms[key] = room
                room = self.rooms[key]
            elif action == "quick" and mode in ("infection", "defuse"):
                room = self.rooms[map_id]
            elif action in ("create", "solo"):
                difficulty = data.get("difficulty", "normal")
                if mode not in ("infection", "coop", "tdm", "defuse") or difficulty not in ("easy", "normal", "hard"):
                    raise ValueError("请选择有效的模式与难度")
                match = self.cfg.rules["match"]
                rounds = data.get("rounds", match["default"]) if mode == "infection" else 1
                if type(rounds) is not int or (mode == "infection" and rounds not in match["options"]):
                    raise ValueError("所选局数不可用，请重新选择")
                fill = data.get("fill", default_fill(self.cfg.rules, mode))
                capacity = data.get("capacity", fill or 8)
                if mode == "coop":
                    fill = self.cfg.rules["coop"]["minDefenders"]
                    capacity = self.cfg.rules["coop"]["maxHumans"]
                elif (type(capacity) is not int or capacity not in room_sizes(mode)
                      or capacity > self.cfg.rules["maxPlayers"] or type(fill) is not int
                      or fill not in (0, capacity) or (action == "solo" and not fill)):
                    raise ValueError("请选择开放的人数档，单人训练必须启用补位")
                if action == "create":
                    while True:
                        key = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
                        if key not in self.rooms:
                            break
                else:
                    key = f"solo-{self.new_id()}"
                kwargs = dict(bot_fill=fill, difficulty=difficulty, code=key if action == "create" else "",
                              rounds=rounds, capacity=capacity, training=action == "solo")
                if mode == "defuse":
                    room = DefuseRoom(gmap, self.cfg, self.new_id, **kwargs)
                elif mode == "tdm":
                    room = GunfightRoom(gmap, self.cfg, self.new_id, **kwargs)
                else:
                    room = Room(gmap, self.cfg, self.new_id, mode=mode, **kwargs)
                room.key = key
                self.rooms[key] = room
            else:
                raise ValueError("无效的进房方式")
        limit = room.rules["coop"]["maxHumans"] if room.coop else room.capacity
        if room.real_count() >= limit:
            raise ValueError("房间已满")
        return room

    def _depart(self, room: Room, p: Player) -> None:
        room.leave(p)
        if not room.players and room.key != room.map.id:
            self.rooms.pop(room.key, None)

    def on_disconnect(self, conn: Connection, *, explicit=False) -> None:
        p, room = conn.player, conn.room
        if p is not None and room is not None:
            try:
                if not explicit and p.player_id.isdecimal() and room.state in ("prep", "playing"):
                    # 保留原人物而非新建替身。失联时角色仍然可受击，不能借此获得无敌。
                    conn.dead = True
                    self.reserved[int(p.player_id)] = (room, p, self.now() + 25)
                else:
                    self._depart(room, p)
            except Exception:
                log.exception("玩家离开时出错")
        conn.player = None
        conn.room = None

    # ---------- 主循环 ----------

    async def run(self) -> None:
        """固定频率的游戏循环。

        每一帧算出"下一帧应该在什么时刻开始"，睡到那个时刻再继续——
        而不是每帧固定 sleep(1/30)，那样逻辑本身花的时间会不断累积，帧率越跑越慢。
        """
        interval = 1.0 / self.cfg.rules["tickRate"]
        next_tick = time.monotonic()
        last = self.now()
        sample_start = last
        peak_gap = peak_work = 0.0
        ticks = 0
        while True:
            now = self.now()
            peak_gap = max(peak_gap, now - last)
            dt = min(0.25, now - last)       # 万一卡了一下，别让一帧的时间跨度太离谱
            last = now
            for pid, (room, player, until) in list(self.reserved.items()):
                if until <= now:
                    del self.reserved[pid]
                    self._depart(room, player)
            for room in self.rooms.values():
                try:
                    room.tick(now, dt)
                except Exception:
                    log.exception("房间 %s 更新出错", room.map.id)
            for conn in [c for c in self.connections if c.dead]:
                await conn.ws.close()
            # 每秒一条主循环统计。保留未截断的实际间隔，区分计算过慢与调度延迟。
            ticks += 1
            peak_work = max(peak_work, self.now() - now)
            elapsed = now - sample_start
            if elapsed >= 1:
                report = json.dumps({"t": "perf", "hz": round(ticks / elapsed, 1),
                                     "gapMs": round(peak_gap * 1000, 1),
                                     "workMs": round(peak_work * 1000, 1)})
                for conn in self.connections:
                    if conn.room is not None:
                        conn.send(report)
                sample_start, ticks, peak_gap, peak_work = now, 0, 0.0, 0.0
            next_tick += interval
            delay = next_tick - time.monotonic()
            if delay < -0.5:
                next_tick = time.monotonic()     # 落后太多就不追了，从现在重新计时
                delay = 0.0
            await asyncio.sleep(max(0.0, delay))
