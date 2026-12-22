"""팀·진영별 픽밴 집계 (LOL-6).

분모는 조건에 맞는 끝난 세트 수, 분자는 그 세트들에서 해당 챔피언이
픽·밴된 세트 수입니다. 화면과 테스트가 같은 뷰(v_team_game, v_team_draft)를 읽습니다.
LCK와 Worlds는 합산하지 않으므로 대회 구분(league)을 항상 하나만 받습니다.

    python -m src.aggregate --csv data/aggregate.csv
"""

from __future__ import annotations

import argparse
import csv
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .db import ROOT, connect

KINDS = ("pick", "ban", "banned_against")
SIDES = (None, "blue", "red")


@dataclass
class DraftRates:
    """한 조건의 집계 결과. rows는 챔피언마다 {champion, pick, ban, banned_against}."""

    games: int
    rows: list[dict] = field(default_factory=list)

    def rate(self, row: dict, kind: str) -> float:
        return row[kind] / self.games if self.games else 0.0

    def label(self, row: dict, kind: str) -> str:
        """화면 표시용: '40% (8/20세트)'."""
        return f"{self.rate(row, kind):.0%} ({row[kind]}/{self.games}세트)"


def _where(league: str, team_id: str | None, side: str | None, opp_region: str | None,
           tournament_ids: list[str] | None, exclude_team: str | None = None) -> tuple[str, list]:
    clauses, params = ["league = ?"], [league]
    if team_id:
        clauses.append("team_id = ?")
        params.append(team_id)
    if exclude_team:
        clauses.append("team_id <> ?")
        params.append(exclude_team)
    if side:
        clauses.append("side = ?")
        params.append(side)
    if opp_region:
        clauses.append("opp_region = ?")
        params.append(opp_region)
    if tournament_ids:
        clauses.append(f"tournament_id IN ({', '.join('?' * len(tournament_ids))})")
        params.extend(tournament_ids)
    return " AND ".join(clauses), params


# 팀-세트 하나를 세는 키. 한 팀만 볼 때는 세트 수, 여러 팀을 볼 때는 팀-세트 수가 된다.
_TEAM_GAME = "game_id || '|' || team_id"


def draft_rates(conn: sqlite3.Connection, *, league: str, team_id: str | None = None, side: str | None = None,
                opp_region: str | None = None, tournament_ids: list[str] | None = None,
                exclude_team: str | None = None) -> DraftRates:
    """대회 구분·팀·진영(·상대 지역)별 챔피언 픽·밴 횟수와 분모.

    team_id를 주면 그 팀의 세트 수가 분모다. team_id 없이 exclude_team을 주면
    그 팀을 뺀 나머지 팀 전체의 팀-세트 수가 분모인 메타 기준선이 된다.
    """
    where, params = _where(league, team_id, side, opp_region, tournament_ids, exclude_team)
    games = conn.execute(f"SELECT COUNT(DISTINCT {_TEAM_GAME}) FROM v_team_game WHERE {where}", params).fetchone()[0]
    sums = ", ".join(f"COUNT(DISTINCT CASE WHEN kind = '{k}' THEN {_TEAM_GAME} END) AS {k}" for k in KINDS)
    rows = conn.execute(
        f"SELECT champion, {sums} FROM v_team_draft WHERE {where} "
        "GROUP BY champion ORDER BY pick DESC, ban DESC, banned_against DESC, champion",
        params,
    ).fetchall()
    return DraftRates(games=games, rows=[dict(r) for r in rows])


def meta_rates(conn: sqlite3.Connection, *, league: str, exclude_team: str, side: str | None = None,
               tournament_ids: list[str] | None = None) -> DraftRates:
    """메타 기준선: 같은 대회 구분에서 exclude_team을 뺀 모든 팀의 팀-세트당 픽·밴 비율."""
    return draft_rates(conn, league=league, side=side, tournament_ids=tournament_ids, exclude_team=exclude_team)


def pick_priority(conn: sqlite3.Connection, *, league: str, team_id: str, side: str | None = None,
                  opp_region: str | None = None, tournament_ids: list[str] | None = None) -> dict[str, dict]:
    """챔피언마다 팀의 몇 번째 픽(1~5)이었는지 평균과, 1페이즈(전체 순서 7~12)에 고른 횟수."""
    where, params = _where(league, team_id, side, opp_region, tournament_ids)
    rows = conn.execute(
        f"""
        SELECT champion,
               COUNT(*) AS picks,
               AVG((SELECT COUNT(*) FROM draft_action d2
                    WHERE d2.game_id = v.game_id AND d2.team_id = v.team_id
                      AND d2.type = 'pick' AND d2.seq <= v.draft_seq)) AS avg_pick_no,
               SUM(CASE WHEN draft_seq BETWEEN 7 AND 12 THEN 1 ELSE 0 END) AS phase1
        FROM v_team_draft v
        WHERE kind = 'pick' AND {where}
        GROUP BY champion
        """,
        params,
    ).fetchall()
    return {r["champion"]: {"picks": r["picks"], "avg_pick_no": r["avg_pick_no"], "phase1": r["phase1"]} for r in rows}


def tournament_ids(conn: sqlite3.Connection, league: str, name_like: str | None = None) -> list[str]:
    """대회 구분에 속한 대회 ID. name_like로 좁힌다 (예: '%Split 3%')."""
    sql, params = "SELECT tournament_id FROM v_tournament WHERE league = ?", [league]
    if name_like:
        sql += " AND name LIKE ?"
        params.append(name_like)
    return [r[0] for r in conn.execute(sql + " ORDER BY tournament_id", params)]


def patch_counts(conn: sqlite3.Connection, *, league: str, team_id: str | None = None, side: str | None = None,
                 opp_region: str | None = None, tournament_ids: list[str] | None = None) -> list[tuple[str, int]]:
    """조건에 맞는 세트의 패치 분포 (패치, 세트 수). 패치가 비어 있으면 '미상'."""
    where, params = _where(league, team_id, side, opp_region, tournament_ids)
    rows = [(r[0], r[1]) for r in conn.execute(
        f"SELECT COALESCE(patch, '미상'), COUNT(DISTINCT game_id) FROM v_team_game WHERE {where} GROUP BY 1", params)]
    return sorted(rows, key=lambda r: _version_key(r[0]))


def _version_key(patch: str) -> tuple:
    """'16.6' < '16.10' 순서로 정렬. 숫자가 아닌 값('미상')은 맨 뒤."""
    try:
        return (0, *(int(x) for x in patch.split(".")))
    except ValueError:
        return (1, patch)


def carryover(conn: sqlite3.Connection, team_id: str, top_n: int = 10, *, side: str | None = None,
              base: str = "LCK", target: str = "Worlds", base_tournament_ids: list[str] | None = None,
              opp_region: str | None = None) -> dict:
    """base(LCK)에서 많이 고른 상위 N개 챔피언 중 target(Worlds)에서도 고른 것과, target에서 새로 고른 것.

    N번째와 픽 횟수가 같은 챔피언은 모두 넣으므로 kept + dropped가 N개보다 많을 수 있다.
    """
    b = draft_rates(conn, league=base, team_id=team_id, side=side, tournament_ids=base_tournament_ids)
    t = draft_rates(conn, league=target, team_id=team_id, side=side, opp_region=opp_region)
    picked = [r for r in b.rows if r["pick"] > 0]
    cutoff = picked[top_n - 1]["pick"] if len(picked) > top_n else 1
    top = [r for r in picked if r["pick"] >= cutoff]
    base_picked = {r["champion"] for r in b.rows if r["pick"] > 0}
    target_picks = {r["champion"]: r["pick"] for r in t.rows if r["pick"] > 0}
    return {
        "base_games": b.games,
        "target_games": t.games,
        "kept": [r["champion"] for r in top if r["champion"] in target_picks],
        "dropped": [r["champion"] for r in top if r["champion"] not in target_picks],
        "new": sorted((c for c in target_picks if c not in base_picked), key=lambda c: (-target_picks[c], c)),
    }


def export_rows(conn: sqlite3.Connection) -> list[dict]:
    """모든 대회 구분·팀·진영 조합의 집계를 정해진 순서로 펼친다 (재수집 불변 확인용)."""
    teams = conn.execute("SELECT DISTINCT league, team_id, team FROM v_team_game ORDER BY league, team_id").fetchall()
    out = []
    for league, team_id, team in teams:
        for side in SIDES:
            res = draft_rates(conn, league=league, team_id=team_id, side=side)
            for r in res.rows:
                out.append({"league": league, "team_id": team_id, "team": team, "side": side or "all",
                            "games": res.games, **r})
    return out


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = ["league", "team_id", "team", "side", "games", "champion", *KINDS]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--csv", default=str(ROOT / "data" / "aggregate.csv"))
    args = ap.parse_args()
    conn = connect()
    rows = export_rows(conn)
    write_csv(rows, Path(args.csv))
    print(f"{len(rows)}행 → {args.csv}")


if __name__ == "__main__":
    main()
