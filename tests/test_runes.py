"""룬 연결·저장·표시 테스트 (가상 값)."""

import pandas as pd
import pytest

from src.db import connect
from src.rune_names import KO, TREES
from src.runes import norm, store
from src.sample import fill_sample
from src.ui import _build, split_runes

PAGE = "Conqueror,Triumph,Legend: Alacrity,Cut Down,Magical Footwear,Cosmic Insight,Attack Speed,Adaptive Force,Health"


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "s.sqlite")
    fill_sample(c)
    c.execute("DELETE FROM player_rune")
    c.commit()
    yield c
    c.close()


@pytest.fixture(autouse=True)
def korean_champion_names(monkeypatch):
    # norm은 영문 표기용이라 가상 챔피언(한글)은 그대로 비교한다
    monkeypatch.setattr("src.runes.norm", lambda name: name or "")


def source_rows(conn, gid, name="src-1", days=0):
    at = conn.execute("SELECT datetime(started_at, ?) FROM game WHERE game_id = ?", (f"{days} days", gid)).fetchone()[0]
    return [{"source_game": name, "at": at, "player": "p", "champion": c, "keystone": "Conqueror",
             "primary_tree": "Precision", "secondary_tree": "Inspiration", "runes": PAGE}
            for (c,) in conn.execute("SELECT champion FROM draft_action WHERE game_id = ? AND type = 'pick'", (gid,))]


def count(conn):
    return conn.execute("SELECT COUNT(*) FROM player_rune").fetchone()[0]


def test_store_links_only_the_same_game_and_is_repeatable(conn):
    rows = source_rows(conn, "sample-001-g1")
    for _ in range(2):
        r = store(conn, rows)
        assert (r["matched"], r["rows"], count(conn)) == (1, 10, 10)
    assert {g for (g,) in conn.execute("SELECT game_id FROM player_rune")} == {"sample-001-g1"}


def test_store_skips_uncertain_games(conn):
    gid = "sample-001-g1"
    assert store(conn, source_rows(conn, gid, days=5))["matched"] == 0  # 날짜가 멀다
    changed = source_rows(conn, gid)
    changed[0]["champion"] = "다른 챔피언"
    assert store(conn, changed)["matched"] == 0  # 픽이 하나 다르다
    assert store(conn, source_rows(conn, gid) + source_rows(conn, gid, "src-2"))["matched"] == 0  # 후보가 둘
    assert count(conn) == 0


def test_store_leaves_out_players_without_runes(conn):
    rows = source_rows(conn, "sample-001-g1")
    rows[0]["runes"] = None
    r = store(conn, rows)
    assert (r["rows"], r["no_runes"]) == (9, 1)


def test_store_keeps_damage_and_leaves_missing_damage_empty(conn):
    rows = source_rows(conn, "sample-001-g1")
    rows[0]["damage"], rows[1]["damage"], rows[2]["damage"] = "12345", "", "0"
    assert store(conn, rows)["damage"] == 2
    got = dict(conn.execute("SELECT champion, damage FROM player_rune").fetchall())
    assert [got[rows[i]["champion"]] for i in range(4)] == [12345, None, 0, None]


def test_norm_ignores_spelling_differences():
    assert norm("Kai'Sa") == norm("KaiSa") and norm("Dr. Mundo") == norm("Dr Mundo")
    assert norm("Nunu & Willump") == norm("Nunu")


def test_sample_runes_are_valid(tmp_path):
    c = connect(tmp_path / "r.sqlite")
    fill_sample(c)
    rows = c.execute("SELECT * FROM player_rune").fetchall()
    assert len(rows) == c.execute("SELECT COUNT(*) FROM game_player").fetchone()[0]
    for r in rows:
        parts = split_runes(r["runes"])
        assert r["keystone"] == parts["main"][0] and r["primary_tree"] != r["secondary_tree"]
        assert all(n in slot for n, slot in zip(parts["main"], TREES[r["primary_tree"]]))
        assert all(n in KO for names in parts.values() for n in names)
    c.close()


def test_rune_panel_shows_champion_and_marks_missing():
    team = pd.DataFrame([{"team_id": "a", "name": "팀", "side": "blue"}]).itertuples().__next__()
    players = pd.DataFrame({"champion": ["<b>가</b>", "나", "다", None], "name": ["선수1", "선수2", "선수3", "교체"],
                            "player_id": ["1", "2", "3", "4"]})
    runes = pd.DataFrame([
        {"champion": "<b>가</b>", "keystone": "Conqueror", "primary_tree": "Precision", "secondary_tree": "Inspiration", "runes": PAGE},
        {"champion": "나", "keystone": "<i>새 룬</i>", "primary_tree": "Precision", "secondary_tree": "Sorcery", "runes": "A,B"},
    ])
    items = pd.DataFrame([("1", "Trinity Force", 1), ("1", "Control Ward", 2), ("1", "Oracle Lens", 1),
                          ("1", "Top Lane Quest Reward", 1), ("2", "<i>새 아이템</i>", 1)],
                         columns=["player_id", "name", "quantity"])
    html = _build(team, players, {r.champion: r for r in runes.itertuples()}, items)
    assert "삼위일체</span>" in html and "제어 와드 ×2" in html and "예언자의 렌즈</span>" in html
    assert "Quest" not in html and "&lt;i&gt;새 아이템" in html and html.count("아이템 기록 없음") == 1
    assert "&lt;b&gt;가" in html and "<b>가" not in html
    assert "정복자" in html and "승전보" in html and "마법의 신발" in html and "공격 속도" in html
    assert "&lt;i&gt;새 룬" in html and "세부 룬 기록이 완전하지 않음" in html
    assert html.count("룬 기록 없음") == 1 and "교체" not in html
