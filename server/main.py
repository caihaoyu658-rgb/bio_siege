"""生化围城 服务端入口。

    python server/main.py                  默认 7600 端口
    python server/main.py --port 8000 --bots 12

游戏端口提供网页客户端、账号接口、大厅信息和游戏 WebSocket。
管理端口默认 7601，仅在开服机 127.0.0.1 上提供配置和玩家管理页面。
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import socket
import sys
from pathlib import Path

from aiohttp import web

sys.path.insert(0, str(Path(__file__).resolve().parent))

from game.config import Config  # noqa: E402
from game.server import GameServer  # noqa: E402
from game.account_api import build_editor, install  # noqa: E402
from game.store import Store  # noqa: E402

DIST = Path(__file__).resolve().parent.parent / "client" / "dist"


def lan_ip() -> str:
    """本机在局域网里的地址，告诉朋友连这个。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))     # UDP 的 connect 不会真的发包，只是让系统选一块网卡
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


async def index(request: web.Request) -> web.StreamResponse:
    page = DIST / "index.html"
    if not page.exists():
        return web.Response(text="客户端还没有打包。请先运行 scripts/start.bat，或者在 client 目录下执行 npm run build。",
                            content_type="text/plain", charset="utf-8")
    return web.FileResponse(page, headers={"Cache-Control": "no-cache"})


def build_app(game: GameServer, store: Store | None = None) -> web.Application:
    app = web.Application(client_max_size=32 * 1024)
    install(game, app, store)
    app.router.add_get("/ws", game.handle_ws)
    app.router.add_get("/api/info", game.handle_info)
    app.router.add_get("/", index)
    if DIST.exists():
        app.router.add_static("/", DIST)

    async def game_loop(app: web.Application):
        task = asyncio.create_task(game.run())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    app.cleanup_ctx.append(game_loop)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="生化围城 服务端")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=7600)
    parser.add_argument("--admin-port", type=int, help="管理端口，默认 7601，仅监听 127.0.0.1")
    parser.add_argument("--demo", action="store_true", help="内存测试模式，允许游客且不保存账号")
    parser.add_argument("--database", type=Path, default=Path(__file__).parent / "data" / "siege.sqlite3")
    parser.add_argument("--bots", type=int, default=None, help="每个房间用机器人补到多少人（默认见 shared/rules.json）")
    parser.add_argument("--prep-time", type=float, default=None, help="准备阶段秒数（调试时可以改短）")
    parser.add_argument("--round-time", type=float, default=None, help="每局秒数（调试时可以改短）")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    log = logging.getLogger("bio_siege")
    store = Store(Config(), ":memory:" if args.demo else args.database)
    cfg = store.cfg
    if args.prep_time is not None:
        cfg.rules["prepTime"] = args.prep_time
    if args.round_time is not None:
        cfg.rules["roundTime"] = args.round_time
    for gmap in cfg.maps.values():
        nav = gmap.nav        # 提前生成寻路网格，免得第一个机器人出生时卡一下
        log.info("地图 %s：%d 个盒子，%d 个寻路节点", gmap.name, len(gmap.boxes), len(nav.xs))
    game = GameServer(cfg, args.bots)
    app = build_app(game, store)
    admin_port = args.admin_port if args.admin_port is not None else (0 if args.demo else 7601)
    if admin_port and admin_port == args.port:
        parser.error("游戏端口和管理端口不能相同，请指定其他 --admin-port")

    async def local_editor(app):
        admin = web.AppRunner(build_editor(game, args.port), access_log=None)
        await admin.setup()
        try:
            try:
                await web.TCPSite(admin, "127.0.0.1", admin_port).start()
            except OSError as exc:
                raise SystemExit(f"管理端口 {admin_port} 无法启动，请检查占用或更改 --admin-port。{exc}") from exc
            log.info("本机管理台    http://localhost:%d/（免密，仅开服机可访问）", admin.addresses[0][1])
            yield
        finally:
            await admin.cleanup()

    app.cleanup_ctx.append(local_editor)
    log.info("玩家存档      %s", "游客测试模式，本次修改不会保留" if args.demo else args.database)
    log.info("本机打开      http://localhost:%d", args.port)
    log.info("局域网的朋友  http://%s:%d", lan_ip(), args.port)
    web.run_app(app, host=args.host, port=args.port, print=None, access_log=None)


if __name__ == "__main__":
    main()
