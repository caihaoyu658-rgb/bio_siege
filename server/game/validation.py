"""规则版本的完整结构、字段范围和跨表引用校验。编辑器也使用同一套范围。"""
from __future__ import annotations

import math
import re

from .config import SLOTS, room_sizes, upgrade_snapshot
from .store import check

# 第三个值表示只接受整数。数值为倍数的属性和可选关闭的奖励分别处理。
BOUNDS = {
    "extraWidth": (0, 1), "burstRadius": (0, 8), "burstDamage": (0, 100000, 1),
    "tickRate": (10, 120, 1), "snapshotRate": (1, 60, 1), "botFill": (6, 16, 1),
    "scoreLimit": (1, 500, 1), "hp": (1, 1000000, 1), "claw": (1, 100000, 1),
    "speed": (0.1, 18), "radius": (0.2, 0.65), "height": (1, 3), "crouchHeight": (0.6, 2.5),
    "eye": (0.5, 3), "crouchEye": (0.25, 2), "accelAir": (0, 180), "accelGround": (0, 180),
    "friction": (0, 80), "jumpSpeed": (0.5, 14), "gravity": (4, 60), "stepHeight": (0.05, 1),
    "minDefenders": (1, 12, 1), "maxHumans": (1, 12, 1), "waves": (1, 10, 1),
    "motherPerPlayers": (1, 16, 1), "playersPerHero": (1, 16, 1), "maxHeroes": (1, 16, 1),
    "trigger": (0, 15, 1), "slots": (0, 15, 1), "mag": (1, 999, 1), "reserve": (0, 99999, 1),
    "rpm": (1, 2400), "pellets": (1, 16, 1), "spreadRecovery": (0.01, 5), "range": (0.1, 1000),
    "falloffMin": (0, 1), "zoom": (1, 12), "knockback": (0, 80), "kbResist": (0, 4), "slow": (0, 5),
    "reload": (0, 30), "speedMul": (0.05, 5), "crouchSpeedMul": (0.05, 1),
    "scale": (0.25, 3), "hpMul": (0.05, 12), "jumpMul": (0.1, 4), "meleeMul": (0, 10),
    "reachBonus": (0, 1.5),
    "rangeMul": (0.1, 4), "blinkEvery": (1, 20, 1),
    "rules.heroes.classes.falcon.ability.bonus": (0, 500),
    "headMul": (0, 10), "cooldownMul": (0.1, 10), "damageMul": (0, 1), "knockbackMul": (0, 1),
    "bioBonus": (0, 500, 1), "perInfection": (0, 500, 1),
    "duration": (0.02, 3600), "cooldown": (0.05, 600), "active": (0.01, 5),
    "windup": (0, 5), "recovery": (0.01, 5), "distance": (0.1, 40), "arcCos": (-1, 1),
    "reaction": (0.01, 3), "error": (0, 1), "memory": (0, 60), "coordination": (0, 1), "skill": (0, 1),
    "price": (0, 100000000, 1), "coins": (0, 100000000, 1), "points": (0, 100000000, 1),
    "order": (0, 10000, 1), "to": (1, 16, 1), "infects": (0, 16, 1), "trainingMul": (0, 3),
    "roundTime": (1, 3600), "prepTime": (0, 180), "endTime": (0.5, 120), "spawnShield": (0, 30),
    "lagCompMax": (0, 2), "interpDelay": (0.01, 1), "respawn": (0, 120), "zombieRespawn": (0, 120),
    "buffer": (0, 1), "feedback": (0, 3), "clawMul": (0.01, 10), "motherDamageMul": (0.01, 10),
    "heightTolerance": (0.01, 6), "aimRadius": (0.01, 6), "minDistance": (0.1, 10),
    "bodyRadius": (0.05, 1), "bodyTop": (0.25, 4), "headRadius": (0.05, 1), "headY": (0.25, 4),
    "crouchDrop": (0, 2.5), "minimumSeconds": (0, 3600), "forward": (0, 35), "up": (0, 20),
    "default": (1, 9, 1), "heal": (0, 1000000, 1), "hpPerHuman": (0, 100000, 1),
    "alpha": (0, 1), "damageStep": (0, 100000, 1), "heroDamageStep": (0, 100000, 1),
    **{k: (0, 1) for k in ("spread", "spreadMove", "spreadMax", "spreadBloom", "hipSpread",
                          "recoilPitch", "recoilYaw")},
}


def _number(value, path, bounds=None):
    bounds = bounds or BOUNDS.get(path) or BOUNDS.get(path.split(".")[-1], (0, 1000000))
    check(type(value) in (float, int) and bounds[0] <= value <= bounds[1] and math.isfinite(value),
          f"{path} 必须在 {bounds[0]}～{bounds[1]} 之间")
    if len(bounds) > 2:
        check(type(value) is int, f"{path} 必须为整数")


def _ids(values, allowed, path):
    check(isinstance(values, list) and values and all(type(k) is str and k in allowed for k in values),
          f"{path} 不能为空或包含未知编号")
    check(len(values) == len(set(values)), f"{path} 有重复项")


def _shape(value, ref, path):
    key = path.rsplit(".", 1)[-1]
    if path == "rules.tdm.damage" or key == "weights":
        check(isinstance(value, dict), f"{path} 应为字段表")
    elif isinstance(ref, dict):
        check(isinstance(value, dict), f"{path} 应为字段表")
        for k, v in ref.items():
            check(k in value, f"{path}.{k} 缺失")
            _shape(value[k], v, (path + "." + k).lstrip("."))
        extra = set(value) - set(ref)
        check(not extra, f"{path} 包含未知字段 {next(iter(extra), '')}")
    elif isinstance(ref, list):
        check(isinstance(value, list), f"{path} 应为列表")
        if key in ("ranks", "steps"):
            check(0 < len(value) <= 16, f"{path} 需有 1～16 行")
            for i, row in enumerate(value):
                _shape(row, ref[0], f"{path}.{i}")
        elif path not in ("economy.starter", "rules.match.options", "rules.bots.weapons", "rules.bots.classes"):
            check(value == ref, f"{path} 为固定编号序列")
    elif (key in {"id", "slot", "weapon", "kind", "maxPlayers", "legendary", "tickRate"}
          or key == "model" and path.startswith("weapons.")):
        check(value == ref and type(value) is type(ref), f"{path} 是固定标识")
    elif isinstance(ref, bool):
        check(type(value) is bool, f"{path} 需要开关值")
    elif isinstance(ref, str):
        check(type(value) is str and value.strip() and len(value) <= (160 if key == "desc" else 36)
              and not re.search(r'[\x00-\x1f\x7f<>\ud800-\udfff]', value), f"{path} 文本为空、过长或含无效字符")
        if key == "tint":
            check(re.fullmatch(r"#[0-9A-Fa-f]{6}", value), f"{path} 需要六位颜色值")
        if key in ("style", "currency", "finish"):
            choices = {"style": ("fine", "cute"), "currency": ("coins", "points"), "finish": ("any", "heavy")}
            check(value in choices[key], f"{path} 选项无效")
    elif path.startswith("rules.coop.hpScale."):
        _number(value, path, (0.01, 10))
    else:
        _number(value, path, (0, 1000000, 1) if path.startswith("rules.scoring.") else None)


def validate(data, defaults):
    upgrade_snapshot(data)
    _shape(data, defaults, "")
    r, z, w, economy = data["rules"], data["zombies"], data["weapons"]["weapons"], data["economy"]
    player = r["player"]
    check(player["eye"] <= player["height"] and player["crouchEye"] <= player["crouchHeight"] <= player["height"],
          "rules.player 视点不能高于角色，蹲高不能超过站高")
    check(r["snapshotRate"] <= r["tickRate"], "rules.snapshotRate 快照频率不能超过逻辑帧率")
    check(r["botFill"] in room_sizes("infection"), "rules.botFill 只能选择 6、8、12、16")
    check(r["coop"]["minDefenders"] <= r["coop"]["maxHumans"], "合作补位数量不能超过人数上限")
    hook = z["classes"]["hook"]["ability"]
    check(hook["minDistance"] < hook["range"], "牵引的停靠距离必须小于技能范围")
    for k, row in r["heroes"]["tiers"].items():
        check(0 <= row["slots"] <= row["trigger"] < int(k), f"rules.heroes.tiers.{k} 需满足名额 ≤ 门槛 < 人数")
        check(all(round(row["hp"] * s["hpMul"]) >= 1 for s in r["heroes"]["classes"].values()),
              f"rules.heroes.tiers.{k} 所有英雄实际生命需至少为 1")
    for rows in (z["classes"], r["heroes"]["classes"], w, economy["items"], economy["pools"]):
        names = [v["name"].strip().casefold() for v in rows.values()]
        check(len(names) == len(set(names)), f"重复名称 {next((k for k in names if names.count(k)>1), '')}")
    for path, rows in (("zombies.classes", z["classes"]), ("rules.heroes.classes", r["heroes"]["classes"])):
        for k, row in rows.items():
            a = row["ability"]
            check(a["duration"] <= a["cooldown"], f"{path}.{k}.ability 技能持续时间不能超过冷却时间")
            if "model" in row:
                check(row["model"] in {v["model"] for v in defaults["zombies"]["classes"].values()},
                      f"{path}.{k}.model 未知角色模型")
    levels = r["zombieLevels"]["steps"]
    check(levels[0]["infects"] == 0 and all(b["infects"] > a["infects"] and b["bonus"] >= a["bonus"]
          for a, b in zip(levels, levels[1:])), "感染等级需从 0 次感染起严格递增，生命上限不能回退")
    _ids(r["bots"]["weapons"], w, "rules.bots.weapons")
    _ids(r["bots"]["classes"], z["classes"], "rules.bots.classes")
    match = r["match"]
    check(all(type(i) is int and i in (1, 3, 5, 7, 9) for i in match["options"])
          and len(set(match["options"])) == len(match["options"]) and match["default"] in match["options"],
          "rules.match.options 只支持不重复的奇数局制，需包含默认局数")
    for k, tab in match["rewards"].items():
        ends = [row["to"] for row in tab["ranks"]]
        check(ends == sorted(set(ends)) and ends[-1] == 16, f"rules.match.rewards.{k} 名次段需递增且覆盖第 16 名")
    for wid, weapon in w.items():
        check(weapon["falloffStart"] <= weapon["falloffEnd"], f"{wid} 衰减起点不能大于终点")
    for wid, v in r["tdm"]["damage"].items():
        check(wid in w and w[wid]["slot"] != "melee", "rules.tdm.damage 只支持主副武器，近战请修改 rules.knife")
        _number(v, "rules.tdm.damage." + wid)
    items = economy["items"]
    for key, spec in {**w, **z["classes"], **r["heroes"]["classes"]}.items():
        check(spec["name"] == items[key]["name"], f"economy.items.{key}.name 和实战名称不一致")
    starter = economy["starter"]
    _ids(starter, items, "economy.starter")
    for slot in SLOTS:
        check(any(k in w and w[k]["slot"] == slot for k in starter), f"初始包缺少 {slot} 槽装备")
        check(any(w[k]["slot"] == slot for k in r["bots"]["weapons"]), f"人机装备缺少 {slot} 槽装备")
    for kind in ("human", "zombie"):
        check(any(items[k]["kind"] == kind for k in starter), f"初始包须包含 {kind} 角色")
    for k, weapon in w.items():
        if weapon.get("legendary"):
            check(not items[k]["shop"] and k not in starter, f"{k} 只能抽取或管理员发放")
    for k, pool in economy["pools"].items():
        for item, weight in pool["weights"].items():
            check(item in items, f"{k} 包含未知奖品 {item}")
            _number(weight, f"{k}.{item} 抽取权重", (0, 1000000, 1))
        check(not pool["enabled"] or any(v and items[i]["enabled"] for i, v in pool["weights"].items()),
              f"{k} 已开启但没有可抽取的奖品")
