"""离线人机回归。例：python tools/balance.py greenhouse 1 --size=8 --tdm --difficulty

用 --all-modes --all-sizes --difficulty 覆盖所有公开配置。--seed=N 可重复使用同一组随机数。
--sweep 比较不同硬直和迟疑时间。每条输出保留种子、人数、难度、服务端帧耗时及堵路位置。
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from game.bots import BotBrain  # noqa: E402
from game.config import Config, room_sizes  # noqa: E402
from game.entity import HUMAN, Player  # noqa: E402
from game.gunfight import GunfightRoom  # noqa: E402
from game.room import ENDED, PLAYING, Room  # noqa: E402


SIZE_OPTIONS = sorted(set(room_sizes("infection")) | set(room_sizes("tdm")))


class NullConn:
    def __init__(self) -> None:
        self.kills = 0

    def send(self, text: str) -> None:
        if '"t":"kill"' in text:
            self.kills += 1


def simulate(cfg: Config, map_id: str, rounds: int, players: int, seed: int,
             mode: str = "infection", difficulty: str = "normal") -> dict:
    lengths, survivors, contacts, ticks, lifetimes = [], [], [], [], []
    blocked, jumps, skills, kills = 0, 0, 0, 0
    longest, shared, assists, cover = 0, 0, 0, 0
    winners, positions, holds = Counter(), Counter(), Counter()
    for index in range(rounds):
        random.seed(seed+index)
        counter = iter(range(1, 100000))
        args = (cfg.maps[map_id], cfg, counter.__next__, players)
        if mode == "tdm":
            room = GunfightRoom(*args, difficulty=difficulty)
        else:
            room = Room(*args, mode=mode, difficulty=difficulty)
        conn = NullConn()
        # 房间需要一个有连接的角色，观察员也交给 BotBrain 驱动。
        me = Player(next(counter), "观察员", conn, cfg)
        me.brain = BotBrain(me)
        room.join(me)
        rate = room.rules["tickRate"]
        dt = 1 / rate
        limit = ((room.limits["prepTime"]+room.limits["duration"]) if mode == "tdm" else
                 (room.rules["prepTime"]+room.rules["roundTime"]))
        start = None
        live = {}
        brains = set()
        for step in range(1, math.ceil((limit+4)*rate)):
            t = step * dt
            before = time.perf_counter()
            room.tick(t, dt)
            ticks.append((time.perf_counter()-before)*1000)
            if room.state == ENDED:
                break
            if room.state != PLAYING:
                continue
            if start is None:
                start = t
                for p in room.players.values():
                    if p.brain and p.brain.hold and p.team == HUMAN:
                        holds[tuple(round(v, 1) for v in p.brain.hold)] += 1
            for p in room.players.values():
                if p.brain:
                    brains.add(p.brain)
                if p.alive and p.team == HUMAN:
                    live.setdefault(p.id, t)
                elif p.id in live:
                    lifetimes.append(t-live.pop(p.id))
        if room.state != ENDED or start is None:
            raise RuntimeError(f"房间未正常结束 {mode} {map_id} {room.state} seed={seed+index}")
        lifetimes.extend(t-born for born in live.values())
        lengths.append(t-start)
        kills += conn.kills
        winners[room.winner] += 1
        survivors.append(sum(p.team == HUMAN and p.alive for p in room.players.values()))
        first = min((b.first_contact for b in brains if b.first_contact is not None), default=None)
        if first is not None:
            contacts.append(max(0, first-start))
        for b in brains:
            longest = max(longest, b.max_stalls)
            shared += b.shared_hints
            assists += b.assists
            cover += b.cover_moves
            jumps += b.jump_fails
            skills += b.skill_uses
            blocked += b.blocked_time
            positions.update(b.blocked_cells)
    def mean(values):
        return round(sum(values)/len(values), 2) if values else None
    def top(counts):
        return [[list(point), n] for point, n in counts.most_common(3)]
    ticks.sort()
    return {"种子": seed, "局数": rounds, "胜率": {k:round(n/rounds, 3) for k, n in winners.items()},
            "首遇秒": mean(contacts), "平均时长": mean(lengths), "每条命秒": mean(lifetimes),
            "人类存活": mean(survivors), "击杀/局": round(kills/rounds, 1),
            "堵路秒/局": round(blocked/rounds, 1), "重复堵路": sum(n-1 for n in positions.values()),
            "最长连续堵路秒":longest, "队友线索/局": round(shared/rounds, 1),
            "主动支援/局":round(assists/rounds, 1), "选择撤退/局":round(cover/rounds, 1),
            "高频堵点":top(positions), "常用守点":top(holds),
            "跳跃失败/局": round(jumps/rounds, 1), "技能发动/局": round(skills/rounds, 1),
            "帧耗时ms": {"p50": round(ticks[len(ticks)//2], 3), "p95":round(ticks[int(len(ticks)*0.95)], 3),
                         "p99":round(ticks[int(len(ticks)*0.99)], 3), "最大":round(ticks[-1], 3)}}


def main() -> None:
    cfg = Config()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("args", nargs="*", metavar="地图或次数")
    parser.add_argument("--size", type=int, choices=SIZE_OPTIONS)
    parser.add_argument("--seed", type=int, default=11)
    for opt in ("coop", "tdm", "all-modes", "all-sizes", "difficulty", "sweep"):
        parser.add_argument("--"+opt, action="store_true")
    options = parser.parse_args()
    for entry in options.args:
        if not entry.isdigit() and entry not in cfg.maps:
            parser.error(f"未知地图 {entry}")
    map_ids = [a for a in options.args if a in cfg.maps] or list(cfg.maps)
    rounds = max(1, next((int(a) for a in options.args if a.isdigit()), 1))
    modes = (("infection", "coop", "tdm") if options.all_modes else
             ("tdm",) if options.tdm else ("coop",) if options.coop else ("infection",))
    if options.size and not options.all_sizes:
        modes = tuple(m for m in modes if m == "coop" or options.size in room_sizes(m))
        if not modes:
            parser.error("感染模式最小档为 6 人，枪战最小档为 5 人")
    difficulties = ("easy", "normal", "hard") if options.difficulty else ("normal",)
    variants = {"当前": {}}
    if options.sweep:
        variants.update({"击退强": {"KB_STUN": 0.045, "KB_PUSH": 1.2}, "迟疑长": {"CLAW_DELAY": 0.18}})
    defaults = {k:getattr(BotBrain, k) for k in ("KB_STUN", "KB_PUSH", "CLAW_DELAY")}
    for map_id in map_ids:
        for mode in modes:
            sizes = room_sizes(mode) if options.all_sizes else (options.size or 8,)
            if mode == "coop":
                sizes = (cfg.rules["coop"]["minDefenders"],)
            for name, override in variants.items():
                for k, v in {**defaults, **override}.items():
                    setattr(BotBrain, k, v)
                for players in sizes:
                    for level in difficulties:
                        res = simulate(cfg, map_id, rounds, players, options.seed, mode, level)
                        print(f"{cfg.maps[map_id].name} {mode} {level} {name} {players:2d}人  "
                              + json.dumps(res, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
