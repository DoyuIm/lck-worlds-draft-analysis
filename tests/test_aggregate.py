"""가상 데이터로 픽률·밴율의 분자·분모를 검증합니다 (LOL-6).

세트 구성 (A·B는 LCK 팀, X는 타 지역 팀):
  LCK    g1 A(블루) vs B   g2 A(레드) vs B   g5 끝나지 않은 세트 (제외)
  LCK Cup gc A(블루) vs B  (LCK와 합산하지 않음)
  Worlds g3 A(블루) vs X   g4 A(레드) vs B
"""

import json
from pathlib import Path

import pytest

from src.aggregate import carryover, draft_rates, export_rows, write_csv
from src.db import connect, upsert
from src.transform import store_series

TOURNAMENTS = {"L": "LCK - Split 2 2026", "C": "LCK - LCK Cup 2026", "W": "Worlds - 2026"}
# game_id: (tournament, series, finished, {team: side}, picks, bans)
GAMES = {
    "g1": ("L", "s1", 1, {"A": "blue", "B": "red"},
           {"A": ["Ahri", "Jinx"], "B": ["Lux"]}, {"A": ["Zed"], "B": ["Yone"]}),
    "g2": ("L", "s1", 1, {"A": "red", "B": "blue"},
           {"A": ["Ahri", "Kaisa"], "B": ["Sylas"]}, {"A": ["Azir"], "B": ["Yone"]}),
    "g5": ("L", "s1", 0, {"A": "blue", "B": "red"},
           {"A": ["Ahri"], "B": []}, {"A": [], "B": ["Yone"]}),
    "gc": ("C", "sc", 1, {"A": "blue", "B": "red"},
           {"A": ["Ahri"], "B": []}, {"A": [], "B": []}),
    "g3": ("W", "s2", 1, {"A": "blue", "X": "red"},
           {"A": ["Ahri", "Rumble"], "X": ["Lux"]}, {"A": ["Zed"], "X": ["Kaisa"]}),
    "g4": ("W", "s3", 1, {"A": "red", "B": "blue"},
           {"A": ["Rumble", "Lux"], "B": ["Ahri"]}, {"A": [], "B": ["Yone"]}),
}


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "agg.sqlite")
    for tid, name in TOURNAMENTS.items():
        upsert(c, "tournament", {"tournament_id": tid, "name": name}, ("tournament_id",))
    for gid, (tid, sid, finished, sides, picks, bans) in GAMES.items():
        upsert(c, "series", {"series_id": sid, "tournament_id": tid}, ("series_id",))
        for team in sides:
            upsert(c, "series_team", {"series_id": sid, "team_id": team, "name": f"Team {team}"},
                   ("series_id", "team_id"))
        upsert(c, "game", {"game_id": gid, "series_id": sid, "seq": list(GAMES).index(gid) + 1,
                           "finished": finished}, ("game_id",))
        for team, side in sides.items():
            upsert(c, "game_team", {"game_id": gid, "team_id": team, "name": f"Team {team}", "side": side},
                   ("game_id", "team_id"))
        n = 0
        for kind, by_team in (("ban", bans), ("pick", picks)):
            for team, champs in by_team.items():
                for champ in champs:
                    n += 1
                    upsert(c, "draft_action", {"game_id": gid, "seq": n, "type": kind, "team_id": team,
                                               "champion": champ}, ("game_id", "seq"))
    c.commit()
    return c


def row(res, champ):
    return next(r for r in res.rows if r["champion"] == champ)


def test_denominator_is_finished_games_of_that_league(conn):
    assert draft_rates(conn, league="LCK", team_id="A").games == 2      # g5(미종료)·gc(LCK Cup) 제외
    assert draft_rates(conn, league="LCK Cup", team_id="A").games == 1
    assert draft_rates(conn, league="Worlds", team_id="A").games == 2


def test_pick_ban_and_banned_against_counts(conn):
    res = draft_rates(conn, league="LCK", team_id="A")
    assert row(res, "Ahri") == {"champion": "Ahri", "pick": 2, "ban": 0, "banned_against": 0}
    assert row(res, "Zed")["ban"] == 1
    assert row(res, "Yone") == {"champion": "Yone", "pick": 0, "ban": 0, "banned_against": 2}
    assert "Lux" not in {r["champion"] for r in res.rows}  # 상대(B)의 픽은 A의 집계에 들어가지 않는다
    assert res.label(row(res, "Jinx"), "pick") == "50% (1/2세트)"


def test_side_filter(conn):
    blue = draft_rates(conn, league="LCK", team_id="A", side="blue")
    red = draft_rates(conn, league="LCK", team_id="A", side="red")
    assert (blue.games, red.games) == (1, 1)
    assert row(blue, "Jinx")["pick"] == 1 and "Kaisa" not in {r["champion"] for r in blue.rows}
    assert row(red, "Kaisa")["pick"] == 1


def test_opponent_region_at_worlds(conn):
    other = draft_rates(conn, league="Worlds", team_id="A", opp_region="타 지역")
    lck = draft_rates(conn, league="Worlds", team_id="A", opp_region="LCK")
    assert (other.games, lck.games) == (1, 1)
    assert row(other, "Kaisa")["banned_against"] == 1   # X가 A를 상대로 밴
    assert row(lck, "Yone")["banned_against"] == 1


def test_carryover_lck_to_worlds(conn):
    res = carryover(conn, "A", top_n=3)
    assert res["base_games"] == 2 and res["target_games"] == 2
    assert res["kept"] == ["Ahri"]
    assert res["dropped"] == ["Jinx", "Kaisa"]
    assert res["new"] == ["Rumble", "Lux"]


def test_export_is_stable_after_restore(tmp_path):
    fixture = json.loads((Path(__file__).parent / "fixtures" / "series_fake.json").read_text())
    c = connect(tmp_path / "fx.sqlite")
    store_series(c, fixture["tournament"], fixture["series"], fixture["state"])
    first, second = tmp_path / "a.csv", tmp_path / "b.csv"
    write_csv(export_rows(c), first)
    store_series(c, fixture["tournament"], fixture["series"], fixture["state"])
    write_csv(export_rows(c), second)
    assert first.read_bytes() == second.read_bytes()
    picks = c.execute("SELECT COUNT(*) FROM v_team_draft WHERE kind='pick'").fetchone()[0]
    assert picks == 30  # 3세트 × 2팀 × 5픽
