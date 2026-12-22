"""가상 데이터로 소진 계산과 세트 번호별 분자·분모를 검증합니다 (LOL-11).

LCK  s1 (Bo3): g1 A=Ahri,Jinx  B=Lux   | g2 A=Vi    B=Zed | g3 A=Lux(재사용) B=Ornn
LCK  s2 (Bo3): g1 A=Vi         B=Ahri  | g2 A=Jinx  B=Lux
LCK  s3 (Bo1): g1 A=Ahri       B=Lux
"""

import pytest

from src.db import connect, upsert
from src.fearless import champion_rates, core_champions, game_number_summary, reuse_count

SERIES = {
    "s1": ("best-of-3", [(["Ahri", "Jinx"], ["Lux"]), (["Vi"], ["Zed"]), (["Lux"], ["Ornn"])]),
    "s2": ("best-of-3", [(["Vi"], ["Ahri"]), (["Jinx"], ["Lux"])]),
    "s3": ("best-of-1", [(["Ahri"], ["Lux"])]),
}


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "f.sqlite")
    upsert(c, "tournament", {"tournament_id": "L", "name": "LCK - Split 2 2026"}, ("tournament_id",))
    for sid, (fmt, games) in SERIES.items():
        upsert(c, "series", {"series_id": sid, "tournament_id": "L", "format": fmt}, ("series_id",))
        for seq, picks in enumerate(games, 1):
            gid = f"{sid}g{seq}"
            upsert(c, "game", {"game_id": gid, "series_id": sid, "seq": seq, "finished": 1}, ("game_id",))
            n = 0
            for team, side, champs in (("A", "blue", picks[0]), ("B", "red", picks[1])):
                upsert(c, "game_team", {"game_id": gid, "team_id": team, "name": team, "side": side},
                       ("game_id", "team_id"))
                for champ in champs:
                    n += 1
                    upsert(c, "draft_action", {"game_id": gid, "seq": n, "type": "pick", "team_id": team,
                                               "champion": champ}, ("game_id", "seq"))
    c.commit()
    return c


def row(rows, champ):
    return next(r for r in rows if r["champion"] == champ)


def test_available_excludes_games_after_either_team_picked(conn):
    rows = champion_rates(conn, league="LCK", team_id="A")
    # 전체 6세트. Ahri: s1 g2·g3(A가 g1에 픽), s2 g2(상대 B가 g1에 픽)에서 소진 → 3세트만 가능
    assert (row(rows, "Ahri")["picks"], row(rows, "Ahri")["games"], row(rows, "Ahri")["available"]) == (2, 6, 3)
    # Vi: s1 g3, s2 g2에서 소진 → 4세트 가능
    assert (row(rows, "Vi")["picks"], row(rows, "Vi")["available"]) == (2, 4)


def test_first_and_later_games_split(conn):
    jinx = row(champion_rates(conn, league="LCK", team_id="A"), "Jinx")
    assert (jinx["g1_picks"], jinx["g1_games"]) == (1, 3)
    assert (jinx["later_picks"], jinx["later_available"]) == (1, 1)   # s1 g2·g3은 소진, s2 g2만 가능


def test_multi_only_drops_best_of_1(conn):
    ahri = row(champion_rates(conn, league="LCK", team_id="A", multi_only=True), "Ahri")
    assert (ahri["picks"], ahri["games"], ahri["g1_games"]) == (1, 5, 2)


def test_game_number_summary(conn):
    # Bo1 제외 5세트. 주력은 Jinx·Vi
    res = game_number_summary(conn, league="LCK", team_id="A", core=["Jinx", "Vi"])
    assert [(r["seq"], r["games"]) for r in res] == [(1, 2), (2, 2), (3, 1)]
    assert [r["core_burned"] for r in res] == [0, 1.0, 2.0]
    assert [(r["core_picks"], r["picks"]) for r in res] == [(2, 3), (2, 2), (0, 1)]


def test_reuse_count_detects_opponent_pick(conn):
    assert reuse_count(conn, "LCK") == (1, 6)   # s1 g3에서 A가 B의 g1 픽 Lux를 다시 고름


def test_core_includes_ties_at_cutoff(conn):
    # 픽 수 Ahri 2, Jinx 2, Vi 2, Lux 1 → 상위 1개를 요청해도 동률 3개가 모두 들어간다
    rows = champion_rates(conn, league="LCK", team_id="A")
    assert core_champions(rows, 1) == ["Ahri", "Jinx", "Vi"]
    assert core_champions(rows, 10) == ["Ahri", "Jinx", "Vi", "Lux"]
