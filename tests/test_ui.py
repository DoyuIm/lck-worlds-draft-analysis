"""점수판 계산과 HTML 테스트 (가상 값)."""

from types import SimpleNamespace

import pandas as pd
import pytest

from src.ui import gold_per_min, kda_ratio, scoreboard_html, series_html, total

NAN = float("nan")


@pytest.mark.parametrize("kda, expected", [
    ((11, 8, 20), "3.9"), ((3, 0, 2), "Perfect"), ((0, 0, 0), "-"), ((0, 4, 0), "0.0"),
    ((None, 1, 2), "-"), ((1, NAN, 2), "-"),
])
def test_kda_ratio(kda, expected):
    assert kda_ratio(*kda) == expected


@pytest.mark.parametrize("gold, seconds, expected", [
    (15000, 1800, "500"), (45000, 1800, "1,500"), (15000, None, "-"), (15000, 0, "-"), (NAN, 1800, "-"),
])
def test_gold_per_min(gold, seconds, expected):
    assert gold_per_min(gold, seconds) == expected


def test_total_does_not_hide_missing_values():
    assert total([1, 2]) == 3
    assert total([1, None]) is None and total([]) is None


def board(objectives=()):
    teams = pd.DataFrame([{"team_id": "a", "name": "<b>팀</b>", "side": "blue", "won": 1, "kills": 3,
                           "deaths": None, "net_worth": None}])
    players = pd.DataFrame([
        {"player_id": "1", "team_id": "a", "slot": 1, "name": "<i>선수</i>", "champion": "<u>챔피언</u>", "kills": 3, "deaths": 0,
         "assists": 2, "net_worth": 9000},
        {"player_id": "2", "team_id": "a", "slot": 2, "name": "교체", "champion": None, "kills": None, "deaths": None,
         "assists": None, "net_worth": None},
    ])
    drafts = pd.DataFrame([{"seq": 1, "type": "ban", "team_id": "a", "champion": "<u>밴</u>"},
                           {"seq": 7, "type": "pick", "team_id": "a", "champion": "<u>챔피언</u>"}])
    game = SimpleNamespace(seq=1, patch=None, duration_s=None)
    return scoreboard_html(game, teams, players, pd.DataFrame(objectives, columns=["team_id", "type", "count"]), drafts,
                           pd.DataFrame(columns=["champion"]), pd.DataFrame(columns=["player_id", "name", "quantity"]))


def test_scoreboard_escapes_db_strings():
    html = board() + series_html({"name": "<b>팀</b>", "score": 1, "won": 1}, {"name": None, "score": None, "won": 0})
    assert not any(tag in html for tag in ("<b>팀", "<i>선수", "<u>"))
    assert "&lt;b&gt;팀&lt;/b&gt; 승리" in html and "1 : -" in html


def test_scoreboard_marks_missing_values():
    html = board()
    assert "- / - / -<div class='sub'>KDA -" in html
    assert "패치 - · 경기 시간 -" in html
    assert "3 / - / -" in html  # 팀 합계: 어시스트가 하나라도 빠지면 합계도 "-"
    assert "포탑</span><b>-</b>" in html  # 오브젝트 기록이 아예 없음


def test_scoreboard_counts_objectives():
    html = board([("a", "slayDragon", 3), ("a", "slayElderDragon", 1), ("a", "slayOceanDrake", 2)])
    assert "드래곤</span><b>2</b> <span class='sub'>(바다, 바다, 장로)" in html
    assert "바론</span><b>0</b>" in html
