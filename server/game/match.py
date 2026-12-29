"""跨小局的比分、积分和结算。所有金额在发布时配置，客户端只接收本人账单。"""
from __future__ import annotations

from collections import Counter
import logging
from decimal import Decimal
import uuid

from .entity import HUMAN

log = logging.getLogger(__name__)


def _scoring_mode(mode):
    # 爆破与团队枪战共用积分和单局奖励，已有发布快照可直接使用。
    return "tdm" if mode == "defuse" else mode


def reward_preview(rules, mode, rounds, rank, played, completed, training=False):
    cfg = rules["match"]
    key = str(rounds) if mode == "infection" else _scoring_mode(mode)
    table = cfg["rewards"][key]
    tier = next((row for row in table["ranks"] if row["to"] >= rank), table["ranks"][-1])
    factor = cfg["trainingMul"] if training else 1
    played = min(max(0, played), completed)
    # 金额非负，按编辑器填写的十进制系数向下取整，避免 100 × 0.29 得到 28。
    scale = Decimal(str(factor))
    per_round = [int(table[k] * scale) for k in ("coins", "points")]
    coins, points = [int(tier.get(k, 0) * scale * played / max(1, completed)) for k in ("coins", "points")]
    return dict(roundCoins=per_round[0], roundPoints=per_round[1], coins=coins, points=points,
                totalCoins=coins + per_round[0]*played, totalPoints=points + per_round[1]*played,
                multiplier=factor)


class Match:
    def reset_match(self):
        self.match_id = ""
        self.finished = False
        self.wins = Counter()
        self.round_no = 0
        self.play_started = 0
        self.history = {}
        self.reports = {}
        self.failed_payments = set()
        self.departed = {}

    def hero_sources(self):
        economy = self.cfg.economy
        sources = {}
        for key in self.rules["heroes"]["classes"]:
            item = economy["items"].get(key, {})
            via = []
            if item.get("enabled"):
                if item.get("shop"):
                    via.append("商城")
                via.extend(pool["name"] for pool in economy["pools"].values()
                           if pool["enabled"] and pool["weights"].get(key, 0) > 0)
            sources[key] = " / ".join(via) or "联系开服者"
        return sources

    def begin_match(self):
        if self.match_id and not self.finished:
            return
        self.reset_match()
        refresh = getattr(self, "refresh_config", None)
        if callable(refresh):
            refresh()
        cfg = self.rules["match"]
        if self.mode == "infection" and self.rounds not in cfg["options"]:
            self.rounds = cfg["default"]
        self.match_id = uuid.uuid4().hex
        for p in self.players.values():
            p.kills = p.infects = p.deaths = p.score = 0
            p.dmg_acc = p.hero_dmg_acc = 0
            p.contributions.clear()
            p.participated = False
            if not p.is_bot:
                self.send(p, {"t": "gear", "loadout": p.loadout, "skins": p.skins, "zc": p.zclass,
                              "heroSources": self.hero_sources(),
                              "ownedHeroes": sorted(p.owned_heroes), "ownedZombies": sorted(p.owned_zombies)})

    @staticmethod
    def _row(p, left=False):
        return dict(id=p.id, playerId=p.player_id, name=p.name, bot=p.is_bot, left=left,
                    score=p.score, contributions=dict(p.contributions))

    def record_departure(self, p):
        if not self.match_id or self.finished or (not p.score and p.is_bot and self.state != "playing"):
            return
        # 不持有离场玩家的网络连接、角色或背包引用。
        self.departed[p.player_id] = dict(
            row=self._row(p, True), n=self.round_no, kills=p.kills, infects=p.infects, deaths=p.deaths,
            initial_score=p.initial_score, initial_contributions=p.initial_contributions.copy(),
            dmg_acc=p.dmg_acc, hero_dmg_acc=p.hero_dmg_acc, bonus=p.bonus,
            spent_suit_wave=self.wave if p.wearing_suit and not p.bio_ready else None)

    def resume_score(self, p):
        previous = self.departed.pop(p.player_id, None)
        if not previous:
            return
        row = previous["row"]
        p.score = row["score"]
        p.contributions = Counter(row["contributions"])
        for key in ("kills", "infects", "deaths", "dmg_acc", "hero_dmg_acc"):
            setattr(p, key, previous[key])
        if previous["n"] == self.round_no:
            p.initial_score = previous["initial_score"]
            p.initial_contributions = previous["initial_contributions"]
            p.bonus = previous["bonus"]
            # 可能没有人机接替账号的原席位，主动退房重进也不能重发防化服。
            if previous["spent_suit_wave"] == self.wave:
                p.bio_ready = False
        else:
            p.initial_score = p.score
            p.initial_contributions = p.contributions.copy()

    def begin_play(self):
        self.play_started = self.now
        for p in self.players.values():
            p.participated = False
            p.joined_play = self.now
            p.initial_score = p.score
            p.initial_contributions = p.contributions.copy()

    def award(self, player, event, count=1):
        value = self.rules["scoring"][_scoring_mode(self.mode)].get(event, 0) * count
        player.contributions[event] += value
        player.score += value
        if event not in ("win", "survive"):
            player.participated = True

    def award_damage(self, player, actual, hero=False):
        # 两套独立的余数保留到整场结束，溢出伤害不能获得积分。
        key = "heroDamage" if hero else "damage"
        step = self.rules["scoring"][_scoring_mode(self.mode)].get(key+"Step", 0)
        if step <= 0:
            return False
        attr = "hero_dmg_acc" if hero else "dmg_acc"
        count, remainder = divmod(getattr(player, attr) + actual, step)
        setattr(player, attr, remainder)
        if count:
            self.award(player, key, int(count))
        return count > 0

    def _pay(self, p, category, coins, points, details):
        store = getattr(self, "store", None)
        if store is None or p.is_bot or not str(p.player_id).isdecimal():
            return None
        tx = f"{self.match_id}:{p.player_id}:{category}"
        try:
            profile = store.reward(int(p.player_id), tx, coins, points, {
                "match": self.match_id, "mode": self.mode, "map": self.map.id,
                "version": getattr(self.cfg, "version", 0), "round": self.round_no,
                "rounds": self.rounds, **details})
            return {"coins": profile["coins"], "points": profile["points"]}
        except Exception:
            log.exception("发奖失败 %s", tx)
            return None

    def settle(self, winner):
        self.wins[winner] += 1
        self.finished = self.mode != "infection" or self.wins[winner] >= self.rounds // 2 + 1
        board = [self._row(p) for p in self.players.values()]
        board.extend(item["row"].copy() for item in self.departed.values())
        board.sort(key=lambda row: (-row["score"], row["id"]))
        rank = 0
        for i, row in enumerate(board):
            if not i or row["score"] != board[i-1]["score"]:
                rank = i+1
            row["rank"] = rank
        # 离场人机仍占名次。只有在场真人可领钱，按有效参与小局数折算。
        for row in board:
            if row["bot"] or row["left"]:
                continue
            p = self.players[row["id"]]
            uid = p.player_id or str(p.id)
            history = self.history.setdefault(uid, [])
            if history and history[-1]["n"] == self.round_no:
                continue
            seconds = self.now - max(self.play_started, p.joined_play)
            valid = p.participated and (seconds >= self.rules["match"]["minimumSeconds"] or
                                        p.score > p.initial_score or p.eliminated)
            side = p.side or ("human" if p.team == HUMAN else "zombie")
            result = dict(n=self.round_no, side=side, winner=winner, heroId=p.hero_id,
                          score=p.score-p.initial_score, valid=valid, wins=dict(self.wins),
                          contributions=dict(p.contributions - p.initial_contributions))
            history.append(result)
            played = sum(e["valid"] for e in history)
            reward = reward_preview(self.rules, self.mode, self.rounds, row["rank"], played,
                                    self.round_no, self.training)
            balance = None
            failed = uid in self.failed_payments
            has_wallet = getattr(self, "store", None) is not None and str(p.player_id).isdecimal()
            if valid and has_wallet:
                balance = self._pay(p, f"round-{self.round_no}", reward["roundCoins"], reward["roundPoints"], result)
                failed |= balance is None
            if self.finished and played and has_wallet:
                balance = self._pay(p, "final", reward["coins"], reward["points"],
                                    dict(rank=row["rank"], played=played, winner=winner,
                                         score=p.score, contributions=dict(p.contributions)))
                failed |= balance is None
            if failed:
                self.failed_payments.add(uid)
            report = dict(t="result", n=self.round_no, rounds=self.rounds, final=self.finished,
                          winner=winner, wins=dict(self.wins), rank=row["rank"], board=board,
                          history=history, played=played, wallet=has_wallet, failed=failed,
                          balance=balance, reward=reward)
            self.reports[uid] = report
            self.send(p, report)
