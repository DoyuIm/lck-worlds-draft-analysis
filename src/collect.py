"""대회 단위 수집기.

사용법:  python -m src.collect --tournament 831629        # Worlds 2026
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
        players { id name kills deaths killAssistsGiven netWorth character { name } }
      }
      draftActions { sequenceNumber type drafter { id } draftable { name } }
    }
  }
}
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tournament", required=True, help="GRID tournament id (probe 결과의 [id])")
    ap.add_argument("--limit", type=int, help="앞에서부터 N개 시리즈만")
    args = ap.parse_args()

    key = probe.load_key()
    r = probe.gql(probe.CENTRAL, TOURNAMENT_Q, {"id": args.tournament}, key)
    if probe.show_errors("tournament", r) or not r["data"]["tournament"]:
        raise SystemExit("대회 정보를 가져오지 못했습니다.")
    tournament = r["data"]["tournament"]

    series, total = probe.paged(probe.CENTRAL, probe.SERIES_Q, {"tid": args.tournament}, key, "allSeries")
    if series is None:
        raise SystemExit("시리즈 목록을 가져오지 못했습니다.")
    if args.limit:
        series = series[: args.limit]
    print(f"{tournament['name']}: 시리즈 {total}개 중 {len(series)}개 수집")

    conn = connect()
    totals = {"series": 0, "games": 0, "issues": 0}
    for i, s in enumerate(series, 1):
        resp = probe.gql(probe.SERIES_STATE, STATE_Q, {"id": s["id"]}, key)
        state = None if probe.show_errors(f"seriesState {s['id']}", resp) else resp["data"]["seriesState"]
        summary = store_series(conn, tournament, s, state)
        totals["series"] += 1
        totals["games"] += summary["games"]
        totals["issues"] += summary["issues"]
        print(f"  [{i}/{len(series)}] {s['id']}: 세트 {summary['games']}, 검증 이슈 {summary['issues']}")

    print(f"완료: 시리즈 {totals['series']}, 세트 {totals['games']}, 검증 이슈 {totals['issues']}")


if __name__ == "__main__":
    main()
