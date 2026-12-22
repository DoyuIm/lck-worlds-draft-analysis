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


# ---------------------------------------------------------------- LOL-7: 메타 기준선 · 픽 우선순위 · 대회 범위

from src.aggregate import meta_rates, patch_counts, pick_priority, tournament_ids  # noqa: E402

# 표준 드래프트 순서(1~20)로 넣는 LCK Split 3 세트 하나. A 블루 vs B 레드, 패치 16.15.
# 1~6 밴, 7~12 픽 1페이즈, 13~16 밴, 17~20 픽 2페이즈.
STANDARD = [
    (1, "ban", "A", "Azir"), (2, "ban", "B", "Yone"), (3, "ban", "A", "Zeri"), (4, "ban", "B", "Vi"),
    (5, "ban", "A", "Rell"), (6, "ban", "B", "Nami"),
    (7, "pick", "A", "Ahri"), (8, "pick", "B", "Lux"), (9, "pick", "B", "Sylas"),
    (10, "pick", "A", "Jinx"), (11, "pick", "A", "Kaisa"), (12, "pick", "B", "Gnar"),
    (13, "ban", "B", "Ornn"), (14, "ban", "A", "Lulu"), (15, "ban", "B", "Sejuani"), (16, "ban", "A", "Poppy"),
    (17, "pick", "B", "Leona"), (18, "pick", "A", "Rumble"), (19, "pick", "A", "Braum"), (20, "pick", "B", "Varus"),
]


def add_split3_game(c):
    upsert(c, "tournament", {"tournament_id": "S", "name": "LCK - Split 3 2026"}, ("tournament_id",))
    upsert(c, "series", {"series_id": "s4", "tournament_id": "S"}, ("series_id",))
    for team in "AB":
        upsert(c, "series_team", {"series_id": "s4", "team_id": team, "name": f"Team {team}"}, ("series_id", "team_id"))
    upsert(c, "game", {"game_id": "g7", "series_id": "s4", "seq": 1, "finished": 1, "patch": "16.15"}, ("game_id",))
    for team, side in (("A", "blue"), ("B", "red")):
        upsert(c, "game_team", {"game_id": "g7", "team_id": team, "name": f"Team {team}", "side": side},
               ("game_id", "team_id"))
    for seq, kind, team, champ in STANDARD:
        upsert(c, "draft_action", {"game_id": "g7", "seq": seq, "type": kind, "team_id": team, "champion": champ},
               ("game_id", "seq"))
    c.commit()


def test_meta_baseline_excludes_the_team(conn):
    lck = meta_rates(conn, league="LCK", exclude_team="A")
    assert lck.games == 2                                   # B의 LCK 끝난 세트 g1·g2 (팀-세트 수)
    assert row(lck, "Yone")["ban"] == 2 and row(lck, "Lux")["pick"] == 1
    assert "Ahri" not in {r["champion"] for r in lck.rows if r["pick"]}   # A의 픽은 기준선에서 빠진다
    worlds = meta_rates(conn, league="Worlds", exclude_team="A")
    assert worlds.games == 2                                # X(g3) + B(g4)
    assert row(worlds, "Ahri")["pick"] == 1 and row(worlds, "Lux")["pick"] == 1
    assert worlds.label(row(worlds, "Ahri"), "pick") == "50% (1/2세트)"


def test_meta_denominator_counts_team_games(conn):
    # 두 팀이 모두 포함되면 분모는 세트 수가 아니라 팀-세트 수다: LCK g1·g2 × 2팀 = 4
    allteams = meta_rates(conn, league="LCK", exclude_team="nobody")
    assert allteams.games == 4
    assert row(allteams, "Yone")["ban"] == 2                # B가 두 세트에서 밴 (A의 팀-세트에는 상대 밴으로만 잡힘)
    assert row(allteams, "Yone")["banned_against"] == 2


def test_split3_scope_filters_tournaments(conn):
    add_split3_game(conn)
    s3 = tournament_ids(conn, "LCK", "%Split 3%")
    assert s3 == ["S"]
    assert draft_rates(conn, league="LCK", team_id="A").games == 3
    assert draft_rates(conn, league="LCK", team_id="A", tournament_ids=s3).games == 1
    assert patch_counts(conn, league="LCK", team_id="A", tournament_ids=s3) == [("16.15", 1)]
    assert patch_counts(conn, league="LCK", team_id="A") == [("16.15", 1), ("미상", 2)]
    upsert(conn, "game", {"game_id": "g1", "series_id": "s1", "seq": 1, "finished": 1, "patch": "16.6"}, ("game_id",))
    upsert(conn, "game", {"game_id": "g2", "series_id": "s1", "seq": 2, "finished": 1, "patch": "16.10"}, ("game_id",))
    assert patch_counts(conn, league="LCK", team_id="A") == [("16.6", 1), ("16.10", 1), ("16.15", 1)]


def test_pick_priority_uses_draft_order(conn):
    add_split3_game(conn)
    pr = pick_priority(conn, league="LCK", team_id="A", tournament_ids=["S"])
    assert pr["Ahri"] == {"picks": 1, "avg_pick_no": 1.0, "phase1": 1}   # 전체 7번째 = A의 1픽
    assert pr["Jinx"]["avg_pick_no"] == 2.0 and pr["Kaisa"]["avg_pick_no"] == 3.0
    assert pr["Rumble"] == {"picks": 1, "avg_pick_no": 4.0, "phase1": 0}  # 2페이즈
    assert pr["Braum"]["avg_pick_no"] == 5.0
    assert set(pr) == {"Ahri", "Jinx", "Kaisa", "Rumble", "Braum"}       # 상대 픽은 들어가지 않는다
    red = pick_priority(conn, league="LCK", team_id="B", tournament_ids=["S"])
    assert red["Lux"]["avg_pick_no"] == 1.0 and red["Gnar"]["phase1"] == 1 and red["Leona"]["phase1"] == 0


def test_carryover_with_split3_scope(conn):
    add_split3_game(conn)
    res = carryover(conn, "A", top_n=10, base_tournament_ids=["S"])
    assert res["base_games"] == 1
    assert res["kept"] == ["Ahri", "Rumble"]
    assert res["new"] == ["Lux"]


def test_carryover_includes_ties_at_cutoff(conn):
    # LCK 픽: Ahri 2, Jinx 1, Kaisa 1 → 상위 2개를 요청해도 동률인 Jinx·Kaisa가 모두 들어간다
    res = carryover(conn, "A", top_n=2)
    assert res["kept"] == ["Ahri"] and res["dropped"] == ["Jinx", "Kaisa"]
    assert carryover(conn, "A", top_n=1)["dropped"] == []
