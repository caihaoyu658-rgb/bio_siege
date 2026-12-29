"""分批回归温室。结果逐局写入本地 tools/preview，重复运行会接着完成未覆盖的条件。"""
import argparse
import json
import re
from pathlib import Path
import time

from balance import Config, SIZE_OPTIONS, room_sizes, simulate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help="本次样本名称。对照新版本时指定新名称，相同名称只补未完成的组合")
    parser.add_argument("--budget", type=float, default=25)
    parser.add_argument("--seeds", type=int, nargs="+", default=[11, 43])
    parser.add_argument("--size", type=int, choices=SIZE_OPTIONS)
    parser.add_argument("--mode", choices=("infection", "tdm"))
    parser.add_argument("--level", choices=("easy", "normal", "hard"))
    parser.add_argument("--hero16", type=int, nargs=2, metavar=("HP", "CLAW"),
                        help="仅覆盖本次模拟的 16 人英雄生命和爪击伤害，不改共享配置")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", args.name):
        parser.error("样本名称限 1 到 64 个英文字母、数字、下划线或横线")
    file = Path(__file__).parent / "preview" / f"bot-{args.name}.jsonl"
    file.parent.mkdir(exist_ok=True)
    results = [json.loads(s) for s in file.read_text(encoding="utf-8").splitlines()] if file.is_file() else []
    done = {(r["mode"], r["size"], r["level"], r["seed"]) for r in results}
    sizes = (args.size,) if args.size else (5, 6, 8, 16)
    modes = (args.mode,) if args.mode else ("infection", "tdm")
    levels = (args.level,) if args.level else ("easy", "normal", "hard")
    cases = [(mode, size, level, seed) for size in sizes for mode in modes if size in room_sizes(mode)
             for level in levels for seed in dict.fromkeys(args.seeds)]
    if not cases:
        parser.error("感染模式最小档为 6 人，枪战最小档为 5 人")
    cfg = Config()
    tier = cfg.rules["heroes"]["tiers"]["16"]
    if args.hero16:
        if min(args.hero16) <= 0:
            parser.error("英雄生命、爪伤必须大于零")
        tier.update(hp=args.hero16[0], claw=args.hero16[1])
    if any(r.get("tier16", tier) != tier for r in results):
        parser.error("已有样本采用其他 16 人配置，请另选名称")
    start = time.perf_counter()
    _ = cfg.maps["greenhouse"].nav
    with file.open("a", encoding="utf-8") as stream:
        for case in cases:
            if case in done:
                continue
            if time.perf_counter()-start >= args.budget:
                break
            mode, size, level, seed = case
            sample = simulate(cfg, "greenhouse", 1, size, seed, mode, level)
            row = dict(mode=mode, size=size, level=level, seed=seed, tier16=tier, **sample)
            stream.write(json.dumps(row, ensure_ascii=False)+"\n")
            stream.flush()
            done.add(case)
            print(mode, size, level, seed, next(iter(sample["胜率"])), "局长", sample["平均时长"], "最长堵路", sample["最长连续堵路秒"], flush=True)
    print(f"{len(done.intersection(cases))}/{len(cases)}", file)


if __name__ == "__main__":
    main()
