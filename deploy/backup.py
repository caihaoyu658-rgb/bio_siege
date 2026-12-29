"""为运行中的 BIO SIEGE 制作一致的 SQLite 快照。"""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory


def backup(source: Path, directory: Path) -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = directory / f"siege-{stamp}.sqlite3"
    with TemporaryDirectory(dir=directory) as tmp:
        snapshot = Path(tmp) / "snapshot.sqlite3"
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src, \
                closing(sqlite3.connect(snapshot)) as dst:
            src.backup(dst, pages=256, sleep=0.05)
            dst.execute("PRAGMA journal_mode=DELETE")
            if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or \
                    dst.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("存档校验失败")
            if not dst.execute("SELECT 1 FROM versions LIMIT 1").fetchone():
                raise RuntimeError("缺少游戏配置")
            count = dst.execute("SELECT count(*) FROM accounts").fetchone()[0]
        target.hardlink_to(snapshot)
    print(f"{target.name} 已校验，账号数 {count}")
    snapshots = sorted(p for p in directory.iterdir()
                       if re.fullmatch(r"siege-\d{8}T\d{12}Z\.sqlite3", p.name)
                       and p.is_file() and not p.is_symlink())
    for old in snapshots[:-14]:
        old.unlink()


if __name__ == "__main__":
    backup(Path("/var/lib/bio-siege/siege.sqlite3"), Path("/var/backups/bio-siege"))
