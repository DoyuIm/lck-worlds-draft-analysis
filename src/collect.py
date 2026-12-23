"""대회 단위 수집기.

사용법:  python -m src.collect --tournament 831629        # Worlds 2026
         python -m src.collect --tournament 827842 --tournament 829037 --tournament 830184   # LCK 2026
         python -m src.collect --tournament 831629 --limit 3

같은 대회를 다시 수집해도 upsert라 저장 건수가 늘지 않습니다.
"""

from __future__ import annotations

import argparse

from . import probe
from .db import connect
from .transform import store_series

TOURNAMENT_Q = "query($id: ID!) { tournament(id: $id) { id name } }"

STATE_Q = """
query($id: ID!) {
  seriesState(id: $id) {
    id format started finished startedAt
    teams { id name won score }
    games {
      id sequenceNumber finished startedAt duration
      titleVersion { name }
      teams {
        id name side won kills deaths netWorth structuresDestroyed
        objectives { type completionCount }
        players {
          id name kills deaths killAssistsGiven netWorth character { name }
          inventory { items { name quantity } }
        }
      }
      draftActions { sequenceNumber type drafter { id } draftable { name } }
    }
  }
}
"""


def collect_tournament(conn, key: str, tournament_id: str, limit: int | None = None) -> dict:
    r = probe.gql(probe.CENTRAL, TOURNAMENT_Q, {"id": tournament_id}, key)
    if probe.show_errors("tournament", r) or not r["data"]["tournament"]:
        print(f"대회 {tournament_id}: 정보를 가져오지 못해 건너뜁니다.")
        return {"tournament": tournament_id, "series": 0, "games": 0, "issues": 0, "listed": None}
    tournament = r["data"]["tournament"]

    series, total = probe.paged(probe.CENTRAL, probe.SERIES_Q, {"tid": tournament_id}, key, "allSeries")
    if series is None:
        print(f"{tournament['name']}: 시리즈 목록을 가져오지 못해 건너뜁니다.")
        return {"tournament": tournament["name"], "series": 0, "games": 0, "issues": 0, "listed": None}
    if limit:
        series = series[:limit]
    print(f"\n{tournament['name']}: 시리즈 {total}개 중 {len(series)}개 수집")

    totals = {"tournament": tournament["name"], "series": 0, "games": 0, "issues": 0, "listed": total}
    for i, s in enumerate(series, 1):
        resp = probe.gql(probe.SERIES_STATE, STATE_Q, {"id": s["id"]}, key)
        state = None if probe.show_errors(f"seriesState {s['id']}", resp) else resp["data"]["seriesState"]
        summary = store_series(conn, tournament, s, state)
        totals["series"] += 1
        totals["games"] += summary["games"]
        totals["issues"] += summary["issues"]
        print(f"  [{i}/{len(series)}] {s['id']}: 세트 {summary['games']}, 검증 이슈 {summary['issues']}", flush=True)
    return totals


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tournament", action="append", required=True,
                    help="GRID tournament id (probe 결과의 [id]). 여러 번 줄 수 있음")
    ap.add_argument("--limit", type=int, help="대회마다 앞에서부터 N개 시리즈만")
    args = ap.parse_args()

    key = probe.load_key()
    conn = connect()
    results = [collect_tournament(conn, key, tid, args.limit) for tid in args.tournament]

    print("\n=== 요약 ===")
    for t in results:
        print(f"{t['tournament']}: 목록 {t['listed']} / 수집 시리즈 {t['series']}, 세트 {t['games']}, 검증 이슈 {t['issues']}")


if __name__ == "__main__":
    main()
