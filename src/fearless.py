"""피어리스 드래프트 효과: 세트 번호별 픽 분포와 보정 픽률 (LOL-11).

피어리스에서는 시리즈 앞 세트에서 어느 팀이든 고른 챔피언을 양 팀 모두 다시 쓸 수 없다(소진).
그래서 단순 픽률(픽 / 전체 세트)은 이미 소진돼 고를 수 없던 세트까지 분모에 넣는다.
보정 픽률은 그 챔피언이 소진되지 않은 세트만 분모로 쓴다. 밴은 소진으로 치지 않는다.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict

from .aggregate import _where


def _load(conn: sqlite3.Connection, league: str, team_id: str, tournament_ids: list[str] | None,
          multi_only: bool) -> list[dict]:
    """팀의 세트마다 {seq, picks(이 팀의 픽), burned(시작 전에 소진된 챔피언)}."""
    where, params = _where(league, team_id, None, None, tournament_ids)
    if multi_only:
        where += " AND COALESCE(format, '') <> 'best-of-1'"
    games = conn.execute(
        f"SELECT game_id, series_id, game_seq FROM v_team_game WHERE {where} ORDER BY series_id, game_seq", params
    ).fetchall()
    # 소진은 양 팀의 픽으로 계산하므로 팀 조건 없이 모두 읽는다.
    by_series: dict[str, list[tuple]] = defaultdict(list)
    for sid, seq, gid, tid, champ in conn.execute(
        "SELECT g.series_id, g.seq, g.game_id, d.team_id, d.champion "
        "FROM draft_action d JOIN game g USING (game_id) WHERE d.type = 'pick'"
    ):
        by_series[sid].append((seq, gid, tid, champ))
    return [{
        "seq": g["game_seq"],
        "picks": {c for _, gid, tid, c in by_series[g["series_id"]] if gid == g["game_id"] and tid == team_id},
        "burned": {c for seq, _, _, c in by_series[g["series_id"]] if seq < g["game_seq"]},
    } for g in games]


def champion_rates(conn: sqlite3.Connection, *, league: str, team_id: str,
                   tournament_ids: list[str] | None = None, multi_only: bool = False) -> list[dict]:
    """챔피언별 픽 횟수와 분모.

    games: 전체 세트, available: 소진되지 않은 세트,
    g1_*: 1세트, later_*: 2세트 이후(분모는 소진되지 않은 세트).
    """
    games = _load(conn, league, team_id, tournament_ids, multi_only)
    champs = {c for g in games for c in g["picks"]}
    first = [g for g in games if g["seq"] == 1]
    later = [g for g in games if g["seq"] > 1]

    def count(gs, c):
        return sum(c in g["picks"] for g in gs), sum(c not in g["burned"] for g in gs)

    rows = []
    for c in champs:
        picks, available = count(games, c)
        g1_picks, g1_games = count(first, c)
        later_picks, later_available = count(later, c)
        rows.append({"champion": c, "picks": picks, "games": len(games), "available": available,
                     "g1_picks": g1_picks, "g1_games": g1_games,
                     "later_picks": later_picks, "later_available": later_available})
    return sorted(rows, key=lambda r: (-r["picks"], r["champion"]))


def core_champions(rows: list[dict], n: int = 10) -> list[str]:
    """champion_rates 결과에서 픽 횟수 상위 n개. n번째와 횟수가 같은 챔피언은 모두 넣는다."""
    ranked = sorted(rows, key=lambda r: (-r["picks"], r["champion"]))
    if len(ranked) <= n:
        return [r["champion"] for r in ranked]
    return [r["champion"] for r in ranked if r["picks"] >= ranked[n - 1]["picks"]]


def game_number_summary(conn: sqlite3.Connection, *, league: str, team_id: str, core: list[str],
                        tournament_ids: list[str] | None = None, multi_only: bool = True) -> list[dict]:
    """세트 번호별 세트 수와 주력 챔피언(core)의 상태.

    core_burned: 세트 시작 때 이미 소진된 주력 챔피언 수의 평균.
    core_picks / picks: 그 세트들의 픽 중 주력 챔피언 수와 전체 픽 수.
    """
    games = _load(conn, league, team_id, tournament_ids, multi_only)
    core_set = set(core)
    out = []
    for seq in sorted({g["seq"] for g in games}):
        gs = [g for g in games if g["seq"] == seq]
        out.append({"seq": seq, "games": len(gs),
                    "core_burned": sum(len(core_set & g["burned"]) for g in gs) / len(gs),
                    "core_picks": sum(len(core_set & g["picks"]) for g in gs),
                    "picks": sum(len(g["picks"]) for g in gs)})
    return out


def reuse_count(conn: sqlite3.Connection, league: str) -> tuple[int, int]:
    """(시리즈 안에서 앞 세트에 나온 챔피언을 다시 고른 횟수, 2세트 이후 픽 수). 양 팀 합산."""
    reused, total = conn.execute(
        """SELECT COALESCE(SUM(EXISTS(
                      SELECT 1 FROM draft_action p JOIN game pg USING (game_id)
                      WHERE pg.series_id = v.series_id AND pg.seq < v.game_seq
                        AND p.type = 'pick' AND p.champion = v.champion)), 0), COUNT(*)
           FROM v_team_draft v WHERE v.kind = 'pick' AND v.league = ? AND v.game_seq > 1""", (league,)).fetchone()
    return reused, total
