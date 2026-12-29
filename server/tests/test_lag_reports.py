"""只使用临时存档和回环端口，验证卡顿报告的权限、字段与独立存储。"""
import asyncio
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import Config, GameServer, Store, build_app, build_editor
from game.lag_reports import LIFETIME, MAX_BYTES


SAMPLE = dict(atMs=1000, phase="playing", players=8, width=1920, height=1080, frames=40,
              fps=39.8, p95Ms=35.4, gapMs=120.1, over33ms=3, turning=True, updateMs=1.2,
              submitMs=4.8, gpuMs=None, rttMs=50, snapshotMs=64.5, sendMs=51.8, corrections=0,
              drawCalls=150, triangles=900000, programAdds=1, serverHz=30, serverGapMs=34,
              serverWorkMs=1.5)
REPORT = dict(map="warehouse", mode="tdm", quality="smooth", reason="stall",
              samples=[SAMPLE, dict(SAMPLE, atMs=2100, rttMs=None, serverHz=None,
                                    serverGapMs=None, serverWorkMs=None)])
API = "/api/performance"


class LagReportsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "player.sqlite3"
        self.file = self.path.with_suffix(".performance.sqlite3")
        self.store = Store(Config(), self.path)
        self.game = GameServer(self.store.cfg)
        self.public = TestClient(TestServer(build_app(self.game, self.store)))
        self.editor = TestClient(TestServer(build_editor(self.game)))
        for client in self.public, self.editor:
            self.addAsyncCleanup(client.close)
            await client.start_server()
        self.auth = await self.login("test_reporter")

    async def login(self, name, action="register"):
        response = await self.public.post("/api/" + action, json=dict(username=name, password="temporary"))
        self.assertEqual(response.status, 200)
        return {"Authorization": "Bearer " + (await response.json())["token"]}

    async def recent(self):
        response = await self.editor.get(API)
        self.assertEqual(response.status, 200)
        return (await response.json())["reports"]

    async def test_private_read_and_independent_storage(self):
        for headers in ({}, {"Authorization": "Bearer invalid"}):
            result = await self.public.post(API, headers=headers, json=REPORT)
            self.assertEqual(result.status, 401)
        self.assertEqual(await self.recent(), [])
        before = int(time.time())
        result = await self.public.post(API, headers=self.auth, json=REPORT)
        self.assertEqual(await result.json(), {"ok": True})
        self.assertEqual(result.headers["Cache-Control"], "no-store")
        for path in (API, API + "/1"):
            self.assertIn((await self.public.get(path, headers=self.auth)).status, (404, 405))
            forwarded = await self.editor.get(path, headers={"X-Forwarded-For": "127.0.0.1"})
            self.assertEqual(forwarded.status, 403)
        [row] = await self.recent()
        self.assertLessEqual(before, row["at"])
        self.assertLessEqual(row["at"], int(time.time()))
        detail = await (await self.editor.get(API + "/1")).json()
        self.assertEqual(detail, dict(REPORT, id=1, at=row["at"]))
        detail["last"] = detail.pop("samples")[-1]
        self.assertEqual(row, detail)
        self.assertEqual((await self.editor.get(API + "/2")).status, 404)
        self.assertFalse(self.store.db.execute("SELECT 1 FROM sqlite_master WHERE name='reports'").fetchone())
        with closing(sqlite3.connect(self.file)) as db:
            self.assertEqual([r[1] for r in db.execute("PRAGMA table_info(reports)")], ["id", "at", "payload"])
            self.assertEqual(json.loads(db.execute("SELECT payload FROM reports").fetchone()[0]), REPORT)

    async def test_rejects_unknown_or_invalid_fields(self):
        invalid = [dict(REPORT, token="no"), dict(REPORT, map=[]), dict(REPORT, map="missing"),
                   dict(REPORT, quality="low"), dict(REPORT, mode="bad"), dict(REPORT, reason="free text"),
                   dict(REPORT, samples=[]), dict(REPORT, samples=[SAMPLE] * 11),
                   dict(REPORT, samples=[{"phase": "playing"}])]
        for update in (dict(name="no"), dict(atMs=True), dict(fps=False), dict(phase="nickname"),
                       dict(turning=1), dict(width=1.1), dict(players=-1), dict(gapMs=None),
                       dict(rttMs="80"), dict(submitMs=float("inf")), dict(gpuMs=float("nan"))):
            invalid.append(dict(REPORT, samples=[dict(SAMPLE, **update)]))
        for payload in invalid:
            response = await self.public.post(API, headers=self.auth, json=payload)
            self.assertEqual(response.status, 400)
        headers = dict(self.auth, **{"Content-Type": "application/json"})
        raw = json.dumps(REPORT)
        for payload in ('{"map":"dock",' + raw[1:], raw.replace("39.8", "1e999")):
            response = await self.public.post(API, headers=headers, data=payload)
            self.assertEqual(response.status, 400)
        self.assertEqual((await self.public.post(API, headers=self.auth, data=raw)).status, 415)
        padded = raw.ljust(MAX_BYTES)
        self.assertEqual((await self.public.post(API, headers=headers, data=padded + " ")).status, 413)
        self.assertEqual(await self.recent(), [])
        self.assertEqual((await self.public.post(API, headers=headers, data=padded)).status, 200)

    async def test_rate_limit_shared_by_sessions_and_independent_per_user(self):
        second = await self.login("test_reporter", "login")
        other = await self.login("other")
        responses = await asyncio.gather(*(self.public.post(API, headers=h, json=REPORT)
                                           for h in (self.auth, second, other)))
        self.assertEqual(sorted(r.status for r in responses), [200, 200, 429])
        self.assertEqual([r["id"] for r in await self.recent()], [2, 1])

    async def test_memory_mode_is_isolated_and_requires_login(self):
        game = GameServer(Config())
        async with TestClient(TestServer(build_app(game))) as public, \
                TestClient(TestServer(build_editor(game))) as editor:
            self.assertEqual(game.lag_reports.path, ":memory:")
            self.assertEqual((await public.post(API, json=REPORT)).status, 401)
            credentials = {"username": "test_editor", "password": "temporary"}
            account = await (await public.post("/api/register", json=credentials)).json()
            headers = {"Authorization": "Bearer " + account["token"]}
            self.assertEqual((await public.post(API, headers=headers, json=REPORT)).status, 200)
            self.assertEqual(len((await (await editor.get(API)).json())["reports"]), 1)
            self.assertEqual(await self.recent(), [])

    async def test_busy_reports_do_not_block_lobby(self):
        self.assertEqual(await self.recent(), [])
        with closing(sqlite3.connect(self.file)) as lock:
            lock.execute("BEGIN EXCLUSIVE")
            upload = asyncio.create_task(self.public.post(API, headers=self.auth, json=REPORT))
            try:
                for _ in range(100):
                    if self.game.lag_reports._pending or upload.done():
                        break
                    await asyncio.sleep(.001)
                self.assertEqual((await self.public.get("/api/info")).status, 200)
                self.assertFalse(upload.done())
            finally:
                lock.rollback()
                result = await upload
        self.assertEqual(result.status, 200)

    async def test_retention_and_listing_limit(self):
        self.assertEqual(await self.recent(), [])
        now = int(time.time())
        with closing(sqlite3.connect(self.file)) as db:
            with db:
                db.executemany("INSERT INTO reports(at,payload) VALUES (?,?)",
                               [(now, json.dumps(REPORT))] * 1002)
            result = await self.public.post(API, headers=self.auth, json=REPORT)
            self.assertEqual(result.status, 200)
            self.assertEqual(db.execute("SELECT count(*),MIN(id) FROM reports").fetchone(), (1000, 4))
            with db:
                db.execute("UPDATE reports SET at=? WHERE id=1003", (now - LIFETIME,))
            self.assertEqual((await self.editor.get(API + "/1003")).status, 404)
            self.assertEqual(db.execute("SELECT count(*) FROM reports").fetchone()[0], 999)
            self.assertEqual([r["id"] for r in await self.recent()], list(range(1002, 902, -1)))

    async def test_can_retry_when_storage_is_temporarily_busy(self):
        self.assertEqual(await self.recent(), [])
        with closing(sqlite3.connect(self.file)) as lock:
            lock.execute("BEGIN EXCLUSIVE")
            self.assertEqual((await self.public.post(API, headers=self.auth, json=REPORT)).status, 503)
            lock.rollback()
        self.assertEqual((await self.public.post(API, headers=self.auth, json=REPORT)).status, 200)
        self.assertEqual(len(await self.recent()), 1)


if __name__ == "__main__":
    unittest.main()
