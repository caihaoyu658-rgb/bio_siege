"""开服机本地账户和流水。所有资产只在此处写入，连接由主事件循环独占。"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

from .config import Config, DEFAULT_PROTECTION, upgrade_snapshot, valid_protection

OWNED = {"weapon": "weapons", "skin": "ownedSkins", "human": "humans", "hero": "heroes", "zombie": "zombies"}
CURRENCIES = ("coins", "points")
MAX_MONEY = 10**12


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class Problem(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def check(condition, message, status=400):
    if not condition:
        raise Problem(message, status)


def _current(value, expected):
    return type(value) is int and value == expected


def label(value, field="昵称", limit=12):
    check(isinstance(value, str) and 1 <= len(value.strip()) <= limit
          and not re.search(r'[\x00-\x1f\x7f<>\ud800-\udfff]', value), f"{field}需为 1～{limit} 个有效字符")
    return value.strip()


def _note(value, default, limit):
    return label(default if value is None or value == "" else value, "备注", limit)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _digest(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)


def owned(profile):
    return {item for field in OWNED.values() for item in profile[field]}


def chances(catalog, pool, inventory):
    return {k: v for k, v in pool["weights"].items()
            if v > 0 and k not in inventory and catalog["items"][k]["enabled"]}


class Store:
    def __init__(self, cfg: Config, path=":memory:"):
        self.memory = str(path) == ":memory:"
        self.path = None if self.memory else Path(path)
        if not self.memory:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=1.0)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA foreign_keys = ON;
            PRAGMA journal_mode = WAL;
            PRAGMA synchronous = NORMAL;
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                salt BLOB NOT NULL,
                digest BLOB NOT NULL,
                profile TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                player INTEGER NOT NULL REFERENCES accounts(id),
                expires INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ledger (
                player INTEGER NOT NULL REFERENCES accounts(id),
                op TEXT NOT NULL,
                kind TEXT NOT NULL,
                at INTEGER NOT NULL,
                coins INTEGER NOT NULL,
                points INTEGER NOT NULL,
                details TEXT NOT NULL,
                PRIMARY KEY (player,op)
            );
            CREATE INDEX IF NOT EXISTS ledger_time ON ledger(player,at);
            CREATE TABLE IF NOT EXISTS versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                at INTEGER NOT NULL,
                note TEXT NOT NULL,
                data TEXT NOT NULL
            );
        """)
        self._hash_slots = asyncio.Semaphore(2)
        self.defaults = deepcopy(cfg.snapshot())
        with self._transaction():
            row = self.db.execute("SELECT * FROM versions ORDER BY id DESC LIMIT 1").fetchone()
            if not row:
                self.db.execute("INSERT INTO versions(at,note,data) VALUES(?,?,?)",
                                (int(time.time()), "初始配置", encode(cfg.snapshot())))
        legacy = False
        if row:
            snapshot = json.loads(row["data"])
            legacy = "falcon" not in snapshot["economy"]["items"]
            cfg = Config(snapshot, row["id"])
        self.cfg = cfg
        cfg.store = self
        if legacy and "falcon" in cfg.economy["starter"]:
            # 初始包只在注册时发放。旧账号一次性补发，服主后续收回时不重复赠送。
            with self._transaction():
                if self.db.execute("PRAGMA user_version").fetchone()[0] == 0:
                    for account in self.db.execute("SELECT id, profile FROM accounts").fetchall():
                        p = self._read(account)
                        if "falcon" not in p["heroes"]:
                            self._grant(p, "falcon")
                            self._write(account["id"], p, "starter:falcon", "register", 0, 0, {"prizes": ["falcon"]})
                    self.db.execute("PRAGMA user_version = 1")

    def close(self):
        self.db.close()

    @contextmanager
    def _transaction(self):
        # 读档前取得写事务，跨进程开启同一数据库时也不会覆盖其他写入。
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            yield

    def new_profile(self, nickname, pid=0):
        e = self.cfg.economy
        base = {"playerId": pid, "nickname": nickname, "revision": 0, "coins": e["coins"], "points": e["points"],
                "skins": {}, "loadout": [], **DEFAULT_PROTECTION, **{key: [] for key in OWNED.values()}}
        for key in e["starter"]:
            self._grant(base, key)
        self._repair(base)
        return base

    @staticmethod
    def _read(row):
        check(row is not None, "找不到这个玩家", 404)
        # 旧档读时补齐免费防具选项，不批量重写账号或修改存档版本。
        return {**DEFAULT_PROTECTION, **json.loads(row["profile"])}

    def profile(self, pid):
        return self._read(self.db.execute("SELECT profile FROM accounts WHERE id=?", (pid - 100000,)).fetchone())

    def profile_for_token(self, token):
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{40,80}", token):
            return None
        row = self.db.execute("""SELECT profile FROM sessions JOIN accounts ON accounts.id=sessions.player
                              WHERE token=? AND expires>?""", (_token_hash(token), int(time.time()))).fetchone()
        return self._read(row) if row else None

    def logout(self, token):
        with self.db:
            self.db.execute("DELETE FROM sessions WHERE token=?", (_token_hash(token),))

    async def authenticate(self, data, register=False):
        name = label(data.get("username"), "账号", 32)
        username = name.casefold()
        check(re.fullmatch(r"[\w.-]{2,32}", username), "账号须为 2～32 个中英文、数字或 . _ - 字符")
        password = data.get("password")
        check(isinstance(password, str) and 6 <= len(password) <= 128 and not re.search(r"[\ud800-\udfff]", password),
              "密码须为 6～128 个字符")
        row = self.db.execute("SELECT * FROM accounts WHERE username=?", (username,)).fetchone()
        check(not register or not row, "该账号已存在", 409)
        salt = row["salt"] if row else secrets.token_bytes(16)
        async with self._hash_slots:
            digest = await asyncio.to_thread(_digest, password, salt)
        with self.db:
            if register:
                raw = data.get("nickname", "")
                nickname = label(name[:12] if raw == "" else raw)
                try:
                    cur = self.db.execute("INSERT INTO accounts(username,salt,digest,profile) VALUES(?,?,?,?)",
                                          (username, salt, digest, "{}"))
                except sqlite3.IntegrityError:
                    raise Problem("该账号已存在", 409) from None
                pid = cur.lastrowid + 100000
                # 主键和公开 ID 做区分，数据库不对外暴露自增序号。
                profile = self.new_profile(nickname, pid)
                self._write(cur.lastrowid, profile, "starter", "register", profile["coins"], profile["points"],
                            {"prizes": self.cfg.economy["starter"]})
                uid = cur.lastrowid
            else:
                check(row and hmac.compare_digest(row["digest"], digest), "账号或密码错误", 401)
                uid = row["id"]
            token = secrets.token_urlsafe(32)
            now = int(time.time())
            self.db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            self.db.execute("INSERT INTO sessions VALUES(?,?,?)", (_token_hash(token), uid, now + 30 * 86400))
        return token, self.profile(uid + 100000)

    def history(self, pid, count=50, *, public=False):
        rows = self.db.execute("""SELECT op AS id,kind,at,coins,points,details FROM ledger
                               WHERE player=? ORDER BY at DESC,rowid DESC LIMIT ?""", (pid - 100000, count))
        records = [dict(row) | {"details": json.loads(row["details"])} for row in rows]
        if public:
            for entry in records:
                if entry["kind"] == "admin":
                    for field in ("before", "after", "note"):
                        entry["details"].pop(field, None)
        return records

    def _grant(self, player, key):
        item = self.cfg.economy["items"].get(key)
        check(item is not None, "未知物品")
        bag = player[OWNED[item["kind"]]]
        check(key not in bag, "已经拥有该物品")
        bag.append(key)

    def _repair(self, player):
        """收回在用物品，默认回退到账号已有的初始装备。不能留下空槽。"""
        starter = self.cfg.economy["starter"]

        def fallback(current, choices):
            if current in choices:
                return current
            check(choices, "须保留至少一名普通人、感染体和一套三槽装备")
            return next((k for k in starter if k in choices), choices[0])

        previous = player["loadout"]
        player["loadout"] = [fallback(previous[i] if i < len(previous) else None,
                                      [k for k in player["weapons"] if k in slot])
                             for i, slot in enumerate(self.cfg.slots)]
        player["human"] = fallback(player.get("human"), player["humans"])
        player["zclass"] = fallback(player.get("zclass"), player["zombies"])
        player["skins"] = {k: v for k, v in player["skins"].items()
                           if k in player["weapons"] and v in player["ownedSkins"]}

    def _write(self, uid, player, op, kind, coins, points, details):
        for field in CURRENCIES:
            check(type(player[field]) is int and 0 <= player[field] <= MAX_MONEY, "余额超出允许范围")
        player["revision"] += 1
        self.db.execute("UPDATE accounts SET profile=? WHERE id=?", (encode(player), uid))
        self.db.execute("INSERT INTO ledger VALUES(?,?,?,?,?,?,?)", (
            uid, op, kind, int(time.time()), coins, points, encode({"version": self.cfg.version, **details})))

    def _existing(self, pid, op):
        row = self.db.execute("SELECT details FROM ledger WHERE player=? AND op=?", (pid - 100000, op)).fetchone()
        return json.loads(row["details"]) if row else None

    def _equip(self, p, data):
        if "bioSuit" in data or "armor" in data:
            bio_suit, armor = data.get("bioSuit", p["bioSuit"]), data.get("armor", p["armor"])
            check(valid_protection(bio_suit, armor), "请选择有效的防化服或护甲")
            p.update(bioSuit=bio_suit, armor=armor)
        if "nickname" in data:
            p["nickname"] = label(data["nickname"])
        if "loadout" in data:
            choices = data["loadout"]
            check(isinstance(choices, list) and len(choices) == 3 and
                  all(k in slot and k in p["weapons"] for k, slot in zip(choices, self.cfg.slots)),
                  "装备未拥有或槽位不匹配")
            p["loadout"] = choices
        for field, bag in (("human", "humans"), ("zclass", "zombies")):
            if field in data:
                check(data[field] in p[bag], "未拥有该角色")
                p[field] = data[field]
        if "skins" in data:
            skins = data["skins"]
            check(isinstance(skins, dict), "皮肤选择应为武器与皮肤的对应表")
            chosen = {}
            for weapon, sid in skins.items():
                if sid in ("", None):
                    continue
                check(weapon in p["weapons"] and sid in p["ownedSkins"]
                      and self.cfg.economy["items"][sid]["weapon"] == weapon, "武器或皮肤未拥有，或搭配错误")
                chosen[weapon] = sid
            p["skins"] = chosen

    def equip(self, pid, data):
        with self._transaction():
            p = self.profile(pid)
            check(_current(data.get("revision", p["revision"]), p["revision"]), "存档已更新，请重新确认", 409)
            before = encode(p)
            self._equip(p, data)
            if encode(p) != before:
                self._write(pid - 100000, p, secrets.token_hex(12), "equip", 0, 0, {"loadout": p["loadout"]})
        return p

    def reward(self, player_id, txid, coins, points, details):
        op = "reward:" + str(txid)
        check(all(type(v) is int and v >= 0 for v in (coins, points)), "奖励必须是非负整数")
        with self._transaction():
            p = self.profile(player_id)
            if not self._existing(player_id, op):
                p["coins"] += coins
                p["points"] += points
                self._write(player_id - 100000, p, op, "reward", coins, points, details)
        return p

    def transact(self, pid, kind, data):
        rid = data.get("requestId")
        check(isinstance(rid, str) and re.fullmatch(r"[\w.:-]{1,128}", rid), "请求编号缺失或无效")
        op = f"{kind}:{rid}"
        with self._transaction():
            p = self.profile(pid)
            old = self._existing(pid, op)
            if old is not None:
                same_request = ([data.get("item")] == old["prizes"] if kind == "buy"
                                else data.get("pool") == old["pool"] and
                                _current(data.get("count", 1), len(old["prizes"])))
                check(same_request, "该请求编号已用于另一笔交易", 409)
                return p, old["prizes"]
            check(_current(data.get("version"), self.cfg.version), "价格或奖池已更新，请刷新后重新确认", 409)
            if "revision" in data:
                check(_current(data["revision"], p["revision"]), "资产已更新，请刷新后重新确认", 409)
            catalog = self.cfg.economy
            details = {}
            if kind == "buy":
                item_id = data.get("item")
                check(isinstance(item_id, str), "缺少商品编号")
                item = catalog["items"].get(item_id)
                check(item and item["enabled"] and item["shop"], "商品未上架")
                check(item_id not in owned(p), "已经拥有该物品")
                if item["kind"] == "skin":
                    check(item["weapon"] in p["weapons"], "购买皮肤前请先获得武器本体")
                prizes = [item_id]
            else:
                pool_id = data.get("pool")
                check(kind == "draw" and isinstance(pool_id, str), "未知抽奖请求")
                item = catalog["pools"].get(pool_id)
                check(item and item["enabled"], "奖池未开放")
                weights = chances(catalog, item, owned(p))
                count = data.get("count", 1)
                check(type(count) is int and 1 <= count <= 100, "抽取数量无效")
                check(weights, "已集齐，不能继续抽取")
                check(count <= len(weights), f"只剩 {len(weights)} 件可抽，请重新选择数量")
                prizes = []
                details = {"pool": pool_id, "poolName": item["name"], "weights": dict(weights)}
                for _ in range(count):
                    pick = secrets.randbelow(sum(weights.values()))
                    for k, weight in weights.items():
                        pick -= weight
                        if pick < 0:
                            prizes.append(k)
                            break
                    del weights[prizes[-1]]
            currency = item["currency"]
            amount = len(prizes) * item["price"]
            check(p[currency] >= amount, "余额不足")
            p[currency] -= amount
            for key in prizes:
                self._grant(p, key)
            self._write(pid - 100000, p, op, kind, -amount if currency == "coins" else 0,
                        -amount if currency == "points" else 0, {**details, "prizes": prizes})
        return p, prizes

    def users(self, query, limit=100):
        query = query.strip().lstrip("#").casefold()
        rows = self.db.execute("SELECT username,profile FROM accounts ORDER BY id DESC")
        found = []
        for row in rows:
            p = self._read(row)
            if not query or query in row["username"] or query in p["nickname"].casefold() or query == str(p["playerId"]):
                found.append({"username": row["username"], **{k: p[k] for k in (
                    "playerId", "nickname", "coins", "points", "revision")}})
                if len(found) >= limit:
                    break
        return found

    def edit_player(self, pid, data, *, preview=False):
        """手工修订使用整个目标背包和预期版本，避免并发扣款被覆盖。"""
        with self._transaction():
            p = self.profile(pid)
            check(_current(data.get("revision"), p["revision"]), "玩家资产已变化，请重新加载玩家", 409)
            before = dict(p)
            if "inventory" in data:
                inventory = data["inventory"]
                check(isinstance(inventory, list) and all(isinstance(k, str) for k in inventory), "物品列表无效")
                for field in OWNED.values():
                    p[field] = []
                for item in inventory:
                    self._grant(p, item)
                self._repair(p)
            for k in CURRENCIES:
                if k in data:
                    check(type(data[k]) is int and 0 <= data[k] <= MAX_MONEY,
                          "金额仅允许非负整数")
                    p[k] = data[k]
            self._equip(p, data)
            if not preview and p != before:
                self._write(pid - 100000, p, "admin:" + secrets.token_hex(12), "admin",
                            p["coins"] - before["coins"], p["points"] - before["points"],
                            {"note": _note(data.get("note"), "本机调整", 80),
                             "before": before, "after": p, "prizes": sorted(owned(p) - owned(before)),
                             "removed": sorted(owned(before) - owned(p))})
        return p

    def versions(self):
        return [dict(row) for row in self.db.execute("SELECT id,at,note FROM versions ORDER BY id DESC LIMIT 200")]

    def version(self, number):
        row = self.db.execute("SELECT data FROM versions WHERE id=?", (number,)).fetchone()
        check(row is not None, "找不到该版本", 404)
        return upgrade_snapshot(json.loads(row["data"]))

    def publish(self, cfg: Config, base, note):
        with self._transaction():
            latest = self.db.execute("SELECT MAX(id) FROM versions").fetchone()[0]
            check(_current(base, latest) and base == self.cfg.version, "其他页面已发布，请刷新并重新比较", 409)
            result = self.db.execute("INSERT INTO versions(at,note,data) VALUES (?,?,?)",
                                     (int(time.time()), _note(note, "本机发布", 100),
                                      encode(cfg.snapshot())))
            cfg.version = result.lastrowid
        self.cfg = cfg
        cfg.store = self
        return cfg.version
