"""공개 배포용 가상 데이터 (LOL-13).

실제 팀·선수·챔피언 이름과 실제 경기 결과는 쓰지 않는다.
seed가 같으면 항상 같은 데이터를 만든다.
"""

from __future__ import annotations

import random
import sqlite3
from datetime import datetime, timedelta

from .db import upsert
from .rune_names import TREES

LCK_TEAMS = {"A": "가상 팀 A", "B": "가상 팀 B", "C": "가상 팀 C", "D": "가상 팀 D"}
TEAMS = {**LCK_TEAMS, "X": "가상 해외 팀 X", "Y": "가상 해외 팀 Y"}
CHAMPIONS = [f"챔피언 {i:02d}" for i in range(1, 61)]
ROLES = ("탑", "정글", "미드", "원딜", "서포터")
TOURNAMENTS = {"S2": "LCK - Split 2 (가상)", "S3": "LCK - Split 3 (가상)", "W": "Worlds (가상)"}
# 표준 드래프트 순서: 밴 6 → 픽 6 → 밴 4 → 픽 4 (B 블루, R 레드)
DRAFT = [("ban", s) for s in "BRBRBR"] + [("pick", s) for s in "BRRBBR"] + \
        [("ban", s) for s in "RBRB"] + [("pick", s) for s in "RBBR"]
BOOTS = ("Berserker's Greaves", "Mercury's Treads", "Plated Steelcaps", "Sorcerer's Shoes")
ITEMS = ("Trinity Force", "Black Cleaver", "Infinity Edge", "Lord Dominik's Regards", "Guardian Angel", "Shadowflame",
         "Zhonya's Hourglass", "Rabadon's Deathcap", "Void Staff", "Sunfire Aegis", "Thornmail", "Sterak's Gage")
WARDS = ("Oracle Lens", "Farsight Alteration")
DRAKES = ("slayInfernalDrake", "slayMountainDrake", "slayOceanDrake", "slayCloudDrake")


def _schedule() -> list[tuple[str, int, str, str]]:
    """(대회, 최대 세트 수, 팀, 팀)."""
    lck = [(a, b) for i, a in enumerate(LCK_TEAMS) for b in list(LCK_TEAMS)[i + 1:]]
    out = [(tid, 3, a, b) for tid in ("S2", "S3") for _ in range(2) for a, b in lck]
    out += [("S3", 5, "A", "B")]
    out += [("W", 1, t, o) for t in ("A", "B", "C") for o in ("X", "Y")]
    out += [("W", 5, "A", "X"), ("W", 5, "B", "Y"), ("W", 5, "C", "X"), ("W", 5, "A", "B")]
    return out


def _rune_page(rng: random.Random) -> dict:
    """규칙에 맞는 룬 한 벌: 주 빌드 4개, 보조 빌드 2개, 능력치 파편 3개."""
    primary, secondary = rng.sample(list(TREES), 2)
    main = [rng.choice(slot) for slot in TREES[primary]]
    sub = [rng.choice(slot) for slot in rng.sample(TREES[secondary][1:], 2)]
    shards = [rng.choice(("Attack Speed", "Adaptive Force", "Ability Haste")), "Adaptive Force", "Health"]
    return {"keystone": main[0], "primary_tree": primary, "secondary_tree": secondary,
            "runes": ",".join(main + sub + shards)}


def fill_sample(conn: sqlite3.Connection, seed: int = 2026) -> None:
    rng = random.Random(seed)
    for tid, name in TOURNAMENTS.items():
        upsert(conn, "tournament", {"tournament_id": tid, "name": name}, ("tournament_id",))
    # 역할마다 챔피언 12개. 팀은 역할마다 5개를 선호한다.
    pools = {r: CHAMPIONS[i * 12:(i + 1) * 12] for i, r in enumerate(ROLES)}
    liked = {t: {r: rng.sample(pools[r], 5) for r in ROLES} for t in TEAMS}

    def choose(options: list[str], favorites: list[str]) -> str:
        return rng.choices(options, [6 if c in favorites else 1 for c in options])[0]

    start = datetime(2026, 1, 1, 8)
    for n, (tid, best_of, a, b) in enumerate(_schedule(), 1):
        sid, at = f"sample-{n:03d}", start + timedelta(days=3 * n)
        upsert(conn, "series", {"series_id": sid, "tournament_id": tid, "format": f"best-of-{best_of}",
                                "scheduled_at": at.isoformat(), "started_at": at.isoformat(), "finished": 1},
               ("series_id",))
        wins, used, seq = {a: 0, b: 0}, set(), 0
        while max(wins.values()) <= best_of // 2:
            seq += 1
            blue, red = (a, b) if seq % 2 else (b, a)
            winner = rng.choice((a, b))
            wins[winner] += 1
            _game(conn, rng, sid, seq, at, {"B": blue, "R": red}, winner, used, pools, liked, choose,
                  "가상-3" if tid == "W" else "가상-2" if tid == "S3" else "가상-1")
        for t in (a, b):
            upsert(conn, "series_team", {"series_id": sid, "team_id": t, "name": TEAMS[t], "score": wins[t],
                                         "won": int(wins[t] > best_of // 2)}, ("series_id", "team_id"))
    rune_rng = random.Random(seed + 1)  # 룬과 아이템이 경기 결과의 난수 순서를 바꾸지 않게 따로 뽑는다
    item_rng = random.Random(seed + 2)
    damage_rng = random.Random(seed + 3)
    for gid, pid, champ in conn.execute(
            "SELECT game_id, player_id, champion FROM game_player ORDER BY game_id, player_id").fetchall():
        names = [item_rng.choice(BOOTS), *item_rng.sample(ITEMS, item_rng.randint(2, 5)), item_rng.choice(WARDS)]
        for n, name in enumerate(names, 1):
            upsert(conn, "game_player_item", {"game_id": gid, "player_id": pid, "seq": n, "name": name, "quantity": 1},
                   ("game_id", "player_id", "seq"))
        upsert(conn, "player_rune", {"game_id": gid, "champion": champ, **_rune_page(rune_rng),
                                      "damage": damage_rng.randint(5000, 40000)},
               ("game_id", "champion"))
    conn.commit()


def _game(conn, rng, sid, seq, at, sides, winner, used, pools, liked, choose, patch) -> None:
    gid = f"{sid}-g{seq}"
    upsert(conn, "game", {"game_id": gid, "series_id": sid, "seq": seq, "patch": patch,
                          "started_at": (at + timedelta(hours=seq - 1)).isoformat(),
                          "duration_s": rng.randint(1500, 2400), "finished": 1}, ("game_id",))

    taken = set(used)  # 피어리스: 앞 세트에 나온 챔피언은 픽할 수 없다
    todo = {s: rng.sample(ROLES, 5) for s in sides}
    picks: dict[str, dict[str, str]] = {"B": {}, "R": {}}
    for i, (kind, s) in enumerate(DRAFT, 1):
        other = "R" if s == "B" else "B"
        free = {r: [c for c in pools[r] if c not in taken] for r in ROLES}
        # 밴은 아직 그 역할을 고르지 않은 팀 수보다 챔피언이 더 남은 역할에서만 한다.
        role = todo[s].pop() if kind == "pick" else rng.choice(
            [r for r in ROLES if len(free[r]) > sum(r in left for left in todo.values())])
        champ = choose(free[role], liked[sides[s if kind == "pick" else other]][role])
        taken.add(champ)
        if kind == "pick":
            picks[s][role] = champ
            used.add(champ)
        upsert(conn, "draft_action", {"game_id": gid, "seq": i, "type": kind, "team_id": sides[s],
                                      "champion": champ}, ("game_id", "seq"))

    kills = {s: [rng.randint(1, 6) if sides[s] == winner else rng.randint(0, 3) for _ in ROLES] for s in sides}
    for s, t in sides.items():
        other, won = ("R" if s == "B" else "B"), t == winner
        deaths = [0] * 5
        for _ in range(sum(kills[other])):
            deaths[rng.randrange(5)] += 1
        gold = [rng.randint(11000, 16000) if won else rng.randint(8000, 12500) for _ in ROLES]
        for i, role in enumerate(ROLES):
            upsert(conn, "game_player", {
                "game_id": gid, "player_id": f"{t}{i + 1}", "team_id": t, "slot": i + 1,
                "name": f"{t}팀 {role}", "champion": picks[s][role], "kills": kills[s][i], "deaths": deaths[i],
                "assists": rng.randint(0, sum(kills[s]) - kills[s][i]), "net_worth": gold[i],
            }, ("game_id", "player_id"))
        upsert(conn, "game_team", {
            "game_id": gid, "team_id": t, "name": TEAMS[t], "side": "blue" if s == "B" else "red",
            "won": int(won), "kills": sum(kills[s]), "deaths": sum(kills[other]), "net_worth": sum(gold),
        }, ("game_id", "team_id"))
        drakes = rng.sample(DRAKES, rng.randint(2, 4) if won else rng.randint(0, 1))
        objectives = {"destroyTower": rng.randint(7, 11) if won else rng.randint(0, 5),
                      "destroyFortifier": rng.randint(1, 3) if won else 0,
                      "slayBaron": int(won), "slayRiftHerald": int(s == "B"),
                      "slayDragon": len(drakes), **dict.fromkeys(drakes, 1)}
        for typ, count in objectives.items():
            upsert(conn, "game_team_objective", {"game_id": gid, "team_id": t, "type": typ, "count": count},
                   ("game_id", "team_id", "type"))
