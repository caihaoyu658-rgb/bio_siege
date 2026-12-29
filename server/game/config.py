"""启动默认配置与整场使用的发布快照。运行中不修改已发布的对象。"""
from __future__ import annotations

import json
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from .gamemap import GameMap

SHARED = Path(__file__).resolve().parent.parent.parent / "shared"
SLOTS = ("primary", "secondary", "melee")


def room_sizes(mode: str) -> tuple[int, ...]:
    return (6, 8, 12, 16) if mode == "infection" else (5, 8, 12, 16)


def default_fill(rules: dict, mode: str) -> int:
    """各模式共用默认人数档，最小档为感染 6 人、枪战和爆破 5 人。"""
    fill = rules.get(mode, {}).get("botFill", rules["botFill"])
    return room_sizes(mode)[0] if fill in (5, 6) else fill


def _load(name: str) -> dict:
    with open(SHARED / name, encoding="utf-8") as f:
        return json.load(f)


ARMOR = _load("protection.json")
DEFAULT_PROTECTION = {"bioSuit": True, "armor": "none"}


def valid_protection(bio_suit, armor) -> bool:
    return type(bio_suit) is bool and isinstance(armor, str) and armor in ARMOR


@lru_cache(maxsize=1)
def _hero_defaults():
    return _load("rules.json")["heroes"]["classes"]


def _upgrade_blades(heroes):
    """按旧字段识别版本，只替换原版数值，保留服主单独调过的参数。"""
    relics = "refill" in heroes
    heroes.pop("refill", None)
    for key, melee, value, cooldown in (("guardian", .5, ("shield", 400), 24),
                                       ("dash", .55, ("distance", 4), 14),
                                       ("overdrive", .6, ("bonus", 20), 28)):
        role = heroes["classes"].get(key)
        if not isinstance(role, dict):
            continue
        old_relic = relics or "bonus" in role
        role.pop("bonus", None)
        if not old_relic and ("speedMul" in role or "reachBonus" in role):
            continue
        defaults = _hero_defaults()[key]
        role.setdefault("speedMul", defaults["speedMul"])
        role.setdefault("reachBonus", defaults["reachBonus"])
        if key == "dash" and role.get("hpMul") == 1 and role["hpMul"] is not True:
            role["hpMul"] = defaults["hpMul"]
        if role.get("meleeMul") == (1 if old_relic else melee) and role["meleeMul"] is not True:
            role["meleeMul"] = defaults["meleeMul"]
        ability = role.get("ability")
        if isinstance(ability, dict):
            duration = ability.get("duration")
            if (ability.get("cooldown") == cooldown and type(duration) in (float, int)
                    and duration <= defaults["ability"]["cooldown"]):
                ability["cooldown"] = defaults["ability"]["cooldown"]
            field, old = value
            if old_relic and field == "bonus":
                old = 50
            if ability.get(field) == old:
                ability[field] = defaults["ability"][field]


def _upgrade_dragonkin(weapons, economy):
    """只扩展尚未包含龙裔武器的旧快照，已发布的自定义价格、权重和武器参数原样保留。"""
    ids = ("leilong", "chilong", "longya")
    rows = weapons["weapons"]
    if any(wid in rows for wid in ids) or not isinstance(economy, dict):
        return
    items, pools = economy.get("items"), economy.get("pools")
    if not isinstance(items, dict) or not isinstance(pools, dict):
        return
    defaults = _load("weapons.json")
    if weapons.get("order") != [wid for wid in defaults["order"] if wid not in ids]:
        return
    catalog = _load("economy.json")
    weapons["order"] = defaults["order"]
    for wid in ids:
        rows[wid] = defaults["weapons"][wid]
    for key, item in catalog["items"].items():
        if key in ids or item.get("weapon") in ids:
            items.setdefault(key, item)
    pools.setdefault("dragonkin", catalog["pools"]["dragonkin"])


def upgrade_snapshot(data):
    """兼容旧版本与导入文件，不改数据库里的原始版本。非法值保留给发布校验。"""
    rules = data.get("rules") if isinstance(data, dict) else None
    if isinstance(rules, dict):
        if rules.get("botFill") == 5:
            rules["botFill"] = 6
        rules.setdefault("dragonBurst", {"extraWidth": .23, "burstRadius": 2.4, "burstDamage": 165})
        heroes = rules.get("heroes")
        if isinstance(heroes, dict) and isinstance(heroes.get("classes"), dict):
            _upgrade_blades(heroes)
            economy = data.get("economy")
            items = economy.get("items") if isinstance(economy, dict) else None
            # 老快照没有绯隼。升级后允许管理员自行调整技能或从新手包移除。
            if isinstance(items, dict) and "falcon" not in items and "falcon" not in heroes["classes"]:
                heroes["classes"]["falcon"] = deepcopy(_hero_defaults()["falcon"])
                items["falcon"] = _load("economy.json")["items"]["falcon"]
                starter = economy.get("starter")
                if isinstance(starter, list) and "falcon" not in starter:
                    starter.append("falcon")
    bonus = rules.get("bulletBonus") if isinstance(rules, dict) else None
    if isinstance(bonus, dict):
        bonus.setdefault("perInfection", 30)
    weapons = data.get("weapons") if isinstance(data, dict) else None
    rows = weapons.get("weapons") if isinstance(weapons, dict) else None
    if isinstance(rows, dict):
        _upgrade_dragonkin(weapons, data.get("economy"))
        for row in rows.values():
            if isinstance(row, dict) and row.get("slot") in ("primary", "secondary"):
                row.setdefault("bioBonus", 0)
    return data


class Config:
    def __init__(self, data: dict | None = None, version: int = 1) -> None:
        if data is None:
            data = {name: _load(name + ".json") for name in ("rules", "weapons", "zombies", "economy")}
        upgrade_snapshot(data)
        self.version = version
        self.store = None
        self.rules: dict = data["rules"]
        self.economy = data["economy"]
        weapons = data["weapons"]
        self.weapon_order: list[str] = weapons["order"]
        self.weapons: dict[str, dict] = weapons["weapons"]
        self.slots = [[w for w in self.weapon_order if self.weapons[w]["slot"] == slot] for slot in SLOTS]
        zombies = data["zombies"]
        self.zombie_order: list[str] = zombies["order"]
        self.zombies: dict[str, dict] = zombies["classes"]
        self.mother: dict = zombies["mother"]
        self.attack: dict = zombies["attack"]
        self.zombies_raw = zombies
        self.weapons_raw = weapons
        self.maps: dict[str, GameMap] = {}
        for map_id in _load("maps/index.json"):
            gmap = GameMap.load(SHARED / "maps" / f"{map_id}.json")
            gmap.configure_navigation(self.rules["player"])
            self.maps[map_id] = gmap

    def snapshot(self) -> dict:
        return {"rules": self.rules, "weapons": self.weapons_raw, "zombies": self.zombies_raw,
                "economy": self.economy}

    def get_latest(self) -> Config:
        return self.store.cfg if self.store else self

    def loadout(self, requested=None) -> list[str]:
        """按槽位独立校验，未选或无效的槽位使用该类首件装备。"""
        items = requested if isinstance(requested, list) else []
        return [items[i] if i < len(items) and items[i] in choices else choices[0]
                for i, choices in enumerate(self.slots)]

    def public_info(self) -> dict:
        """大厅页面需要的信息。账号、会话、流水与管理员数据不在这里。"""
        return {
            "maps": [{"id": m.id, "name": m.name, "desc": m.data.get("desc", "")} for m in self.maps.values()],
            "weapons": self.weapons_raw,
            "zombies": self.zombies_raw,
            "rules": self.rules,
            "version": self.version,
            "economy": self.economy,
        }
