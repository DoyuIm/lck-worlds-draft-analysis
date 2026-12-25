"""공개 배포용 가상 데이터와 DB 선택 테스트."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src import app_data
from src.aggregate import carryover
from src.db import ROOT, connect
from src.fearless import reuse_count
from src.sample import TEAMS, fill_sample

# 첫 화면은 다른 화면으로 가는 링크가 있어 메뉴를 만드는 app.py로 연다.
PAGES = ["app.py", *sorted(str(p.relative_to(ROOT)) for p in (ROOT / "pages").glob("[1-9]*.py"))]


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "s.sqlite")
    fill_sample(c)
    yield c
    c.close()


def test_sample_is_consistent(conn):
    one = lambda sql: conn.execute(sql).fetchone()[0]
    # 세트마다 밴 10·픽 10, 챔피언 중복 없음, 선수 10명, 승자 1팀
    assert one("SELECT COUNT(*) FROM (SELECT game_id FROM draft_action GROUP BY game_id "
               "HAVING COUNT(*) <> 20 OR COUNT(DISTINCT champion) <> 20 OR SUM(type = 'pick') <> 10)") == 0
    assert one("SELECT COUNT(*) FROM (SELECT game_id FROM game_player GROUP BY game_id HAVING COUNT(*) <> 10)") == 0
    assert one("SELECT COUNT(*) FROM (SELECT game_id FROM game_team GROUP BY game_id HAVING SUM(won) <> 1)") == 0
    # 선수의 챔피언은 그 팀의 픽, 시리즈 스코어는 세트 승리 수와 같다
    assert one("SELECT COUNT(*) FROM game_player p WHERE NOT EXISTS (SELECT 1 FROM draft_action d WHERE "
               "d.game_id = p.game_id AND d.team_id = p.team_id AND d.type = 'pick' AND d.champion = p.champion)") == 0
    assert one("SELECT COUNT(*) FROM series_team st WHERE score <> (SELECT SUM(gt.won) FROM game_team gt "
               "JOIN game g USING (game_id) WHERE g.series_id = st.series_id AND gt.team_id = st.team_id)") == 0
    for league in ("LCK", "Worlds"):
        reused, later = reuse_count(conn, league)
        assert reused == 0 and later > 0


def test_sample_uses_only_fictional_names_and_is_repeatable(conn, tmp_path):
    names = {r[0] for r in conn.execute("SELECT name FROM game_team")}
    assert names == set(TEAMS.values()) and all(n.startswith("가상") for n in names)
    assert all(r[0].startswith("챔피언 ") for r in conn.execute("SELECT DISTINCT champion FROM draft_action"))
    again = connect(tmp_path / "again.sqlite")
    fill_sample(again)
    assert list(conn.iterdump()) == list(again.iterdump())
    again.close()


def test_real_db_is_used_only_when_it_has_data(conn, tmp_path, monkeypatch):
    monkeypatch.delenv("SAMPLE_DATA", raising=False)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "none.sqlite"))
    assert app_data.real_db() is None
    assert not (tmp_path / "none.sqlite").exists()
    connect(tmp_path / "empty.sqlite").close()
    monkeypatch.setenv("DB_PATH", str(tmp_path / "empty.sqlite"))
    assert app_data.real_db() is None
    monkeypatch.setenv("DB_PATH", str(tmp_path / "s.sqlite"))
    assert app_data.real_db() == Path(tmp_path / "s.sqlite")
    monkeypatch.setenv("SAMPLE_DATA", "1")
    assert app_data.real_db() is None


@pytest.mark.parametrize("page", PAGES)
def test_pages_run_on_sample_data(page, monkeypatch):
    monkeypatch.setenv("SAMPLE_DATA", "1")
    at = AppTest.from_file(str(ROOT / page), default_timeout=30).run()
    assert not at.exception
    assert "가상 데이터" in at.warning[0].value
    assert len(at.dataframe) > 0


def test_home_shows_the_answer_and_every_page(conn, monkeypatch):
    monkeypatch.setenv("SAMPLE_DATA", "1")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not at.exception
    team = conn.execute("SELECT team_id FROM v_team_game WHERE league = 'Worlds' AND team_id IN "
                        "(SELECT team_id FROM v_lck_team) ORDER BY team LIMIT 1").fetchone()[0]
    co = carryover(conn, team, 10)
    assert at.metric[0].value == f"{len(co['kept'])} / {len(co['kept']) + len(co['dropped'])}개"
    assert any("실제 팀의 결과가 아닙니다" in c.value for c in at.caption)
    # 메뉴와 화면 안내에 빠진 화면이 없다
    menu, home = (ROOT / "app.py").read_text(), (ROOT / "pages/0_소개.py").read_text()
    for page in PAGES[1:]:
        assert page in menu and page in home


def test_review_shows_scoreboard_for_every_player(monkeypatch):
    monkeypatch.setenv("SAMPLE_DATA", "1")
    at = AppTest.from_file(str(ROOT / "pages/1_경기_리뷰.py"), default_timeout=30).run()
    boards = [h.proto.body for h in at.get("html") if "class='panel'" in h.proto.body]
    assert len(boards) == len(at.dataframe[0].value)  # 세트마다 점수판 하나
    for board in boards:
        assert board.count("<th scope='row'") == 10
        assert board.count("class='pick'") == 10 and board.count("class='ban'") == 10
        assert board.count("class='items'") == 10 and "기록 없음" not in board
        assert board.count("class='slot") >= 40 and board.count("★ ") >= 1
