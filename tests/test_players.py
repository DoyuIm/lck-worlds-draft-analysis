"""가상 데이터로 선수별 챔피언 풀의 분자·분모를 검증합니다 (LOL-12).

Split 2: P1 = Ahri, Vi, Ahri / Split 3: P1 = Lux / LCK Cup: P1 = Zed / Worlds: P1 = Ahri, Ornn
P2는 명단에만 있고 챔피언이 비어 있다(교체 선수). 상대 팀 B의 Q1은 항상 Jinx.
"""

import pytest

from src.db import connect, upsert
from src.players import compare_pool, missing_champion_rows, roster, window_pool

GAMES = [  # tournament, scheduled_at, 세트별 P1 챔피언, finished
    ("S2", "2026-04-01", ["Ahri", "Vi", "Ahri"], 1),
    ("S3", "2026-08-01", ["Lux"], 1),
    ("CUP", "2026-01-01", ["Zed"], 1),
    ("W", "2026-10-20", ["Ahri", "Ornn"], 1),
    ("W", "2026-10-21", ["Teemo"], 0),   # 끝나지 않은 세트는 세지 않는다
]
NAMES = {"S2": "LCK - Split 2 2026", "S3": "LCK - Split 3 2026", "CUP": "LCK Cup 2026", "W": "Worlds 2026"}


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "p.sqlite")
    for tid, name in NAMES.items():
        upsert(c, "tournament", {"tournament_id": tid, "name": name}, ("tournament_id",))
    for i, (tid, date, champs, finished) in enumerate(GAMES):
        sid = f"s{i}"
        upsert(c, "series", {"series_id": sid, "tournament_id": tid, "scheduled_at": date}, ("series_id",))
        for seq, champ in enumerate(champs, 1):
            gid = f"{sid}g{seq}"
            upsert(c, "game", {"game_id": gid, "series_id": sid, "seq": seq, "finished": finished}, ("game_id",))
            for team, side in (("A", "blue"), ("B", "red")):
                upsert(c, "game_team", {"game_id": gid, "team_id": team, "name": team, "side": side},
                       ("game_id", "team_id"))
            for pid, team, ch in (("P1", "A", champ), ("P2", "A", None), ("Q1", "B", "Jinx")):
                upsert(c, "game_player", {"game_id": gid, "player_id": pid, "team_id": team, "name": pid,
                                          "champion": ch}, ("game_id", "player_id"))
    c.commit()
    return c


def test_counts_and_denominators_per_league(conn):
    r = compare_pool(conn, team_id="A", player_id="P1")
    # LCK Cup의 Zed와 끝나지 않은 Teemo는 어느 쪽에도 없다
    assert (r["lck_games"], r["worlds_games"]) == (4, 2)
    assert {x["champion"]: (x["lck"], x["worlds"]) for x in r["rows"]} == {
        "Ahri": (2, 1), "Ornn": (0, 1), "Vi": (1, 0), "Lux": (1, 0)}
    assert (r["lck_pool"], r["worlds_pool"]) == (3, 2)
    assert (r["kept"], r["new"], r["worlds_on_kept"]) == (["Ahri"], ["Ornn"], 1)


def test_split3_scope_changes_kept(conn):
    r = compare_pool(conn, team_id="A", player_id="P1", lck_tournament_ids=["S3"])
    assert (r["lck_games"], r["kept"]) == (1, [])
    assert r["lck_window"] is None   # LCK 1세트 < 월즈 2세트


def test_missing_champion_is_excluded_and_counted(conn):
    assert [(p["player_id"], p["games"]) for p in roster(conn, "LCK", "A")] == [("P1", 4)]
    assert missing_champion_rows(conn, "A") == 6   # LCK 4 + 월즈 2 (LCK Cup·미종료 제외)
    assert missing_champion_rows(conn, "B") == 0


def test_window_pool():
    # 연속 2세트: {A,B} {B,A} {A,A} → 2, 2, 1
    assert window_pool(["A", "B", "A", "A"], 2) == {"mean": 5 / 3, "min": 1, "max": 2}
    assert window_pool(["A"], 2) is None
    assert window_pool([], 0) is None
