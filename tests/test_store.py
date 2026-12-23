"""가상 데이터로 중복 저장 방지와 검증 로그를 확인합니다."""

import copy
import json
from pathlib import Path

import pytest

from src.db import connect
from src.transform import parse_duration, store_series

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "series_fake.json").read_text())
TABLES = ["tournament", "series", "series_team", "game", "game_team", "game_team_objective",
          "game_player", "draft_action", "raw_series", "validation_issue"]


@pytest.fixture
def conn(tmp_path):
    return connect(tmp_path / "test.sqlite")


def counts(conn):
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}


def store(conn, state):
    return store_series(conn, FIXTURE["tournament"], FIXTURE["series"], state)


def test_storing_twice_does_not_add_rows(conn):
    store(conn, FIXTURE["state"])
    first = counts(conn)
    store(conn, FIXTURE["state"])
    assert counts(conn) == first
    assert first["game"] == 3 and first["draft_action"] == 60 and first["game_player"] == 30


def test_clean_series_has_no_issues(conn):
    assert store(conn, FIXTURE["state"])["issues"] == 0


def test_stored_score_matches_source(conn):
    store(conn, FIXTURE["state"])
    rows = dict(conn.execute("SELECT team_id, score FROM series_team").fetchall())
    assert rows == {"t1": 2, "t2": 1}
    wins = dict(conn.execute("SELECT team_id, COUNT(*) FROM game_team WHERE won=1 GROUP BY team_id").fetchall())
    assert wins == rows


def test_missing_values_are_logged_not_filled(conn):
    state = copy.deepcopy(FIXTURE["state"])
    state["games"][0]["titleVersion"] = None
    state["games"][1]["draftActions"].pop()
    state["teams"][0]["score"] = 3
    store(conn, state)
    assert conn.execute("SELECT patch FROM game WHERE seq=1").fetchone()[0] is None
    issues = {(r[0], r[1], r[2]) for r in conn.execute("SELECT game_seq, field, issue FROM validation_issue")}
    assert (1, "titleVersion", "missing") in issues
    assert (2, "draftActions", "unexpected_count") in issues
    assert (0, "score[Team Alpha]", "mismatch") in issues


def test_refetch_clears_resolved_issues(conn):
    bad = copy.deepcopy(FIXTURE["state"])
    bad["games"][0]["titleVersion"] = None
    store(conn, bad)
    assert counts(conn)["validation_issue"] == 1
    store(conn, FIXTURE["state"])
    assert counts(conn)["validation_issue"] == 0


def test_parse_duration():
    assert parse_duration("PT31M25.011S") == pytest.approx(1885.011)
    assert parse_duration("PT1H2M3S") == 3723
    assert parse_duration(None) is None


def test_stage_is_stored_from_series_meta(conn):
    meta = {**FIXTURE["series"], "tournament": {"id": "child", "name": "가상 대회 2026 (Playoffs)"}}
    store_series(conn, FIXTURE["tournament"], meta, FIXTURE["state"])
    assert conn.execute("SELECT stage FROM series").fetchone()[0] == "가상 대회 2026 (Playoffs)"


def test_migration_adds_stage_to_old_db(tmp_path):
    import sqlite3

    path = tmp_path / "old.sqlite"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE series (series_id TEXT PRIMARY KEY, tournament_id TEXT NOT NULL, format TEXT, "
                "scheduled_at TEXT, started_at TEXT, finished INTEGER)")
    old.execute("INSERT INTO series VALUES ('s1', 't1', NULL, NULL, NULL, 1)")
    old.commit()
    old.close()
    conn = connect(path)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(series)")}
    assert "stage" in cols
    assert conn.execute("SELECT COUNT(*) FROM series").fetchone()[0] == 1


def test_unfinished_series_is_logged_as_not_finished(conn):
    state = copy.deepcopy(FIXTURE["state"])
    state["finished"] = False
    state["games"][2]["finished"] = False
    state["teams"][0]["won"] = False
    summary = store(conn, state)
    issues = {(r[0], r[1]) for r in conn.execute("SELECT field, issue FROM validation_issue")}
    assert issues == {("finished", "series_not_finished")}
    assert summary["games"] == 2


def test_finished_series_without_majority_is_flagged(conn):
    # Bo3가 '종료'로 표시됐는데 1:1이고 3세트가 미종료인 경우 (실데이터 DK vs T1 2026-08-14와 같은 모양)
    state = copy.deepcopy(FIXTURE["state"])
    state["teams"][0]["score"], state["teams"][0]["won"] = 1, False
    state["games"][2]["finished"] = False
    state["format"] = "best-of-3"
    store(conn, state)
    issues = {(r[0], r[1], r[2]) for r in conn.execute("SELECT game_seq, field, issue FROM validation_issue")}
    assert (0, "score", "series_incomplete") in issues
    assert conn.execute("SELECT COUNT(*) FROM game").fetchone()[0] == 2   # 미종료 세트는 저장하지 않는다


def test_finished_series_with_majority_is_not_flagged(conn):
    store(conn, FIXTURE["state"])
    assert conn.execute("SELECT COUNT(*) FROM validation_issue WHERE issue='series_incomplete'").fetchone()[0] == 0


def test_items_are_replaced_on_recollect_and_kept_for_old_payloads(conn):
    state = copy.deepcopy(FIXTURE["state"])
    player = state["games"][0]["teams"][0]["players"][0]
    items = lambda: [tuple(r) for r in conn.execute("SELECT seq, name, quantity FROM game_player_item ORDER BY seq")]
    player["inventory"] = {"items": [{"name": "A", "quantity": 1}, {"name": "B", "quantity": 2}]}
    assert store(conn, state)["issues"] == 0
    assert items() == [(1, "A", 1), (2, "B", 2)]
    player["inventory"] = {"items": [{"name": "C", "quantity": 1}]}
    store(conn, state)
    assert items() == [(1, "C", 1)]
    store(conn, FIXTURE["state"])  # 아이템을 요청하지 않은 예전 원본
    assert items() == [(1, "C", 1)]
    player["inventory"] = None
    assert store(conn, state)["issues"] == 1
    assert items() == []
