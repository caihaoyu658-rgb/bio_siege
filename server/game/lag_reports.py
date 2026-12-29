"""卡顿报告只接收预定义指标，单独的 SQLite 连接始终在同一后台线程运行。"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import time

from .store import Problem, check, encode

MAX_BYTES = 24 * 1024
MAX_REPORTS = 1000
LIFETIME = 7 * 24 * 3600
FIELDS = {"map", "mode", "quality", "reason", "samples"}
COUNTS = {"atMs", "players", "width", "height", "frames", "over33ms", "corrections",
          "drawCalls", "triangles", "programAdds"}
OPTIONAL = {"gpuMs", "rttMs", "serverHz", "serverGapMs", "serverWorkMs"}
NUMBERS = COUNTS | OPTIONAL | {"fps", "p95Ms", "gapMs", "updateMs", "submitMs", "snapshotMs", "sendMs"}
SAMPLE = NUMBERS | {"phase", "turning"}


def validate_report(data, maps):
    # 不允许透传任意字符串或扩展字段，避免误传昵称、房间码、输入事件或身份凭据。
    check(data.keys() == FIELDS, "报告字段不正确")
    check(isinstance(data["map"], str) and data["map"] in maps, "地图无效")
    check(data["mode"] in ("infection", "coop", "tdm", "defuse"), "模式无效")
    check(data["quality"] in ("smooth", "full"), "画质无效")
    check(data["reason"] in ("stall", "fps", "rtt", "snapshot", "server"), "报告原因无效")
    samples = data["samples"]
    check(isinstance(samples, list) and 1 <= len(samples) <= 10, "需要 1～10 个样本")
    for row in samples:
        check(isinstance(row, dict) and row.keys() == SAMPLE, "样本字段不正确")
        check(row["phase"] in ("waiting", "prep", "playing", "ended"), "阶段无效")
        check(type(row["turning"]) is bool, "转向标记无效")
        for key in NUMBERS:
            value = row[key]
            if value is None and key in OPTIONAL:
                continue
            # 双边比较同时排除 NaN 和正负无穷，禁止 Python 把布尔值当作整数。
            check((type(value) is int or (key not in COUNTS and type(value) is float))
                  and 0 <= value <= 10**10, "样本数值无效")


class LagReports:
    def __init__(self, save_path: Path | None):
        self.path = save_path.with_suffix(".performance.sqlite3") if save_path else ":memory:"
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="lag-reports")
        self._db = None
        self._pending = 0

    def _open(self):
        if self._db is None:
            db = sqlite3.connect(self.path, timeout=0.5)
            try:
                db.execute("""CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, payload TEXT NOT NULL
                )""")
                db.execute("CREATE INDEX IF NOT EXISTS reports_at ON reports(at)")
            except sqlite3.Error:
                db.close()
                raise
            self._db = db
        return self._db

    def _execute(self, operation, arg):
        db = self._open()
        now = int(time.time())
        with db:
            db.execute("DELETE FROM reports WHERE at <= ?", (now - LIFETIME,))
            if operation == "insert":
                db.execute("INSERT INTO reports(at,payload) VALUES(?,?)", (now, encode(arg)))
                db.execute("""DELETE FROM reports WHERE id <=
                    (SELECT id FROM reports ORDER BY id DESC LIMIT 1 OFFSET ?)""", (MAX_REPORTS,))
        # 先提交清理结果，查不到过期记录时返回 404 也不会回滚删除。
        if operation == "list":
            reports = []
            for rid, at, payload in db.execute("SELECT id,at,payload FROM reports ORDER BY id DESC LIMIT 100"):
                report = json.loads(payload)
                report["last"] = report.pop("samples")[-1]
                reports.append(dict(id=rid, at=at, **report))
            return {"reports": reports}
        if operation == "detail":
            row = db.execute("SELECT at,payload FROM reports WHERE id=?", (arg,)).fetchone()
            check(row is not None, "找不到该报告或已过期", 404)
            return dict(id=arg, at=row[0], **json.loads(row[1]))

    async def run(self, operation, arg=None):
        # 高峰时丢弃额外的诊断请求，不让日志队列挤占游戏内存。
        check(self._pending < 32, "卡顿报告繁忙，请稍后再试", 429)
        self._pending += 1
        try:
            return await asyncio.get_running_loop().run_in_executor(self._worker, self._execute, operation, arg)
        except sqlite3.Error:
            raise Problem("卡顿报告暂不可用", 503) from None
        finally:
            self._pending -= 1

    async def _sweep(self):
        while True:
            try:
                await self.run("prune")
            except Problem:
                # 诊断库不可用不应阻止游戏启动，下一次请求会重试。
                pass
            await asyncio.sleep(3600)

    def _close(self):
        if self._db is not None:
            self._db.close()

    async def lifecycle(self, app):
        task = asyncio.create_task(self._sweep())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await asyncio.get_running_loop().run_in_executor(self._worker, self._close)
            self._worker.shutdown(wait=False)
