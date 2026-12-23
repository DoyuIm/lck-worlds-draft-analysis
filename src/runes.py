"""선수별 룬과 피해량 수집: Leaguepedia → player_rune.

GRID Open Access에는 룬과 챔피언에게 준 피해량이 없어 Leaguepedia(https://lol.fandom.com, CC BY-SA 3.0)의 공개 API에서 가져온다.
두 출처에는 공통 ID가 없으므로 시작 시각이 가깝고 픽 10개가 모두 같은 세트만 연결한다.
연결되지 않거나 후보가 둘 이상이면 저장하지 않고 건수만 알린다.

    python -m src.runes
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from .db import connect, upsert

API = "https://lol.fandom.com/api.php"
PAGE = 500
GAP = 10.0  # 요청 사이 간격(초). 3초로는 요청 한도에 걸렸다
WAIT = 60.0  # 한도에 걸렸을 때 쉬는 시간(초)
RETRIES = 4
MAX_DIFF = timedelta(days=1)
FIELDS = {"Link": "player", "Champion": "champion", "KeystoneRune": "keystone", "PrimaryTree": "primary_tree",
          "SecondaryTree": "secondary_tree", "Runes": "runes", "DamageToChampions": "damage", "DateTime_UTC": "at", "GameId": "source_game"}
WHERE = "SP.OverviewPage LIKE 'LCK/2026%' OR SP.OverviewPage LIKE '2026 Season World Championship/%'"


def norm(name: str | None) -> str:
    """표기 차이(공백, 따옴표, 마침표)를 없앤 비교용 이름."""
    key = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    return {"nunuwillump": "nunu", "renataglasc": "renata"}.get(key, key)


def fetch() -> list[dict]:
    rows: list[dict] = []
    limited = 0
    while True:
        params = {"action": "cargoquery", "format": "json", "tables": "ScoreboardPlayers=SP",
                  "fields": ",".join(f"SP.{f}={alias}" for f, alias in FIELDS.items()), "where": WHERE,
                  "order_by": "SP.GameId,SP.Champion", "limit": PAGE, "offset": len(rows)}
        req = urllib.request.Request(f"{API}?{urllib.parse.urlencode(params)}",
                                     headers={"User-Agent": "Mozilla/5.0 (compatible; non-commercial research script)"})
        with urllib.request.urlopen(req, timeout=60) as res:
            body = json.load(res)
        if (body.get("error") or {}).get("code") == "ratelimited" and limited < RETRIES:
            limited += 1
            print(f"  요청 한도에 걸려 {WAIT:.0f}초 쉽니다 ({limited}/{RETRIES})", flush=True)
            time.sleep(WAIT)
            continue
        if "cargoquery" not in body:
            raise RuntimeError(f"Leaguepedia 응답 오류: {str(body.get('error', body))[:300]}")
        page = [r["title"] for r in body["cargoquery"]]
        rows += page
        print(f"  {len(rows)}줄 받음", flush=True)
        if len(page) < PAGE:
            return rows
        time.sleep(GAP)


def _time(text: str) -> datetime:
    at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def store(conn: sqlite3.Connection, rows: list[dict]) -> dict:
    """룬을 세트에 연결해 저장한다. 다시 실행해도 행이 늘지 않는다."""
    source: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        source[r["source_game"]].append(r)
    by_picks: dict[frozenset, list[tuple[datetime, str]]] = defaultdict(list)
    for sid, rs in source.items():
        picks = frozenset(norm(r["champion"]) for r in rs)
        if len(picks) == 10 and rs[0]["at"]:
            by_picks[picks].append((_time(rs[0]["at"]), sid))

    games: dict[str, dict] = defaultdict(lambda: {"at": None, "champs": {}})
    for gid, at, champ in conn.execute(
            """SELECT g.game_id, COALESCE(g.started_at, s.started_at, s.scheduled_at), d.champion
               FROM game g JOIN series s USING (series_id) JOIN draft_action d USING (game_id)
               WHERE d.type = 'pick'"""):
        games[gid]["at"] = at
        games[gid]["champs"][norm(champ)] = champ

    result = {"games": len(games), "matched": 0, "unmatched": [], "rows": 0, "no_runes": 0, "damage": 0}
    for gid, g in games.items():
        found = [sid for at, sid in by_picks.get(frozenset(g["champs"]), [])
                 if g["at"] and abs(at - _time(g["at"])) <= MAX_DIFF]
        if len(found) != 1:
            result["unmatched"].append(gid)
            continue
        result["matched"] += 1
        for r in source[found[0]]:
            damage = r.get("damage")
            damage = int(damage) if damage not in (None, "") else None
            if not r["runes"]:
                result["no_runes"] += 1
                if damage is None:
                    continue
            result["damage"] += damage is not None
            upsert(conn, "player_rune", {
                "game_id": gid, "champion": g["champs"][norm(r["champion"])],
                **{k: r[k] or None for k in ("keystone", "primary_tree", "secondary_tree", "runes", "source_game")},
                "damage": damage,
            }, ("game_id", "champion"))
            result["rows"] += 1
    conn.commit()
    return result


def main() -> None:
    conn = connect()
    r = store(conn, fetch())
    print(f"세트 {r['matched']}/{r['games']}개 연결, 선수 {r['rows']}건 저장(피해량 {r['damage']}건), 원본에 룬이 없는 선수 {r['no_runes']}건")
    for gid in r["unmatched"]:
        row = conn.execute(
            """SELECT s.scheduled_at, g.seq, (SELECT GROUP_CONCAT(name, ' vs ') FROM game_team WHERE game_id = g.game_id)
               FROM game g JOIN series s USING (series_id) WHERE g.game_id = ?""", (gid,)).fetchone()
        print(f"  연결 안 됨: {str(row[0])[:10]} {row[2]} 세트 {row[1]}")


if __name__ == "__main__":
    main()
