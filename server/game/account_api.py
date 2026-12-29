"""公开账号接口和独立本机管理应用。管理端不挂载在游戏服务器上。"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from aiohttp import web

from .config import Config
from .lag_reports import LagReports, MAX_BYTES, validate_report
from .match import reward_preview
from .store import Problem, Store, check
from .validation import BOUNDS, validate

EDITOR = Path(__file__).resolve().parents[1] / "editor"


@web.middleware
async def errors(request, handler):
    try:
        response = await handler(request)
    except Problem as exc:
        response = web.json_response({"error": str(exc)}, status=exc.status)
    except (UnicodeError, RecursionError, json.JSONDecodeError, OverflowError):
        response = web.json_response({"error": "请求格式不正确"}, status=400)
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def _object(pairs):
    fields = dict(pairs)
    check(len(fields) == len(pairs), "同一字段不能多次提交")
    return fields


def _invalid_number(value):
    raise Problem("数值格式不正确")


async def body(request, max_bytes=None):
    check(request.content_type == "application/json", "需要 JSON 请求体", 415)
    if max_bytes is not None:
        check((request.content_length or 0) <= max_bytes, "请求体过大", 413)
    try:
        raw = await request.read()
        if max_bytes is not None:
            check(len(raw) <= max_bytes, "请求体过大", 413)
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_invalid_number)
    except Problem:
        raise
    except (ValueError, RecursionError):
        raise Problem("请求格式不正确") from None
    check(isinstance(data, dict), "请求必须是对象")
    return data


def integer(value, minimum=0, maximum=2**31 - 1):
    check(type(value) is int and minimum <= value <= maximum, "编号或数量无效")
    return value


def authenticated(request, store):
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    check(scheme.lower() == "bearer", "请先登录", 401)
    profile = store.profile_for_token(token)
    check(profile is not None, "请先登录，或重新登录已过期的账号", 401)
    return token, profile


def install(game, app, store=None):
    game.store = store or Store(game.cfg)
    game.cfg = game.store.cfg
    for room in game.rooms.values():
        room.store = game.store
    app.middlewares.append(errors)
    game.lag_reports = LagReports(game.store.path)
    app.cleanup_ctx.append(game.lag_reports.lifecycle)
    recent = set()

    async def report(request):
        _, profile = authenticated(request, game.store)
        data = await body(request, MAX_BYTES)
        validate_report(data, game.cfg.maps)
        # 仅用内存中的账号编号限流。检查和占位之间没有 await，多会话并发也只能写一条。
        pid = profile["playerId"]
        check(pid not in recent, "每 30 秒最多上报一次", 429)
        recent.add(pid)
        try:
            await game.lag_reports.run("insert", data)
        except (Problem, asyncio.CancelledError):
            # 诊断库暂不可用时，允许客户端稍后重试。
            recent.discard(pid)
            raise
        asyncio.get_running_loop().call_later(30, recent.discard, pid)
        return web.json_response({"ok": True})

    async def account(request):
        store = game.store
        action = request.path.split("/")[-1]
        data = await body(request) if request.method == "POST" else {}
        result = {}
        if action in ("register", "login"):
            token, p = await store.authenticate(data, action == "register")
            result["token"] = token
        else:
            token, p = authenticated(request, store)
            if action == "logout":
                store.logout(token)
                return web.json_response({"ok": True})
            if action == "equip":
                p = store.equip(p["playerId"], data)
            if action in ("buy", "draw"):
                p, result["prizes"] = store.transact(p["playerId"], action, data)
        reserved = game.reserved.get(p["playerId"])
        ttl = max(0.0, reserved[2] - game.now()) if reserved else 0.0
        return web.json_response({**result, "profile": p, "version": store.cfg.version, "rejoin": round(ttl, 2),
                                  "history": store.history(p["playerId"], public=True)},
                                 headers={"Cache-Control": "no-store"})

    app.router.add_get("/api/me", account)
    app.router.add_post("/api/performance", report)
    for action in ("register", "login", "equip", "buy", "draw", "logout"):
        app.router.add_post("/api/" + action, account)

    async def cleanup(app):
        game.store.close()
    app.on_cleanup.append(cleanup)


def _prepare(data, defaults, current, check_maps=False):
    """解析、生成导航均不在游戏计时线程里运行。"""
    validate(data, defaults)
    cfg = Config(data)
    if current.rules["player"] == cfg.rules["player"]:
        cfg.maps = current.maps
    reports = []
    if check_maps or current.rules["player"] != cfg.rules["player"]:
        for gmap in cfg.maps.values():
            nav = gmap.nav
            check(nav.xs, f"{gmap.name} 没有可通行路线，请检查人物尺寸")
            start = nav.nearest_node(*gmap.spawns_human[0][:3])
            reached = nav.reachable_from(start)

            def count(points):
                return sum(nav.nearest_node(*p[:3]) in reached for p in points)

            reports.append({
                "name": gmap.name, "nodes": len(nav.xs), "reachable": len(reached),
                "humans": [count(gmap.spawns_human), len(gmap.spawns_human)],
                "zombies": [count(gmap.spawns_zombie), len(gmap.spawns_zombie)],
                "holds": [count(gmap.holds), len(gmap.holds)],
            })
    return cfg, reports


def _trial(cfg, data):
    mode = data.get("mode")
    check(mode in ("infection", "coop", "tdm", "defuse"), "模式无效")
    rounds = integer(data.get("rounds"), 1, 9)
    check(str(rounds) in cfg.rules["match"]["rewards"], "赛制无效")
    check(mode == "infection" or rounds == 1, "该模式每场只结算一局")
    completed = integer(data.get("completed"), 1, rounds)
    training = data.get("training", False)
    check(type(training) is bool, "训练模式需为开关值")

    def payment(rank, played):
        return reward_preview(cfg.rules, mode, rounds, rank, played, completed, training)

    if "board" not in data:
        return payment(integer(data.get("rank"), 1, 16), integer(data.get("played"), 0, completed))
    rows = data["board"]
    check(isinstance(rows, list) and 1 <= len(rows) <= 16, "请提供 1～16 位参赛者")
    board = []
    for idx, row in enumerate(rows):
        check(isinstance(row, dict) and type(row.get("bot")) is bool, f"第 {idx+1} 行身份无效")
        board.append(dict(id=idx+1, bot=row["bot"], score=integer(row.get("score")),
                          played=integer(row.get("played"), 0, completed)))
    board.sort(key=lambda row: -row["score"])
    for row in board:
        row["rank"] = 1 + sum(other["score"] > row["score"] for other in board)
        row["reward"] = payment(row["rank"], row["played"]) if not row["bot"] else None
    return {"board": board}


def build_editor(game, game_port=7600):
    store = game.store

    @web.middleware
    async def local_only(request, handler):
        # 本机端口不接收代理转发和外部网页发起的写操作。
        port = request.transport.get_extra_info("sockname")[1]
        hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        check(request.remote == "127.0.0.1" and request.host in hosts
              and not any(h in request.headers for h in ("Forwarded", "X-Forwarded-For", "X-Real-IP")),
              "只允许开服机本地访问", 403)
        if request.method not in ("GET", "HEAD"):
            check(request.headers.get("Origin") == f"http://{request.host}"
                  and request.headers.get("X-Bio-Editor") == "local", "仅允许从本机管理页提交", 403)
        response = await handler(request)
        response.headers.update({
            "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": (
                "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
                f"style-src 'self' 'unsafe-inline'; frame-src http://127.0.0.1:{game_port} http://localhost:{game_port}")
        })
        return response

    app = web.Application(middlewares=[errors, local_only], client_max_size=1024 * 1024)

    async def page(request):
        return web.FileResponse(EDITOR / (request.path[1:] or "index.html"))

    async def current(request):
        return web.json_response({"version": store.cfg.version, "config": store.cfg.snapshot(),
                                  "defaults": store.defaults, "versions": store.versions(),
                                  "bounds": BOUNDS, "gamePort": game_port, "memory": store.memory})

    async def version(request):
        return web.json_response(store.version(int(request.match_info["id"])))

    async def performance(request):
        rid = request.match_info.get("id")
        if rid is None:
            return web.json_response(await game.lag_reports.run("list"))
        return web.json_response(await game.lag_reports.run("detail", int(rid)))

    async def edit_config(request):
        action = request.path.split("/")[-1]
        data = await body(request)
        config = data.get("config")
        if action == "publish":
            check(integer(data.get("base"), 1) == store.cfg.version, "该版本已被更新，请刷新并重新比较", 409)
        cfg, maps = await asyncio.to_thread(_prepare, config, store.defaults, store.cfg, action == "navigation")
        if action == "publish":
            v = store.publish(cfg, data["base"], data.get("note"))
            game.cfg = cfg
            return web.json_response({"version": v, "maps": maps})
        if action == "trial":
            return web.json_response(_trial(cfg, data))
        return web.json_response({"ok": True, "maps": maps})

    async def users(request):
        return web.json_response(store.users(request.query.get("q", "")))

    async def player(request):
        pid = int(request.match_info["id"])
        if request.method == "GET":
            p = store.profile(pid)
        else:
            data = await body(request)
            preview = data.get("preview", False)
            check(type(preview) is bool, "试算需为开关值")
            p = store.edit_player(pid, data, preview=preview)
        return web.json_response({"profile": p, "history": store.history(pid, 100)})

    async def audit(request):
        rows = store.db.execute("""SELECT player+100000 AS playerId,at,op AS id,kind,coins,points,details
                                  FROM ledger WHERE kind='admin' ORDER BY rowid DESC LIMIT 200""")
        return web.json_response([dict(row) | {"details": json.loads(row["details"])} for row in rows])

    for path in ("/", "/editor.js", "/editor.css"):
        app.router.add_get(path, page)
    app.router.add_get("/api/config", current)
    app.router.add_get("/api/performance", performance)
    app.router.add_get(r"/api/performance/{id:\d{1,18}}", performance)
    app.router.add_get(r"/api/versions/{id:\d{1,10}}", version)
    for action in ("publish", "trial", "validate", "navigation"):
        app.router.add_post("/api/" + action, edit_config)
    app.router.add_get("/api/users", users)
    app.router.add_get("/api/audit", audit)
    app.router.add_get(r"/api/users/{id:\d{1,10}}", player)
    app.router.add_post(r"/api/users/{id:\d{1,10}}", player)
    return app
