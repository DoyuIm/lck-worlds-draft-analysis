"""Series State 응답 → SQLite 저장 + 검증.

누락된 값은 채우지 않고 NULL로 저장한 뒤 validation_issue에 기록합니다.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone

from .db import upsert


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_duration(iso: str | None) -> float | None:
    """'PT31M25.011S' → 1885.011 (초)."""
    if not iso:
        return None
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?", iso)
    if not m:
        return None
    h, mi, s = m.groups()
    return int(h or 0) * 3600 + int(mi or 0) * 60 + float(s or 0)


def _b(v):
    return None if v is None else int(bool(v))


class Issues:
    def __init__(self, conn: sqlite3.Connection, series_id: str):
        self.conn, self.series_id = conn, series_id
        # 재수집 시 이전 판정을 지우고 다시 기록 (해결된 문제가 남지 않도록)
        conn.execute("DELETE FROM validation_issue WHERE series_id = ?", (series_id,))

    def add(self, game_seq: int, field: str, issue: str, detail: str = "") -> None:
        upsert(
            self.conn,
            "validation_issue",
            {"series_id": self.series_id, "game_seq": game_seq, "field": field,
             "issue": issue, "detail": detail, "detected_at": _now()},
            ("series_id", "game_seq", "field", "issue"),
        )

    def missing(self, game_seq: int, obj: dict, *fields: str) -> None:
        for f in fields:
            if obj.get(f) is None:
                self.add(game_seq, f, "missing")


def store_series(
    conn: sqlite3.Connection,
    tournament: dict,
    series_meta: dict,
    state: dict | None,
) -> dict:
    """시리즈 1개를 저장하고 요약(세트 수, 이슈 수)을 돌려줍니다."""
    sid = str(series_meta["id"])
    stage = (series_meta.get("tournament") or {}).get("name")
    with conn:
        upsert(conn, "tournament", {"tournament_id": str(tournament["id"]), "name": tournament["name"]},
               ("tournament_id",))
        issues = Issues(conn, sid)

        if not state:
            upsert(conn, "series", {"series_id": sid, "tournament_id": str(tournament["id"]), "stage": stage,
                                    "format": None,
                                    "scheduled_at": series_meta.get("startTimeScheduled"), "started_at": None,
                                    "finished": None}, ("series_id",))
            issues.add(0, "seriesState", "unavailable", "Series State 응답 없음")
            return {"series_id": sid, "games": 0, "issues": 1}

        payload = json.dumps(state, ensure_ascii=False, sort_keys=True)
        upsert(conn, "raw_series", {"series_id": sid, "fetched_at": _now(),
                                    "payload_sha256": hashlib.sha256(payload.encode()).hexdigest(),
                                    "payload": payload}, ("series_id",))
        upsert(conn, "series", {"series_id": sid, "tournament_id": str(tournament["id"]), "stage": stage,
                                "format": state.get("format"),
                                "scheduled_at": series_meta.get("startTimeScheduled"),
                                "started_at": state.get("startedAt"),
                                "finished": _b(state.get("finished"))}, ("series_id",))

        teams = state.get("teams") or []
        if len(teams) != 2:
            issues.add(0, "teams", "unexpected_count", f"{len(teams)}팀")
        for t in teams:
            issues.missing(0, t, "id", "name", "score", "won")
            upsert(conn, "series_team", {"series_id": sid, "team_id": str(t.get("id")), "name": t.get("name"),
                                         "score": t.get("score"), "won": _b(t.get("won"))},
                   ("series_id", "team_id"))

        games = [g for g in (state.get("games") or []) if g.get("finished")]
        for g in games:
            _store_game(conn, sid, g, issues)

        if not state.get("finished"):
            # 원본이 끝나지 않은 시리즈: 승자·스코어 대조 대신 미종료로 기록
            issues.add(0, "finished", "series_not_finished",
                       f"원본 미종료, 종료된 세트 {len(games)}개만 저장")
        else:
            _validate_series(teams, games, issues)
            _validate_format(state, teams, issues)
        n_issues = conn.execute("SELECT COUNT(*) FROM validation_issue WHERE series_id=?", (sid,)).fetchone()[0]
    return {"series_id": sid, "games": len(games), "issues": n_issues}


def _store_game(conn, sid: str, g: dict, issues: Issues) -> None:
    seq = g.get("sequenceNumber") or 0
    gid = str(g.get("id") or f"{sid}-{seq}")
    issues.missing(seq, g, "id", "duration", "titleVersion")
    upsert(conn, "game", {"game_id": gid, "series_id": sid, "seq": seq,
                          "patch": (g.get("titleVersion") or {}).get("name"),
                          "started_at": g.get("startedAt"),
                          "duration_s": parse_duration(g.get("duration")),
                          "finished": _b(g.get("finished"))}, ("game_id",))

    gteams = g.get("teams") or []
    if sum(1 for t in gteams if t.get("won")) != 1:
        issues.add(seq, "won", "winner_not_unique", f"승리팀 {sum(1 for t in gteams if t.get('won'))}개")
    for t in gteams:
        tid = str(t.get("id"))
        issues.missing(seq, t, "side", "won", "kills", "netWorth")
        upsert(conn, "game_team", {"game_id": gid, "team_id": tid, "name": t.get("name"), "side": t.get("side"),
                                   "won": _b(t.get("won")), "kills": t.get("kills"), "deaths": t.get("deaths"),
                                   "net_worth": t.get("netWorth"), "structures": t.get("structuresDestroyed")},
               ("game_id", "team_id"))
        for o in t.get("objectives") or []:
            upsert(conn, "game_team_objective", {"game_id": gid, "team_id": tid, "type": o.get("type"),
                                                 "count": o.get("completionCount")},
                   ("game_id", "team_id", "type"))
        players = t.get("players") or []
        if len(players) != 5:
            issues.add(seq, f"players[{t.get('name')}]", "unexpected_count", f"{len(players)}명")
        for slot, p in enumerate(players, 1):
            champ = (p.get("character") or {}).get("name")
            if champ is None:
                issues.add(seq, f"champion[{p.get('name')}]", "missing")
            upsert(conn, "game_player", {"game_id": gid, "player_id": str(p.get("id")), "team_id": tid,
                                         "slot": slot, "name": p.get("name"), "champion": champ,
                                         "kills": p.get("kills"), "deaths": p.get("deaths"),
                                         "assists": p.get("killAssistsGiven"), "net_worth": p.get("netWorth")},
                   ("game_id", "player_id"))
            if "inventory" in p:  # 아이템을 요청하기 전에 받은 원본에는 이 항목이 없다
                items = (p["inventory"] or {}).get("items")
                if items is None and champ is not None:
                    issues.add(seq, f"inventory[{p.get('name')}]", "missing")
                conn.execute("DELETE FROM game_player_item WHERE game_id = ? AND player_id = ?", (gid, str(p.get("id"))))
                for n, item in enumerate(items or [], 1):
                    upsert(conn, "game_player_item", {"game_id": gid, "player_id": str(p.get("id")), "seq": n,
                                                      "name": item.get("name"), "quantity": item.get("quantity")},
                           ("game_id", "player_id", "seq"))

    drafts = g.get("draftActions") or []
    for d in drafts:
        champ = (d.get("draftable") or {}).get("name")
        if champ is None:
            issues.add(seq, f"draft[{d.get('sequenceNumber')}]", "missing")
        upsert(conn, "draft_action", {"game_id": gid, "seq": int(d.get("sequenceNumber")), "type": d.get("type"),
                                      "team_id": str((d.get("drafter") or {}).get("id")), "champion": champ},
               ("game_id", "seq"))
    picks = sum(1 for d in drafts if d.get("type") == "pick")
    bans = sum(1 for d in drafts if d.get("type") == "ban")
    if picks != 10 or bans != 10:
        issues.add(seq, "draftActions", "unexpected_count", f"픽 {picks}, 밴 {bans}")
    names = [(d.get("draftable") or {}).get("name") for d in drafts]
    dup = {n for n in names if n and names.count(n) > 1}
    if dup:
        issues.add(seq, "draftActions", "duplicate_champion", ", ".join(sorted(dup)))


def _validate_series(teams: list[dict], games: list[dict], issues: Issues) -> None:
    """시리즈 스코어 ↔ 세트별 승리 수, 시리즈 승자 ↔ 스코어 대조."""
    wins: dict[str, int] = {}
    for g in games:
        for t in g.get("teams") or []:
            if t.get("won"):
                wins[str(t.get("id"))] = wins.get(str(t.get("id")), 0) + 1
    for t in teams:
        tid = str(t.get("id"))
        if t.get("score") is not None and t["score"] != wins.get(tid, 0):
            issues.add(0, f"score[{t.get('name')}]", "mismatch",
                       f"시리즈 스코어 {t['score']} ≠ 세트 승리 {wins.get(tid, 0)}")
    if len(teams) == 2 and all(t.get("score") is not None for t in teams):
        hi = max(teams, key=lambda t: t["score"])
        if teams[0]["score"] != teams[1]["score"] and not hi.get("won"):
            issues.add(0, "won", "mismatch", "스코어가 높은 팀이 승리로 표시되지 않음")


def _validate_format(state: dict, teams: list[dict], issues: Issues) -> None:
    """종료된 best-of-N 시리즈에서 과반 승리(N//2+1)를 한 팀이 있는지 확인.

    원본의 스코어와 세트 승리 수가 서로 맞아도, 마지막 세트가 빠져 있으면
    (예: Bo3인데 1:1로 종료) 시리즈 결과가 실제와 다르다.
    """
    fmt = state.get("format") or ""
    if not fmt.startswith("best-of-"):
        return
    try:
        n = int(fmt.rsplit("-", 1)[1])
    except ValueError:
        return
    need = n // 2 + 1
    scores = [t.get("score") for t in teams]
    if scores and all(isinstance(x, int) for x in scores) and max(scores) < need:
        unfinished = sum(1 for g in (state.get("games") or []) if not g.get("finished"))
        issues.add(0, "score", "series_incomplete",
                   f"{fmt} 시리즈가 종료로 표시됐지만 {need}승한 팀이 없음 "
                   f"(스코어 {':'.join(map(str, scores))}, 미종료 세트 {unfinished}개는 저장하지 않음)")
