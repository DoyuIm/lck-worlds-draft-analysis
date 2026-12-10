"""GRID Open Access 조회 범위 확인 스크립트.

1) LoL 대회 중 LCK / Worlds 관련 대회 목록
2) 대회별 시리즈 수
3) 시리즈 1개의 Series State에서 세트·승패·밴픽(draftActions) 필드 존재 여부

사용법:  python -m src.probe [--keyword LCK --keyword Worlds]
API 키는 .env 의 GRID_API_KEY 에서 읽으며 출력하지 않습니다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://api-op.grid.gg"
CENTRAL = f"{BASE}/central-data/graphql"
SERIES_STATE = f"{BASE}/live-data-feed/series-state/graphql"
LOL_TITLE_ID = "3"


def load_key() -> str:
    env = Path(__file__).resolve().parent.parent / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    key = os.environ.get("GRID_API_KEY", "")
    if not key:
        sys.exit("GRID_API_KEY 가 .env 에 없습니다.")
    return key


REQUEST_GAP = 1.5  # 초, 요청 간 최소 간격
_last = [0.0]


def gql(url: str, query: str, variables: dict | None, key: str, retries: int = 5) -> dict:
    for attempt in range(retries):
        wait = REQUEST_GAP - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        resp = _gql_once(url, query, variables, key)
        msgs = " ".join(e.get("message", "") for e in resp.get("errors", []))
        if "rate limit" in msgs.lower() or "HTTP 429" in msgs:
            backoff = 15 * (2 ** attempt)
            print(f"  (rate limit, {backoff}초 대기 후 재시도)")
            time.sleep(backoff)
            continue
        return resp
    return resp


def _gql_once(url: str, query: str, variables: dict | None, key: str) -> dict:
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "x-api-key": key},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        return {"errors": [{"message": f"HTTP {e.code}: {e.read()[:300].decode(errors='replace')}"}]}
    except urllib.error.URLError as e:
        return {"errors": [{"message": f"연결 실패: {e.reason}"}]}
    return data


def show_errors(label: str, resp: dict) -> bool:
    if resp.get("errors"):
        print(f"  [{label}] 오류:")
        for err in resp["errors"][:5]:
            print("   -", err.get("message"))
        return True
    return False


TOURNAMENTS_Q = """
query($name: String!, $after: Cursor) {
  tournaments(
    first: 50, after: $after,
    filter: { title: { id: { in: ["%s"] } }, name: { contains: $name } }
  ) {
    totalCount
    pageInfo { hasNextPage endCursor }
    edges { node { id name startDate endDate } }
  }
}
""" % LOL_TITLE_ID

SERIES_Q = """
query($tid: ID!, $after: Cursor) {
  allSeries(
    first: 50, after: $after,
    filter: { tournament: { id: { in: [$tid] }, includeChildren: { equals: true } } }
    orderBy: StartTimeScheduled
  ) {
    totalCount
    pageInfo { hasNextPage endCursor }
    edges { node { id startTimeScheduled tournament { id name } teams { baseInfo { name } } } }
  }
}
"""

STATE_Q = """
query($id: ID!) {
  seriesState(id: $id) {
    id finished
    teams { name won score }
    games {
      sequenceNumber finished
      teams { name side won }
      draftActions { sequenceNumber type drafter { id } draftable { name } }
    }
  }
}
"""


def paged(url, query, variables, key, root):
    nodes, after, total = [], None, None
    while True:
        resp = gql(url, query, {**variables, "after": after}, key)
        if show_errors(root, resp):
            return None, None
        conn = resp["data"][root]
        total = conn.get("totalCount")
        nodes += [e["node"] for e in conn["edges"]]
        if not conn["pageInfo"]["hasNextPage"]:
            return nodes, total
        after = conn["pageInfo"]["endCursor"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keyword", action="append", default=None)
    ap.add_argument("--year", help="이 연도가 이름에 들어간 대회만 시리즈 수 조회")
    ap.add_argument("--include-minor", action="store_true", help="CL/AS/Academy 포함")
    args = ap.parse_args()
    keywords = args.keyword or ["LCK", "Worlds"]
    key = load_key()

    first_series_id = None
    for kw in keywords:
        print(f"\n=== 대회 검색: '{kw}' ===")
        tours, total = paged(CENTRAL, TOURNAMENTS_Q, {"name": kw}, key, "tournaments")
        if tours is None:
            continue
        print(f"  대회 {total}개 (이름 검색 결과 전체)")
        if args.year:
            tours = [t for t in tours if args.year in t["name"]]
        if not args.include_minor:
            minor = ("Academy", " CL ", " AS ", "Challengers")
            tours = [t for t in tours if not any(m in f" {t['name']} " for m in minor)]
        print(f"  시리즈 수 조회 대상 {len(tours)}개")
        for t in tours:
            series, s_total = paged(CENTRAL, SERIES_Q, {"tid": t["id"]}, key, "allSeries")
            count = s_total if series is not None else "조회 실패"
            print(f"  - [{t['id']}] {t['name']} ({t.get('startDate')} ~ {t.get('endDate')}): 시리즈 {count}")
            if series and first_series_id is None:
                first_series_id = series[0]["id"]

    if not first_series_id:
        print("\n시리즈를 찾지 못해 Series State 확인을 건너뜁니다.")
        return

    print(f"\n=== Series State 샘플: 시리즈 {first_series_id} ===")
    resp = gql(SERIES_STATE, STATE_Q, {"id": first_series_id}, key)
    if show_errors("seriesState", resp):
        return
    st = resp["data"]["seriesState"]
    if not st:
        print("  데이터 없음 (접근 권한 밖이거나 미제공)")
        return
    print("  팀:", ", ".join(f"{t['name']} (won={t['won']}, score={t['score']})" for t in st["teams"]))
    for g in st["games"]:
        drafts = g.get("draftActions") or []
        picks = sum(1 for d in drafts if d["type"] == "pick")
        bans = sum(1 for d in drafts if d["type"] == "ban")
        sides = ", ".join(f"{t['name']}={t['side']}{'(W)' if t['won'] else ''}" for t in g["teams"])
        print(f"  세트 {g['sequenceNumber']}: {sides} | 밴픽 {len(drafts)}건 (픽 {picks}, 밴 {bans})")


if __name__ == "__main__":
    main()
