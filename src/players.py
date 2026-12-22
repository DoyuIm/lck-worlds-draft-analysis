"""선수별 챔피언 풀: LCK vs 월즈 (LOL-12).

분모는 선수가 실제로 챔피언을 고른 세트다. 명단에는 있지만 챔피언이 비어 있는 행(교체 선수)은
세지 않고 missing_champion_rows로 건수만 보여 준다. 두 대회는 합산하지 않는다.
"""

from __future__ import annotations

import sqlite3
from collections import Counter

from .aggregate import _where


def _games(conn: sqlite3.Connection, league: str, team_id: str, player_id: str,
           tournament_ids: list[str] | None) -> list[str]:
    """선수가 세트마다 쓴 챔피언을 경기 순서대로."""
    where, params = _where(league, team_id, None, None, tournament_ids)
    return [r[0] for r in conn.execute(
        f"""SELECT p.champion
            FROM (SELECT * FROM v_team_game WHERE {where}) t
            JOIN game_player p ON p.game_id = t.game_id AND p.team_id = t.team_id
            JOIN series s ON s.series_id = t.series_id
            WHERE p.player_id = ? AND p.champion IS NOT NULL
            ORDER BY s.scheduled_at, t.series_id, t.game_seq""", [*params, player_id])]


def roster(conn: sqlite3.Connection, league: str, team_id: str) -> list[dict]:
    """대회에서 챔피언을 고른 선수와 세트 수. 세트 수가 많은 순."""
    return [dict(r) for r in conn.execute(
        """SELECT p.player_id, MAX(p.name) AS name, COUNT(*) AS games
           FROM v_team_game t JOIN game_player p ON p.game_id = t.game_id AND p.team_id = t.team_id
           WHERE t.league = ? AND t.team_id = ? AND p.champion IS NOT NULL
           GROUP BY p.player_id ORDER BY games DESC, name""", (league, team_id))]


def missing_champion_rows(conn: sqlite3.Connection, team_id: str | None = None) -> int:
    """LCK·월즈의 끝난 세트에서 챔피언이 비어 있어 집계에서 뺀 선수 행 수."""
    return conn.execute(
        """SELECT COUNT(*) FROM v_team_game t
           JOIN game_player p ON p.game_id = t.game_id AND p.team_id = t.team_id
           WHERE p.champion IS NULL AND t.league IN ('LCK', 'Worlds') AND (? IS NULL OR t.team_id = ?)""",
        (team_id, team_id)).fetchone()[0]


def window_pool(champions: list[str], n: int) -> dict | None:
    """연속 n세트를 한 세트씩 밀며 잘랐을 때 서로 다른 챔피언 수의 평균·최소·최대.

    세트 수가 다른 두 대회의 풀 크기를 같은 세트 수로 맞춰 보려는 값이다.
    무작위로 뽑지 않고 연속으로 잘라 시리즈 안의 피어리스 제약을 유지한다.
    """
    if n < 1 or len(champions) < n:
        return None
    sizes = [len(set(champions[i:i + n])) for i in range(len(champions) - n + 1)]
    return {"mean": sum(sizes) / len(sizes), "min": min(sizes), "max": max(sizes)}


def compare_pool(conn: sqlite3.Connection, *, team_id: str, player_id: str,
                 lck_tournament_ids: list[str] | None = None) -> dict:
    """선수의 LCK 풀과 월즈 풀.

    rows: 챔피언별 {champion, lck, worlds} 세트 수. kept: 두 대회 모두, new: 월즈에서만 쓴 챔피언.
    worlds_on_kept: 월즈 세트 중 LCK에서도 쓴 챔피언을 고른 세트 수.
    lck_window: LCK에서 월즈 세트 수만큼 연속으로 잘랐을 때의 풀 크기 (window_pool).
    """
    lck_games = _games(conn, "LCK", team_id, player_id, lck_tournament_ids)
    worlds_games = _games(conn, "Worlds", team_id, player_id, None)
    lck, worlds = Counter(lck_games), Counter(worlds_games)
    rows = [{"champion": c, "lck": lck[c], "worlds": worlds[c]} for c in lck.keys() | worlds.keys()]
    rows.sort(key=lambda r: (-r["worlds"], -r["lck"], r["champion"]))
    return {
        "lck_games": len(lck_games), "worlds_games": len(worlds_games),
        "lck_pool": len(lck), "worlds_pool": len(worlds), "rows": rows,
        "kept": [r["champion"] for r in rows if r["lck"] and r["worlds"]],
        "new": [r["champion"] for r in rows if not r["lck"]],
        "worlds_on_kept": sum(r["worlds"] for r in rows if r["lck"]),
        "lck_window": window_pool(lck_games, len(worlds_games)),
    }
