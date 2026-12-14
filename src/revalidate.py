"""저장된 원본 응답(raw_series)으로 검증을 다시 돌립니다. API를 호출하지 않습니다.

검증 규칙을 바꾼 뒤 기존 데이터에 적용할 때 씁니다.

    python -m src.revalidate
"""

from __future__ import annotations

import json

from .db import connect
from .transform import store_series


def main() -> None:
    conn = connect()
    rows = conn.execute(
        """SELECT r.series_id, r.payload, s.scheduled_at, s.stage, t.tournament_id, t.name
           FROM raw_series r JOIN series s USING (series_id) JOIN tournament t USING (tournament_id)
           ORDER BY t.name, s.scheduled_at"""
    ).fetchall()
    for sid, payload, at, stage, tid, tname in rows:
        meta = {"id": sid, "startTimeScheduled": at, "tournament": {"name": stage}}
        store_series(conn, {"id": tid, "name": tname}, meta, json.loads(payload))
    by_issue = conn.execute("SELECT issue, COUNT(*) FROM validation_issue GROUP BY issue ORDER BY issue").fetchall()
    print(f"{len(rows)}개 시리즈 재검증:", ", ".join(f"{i} {n}" for i, n in by_issue))


if __name__ == "__main__":
    main()
