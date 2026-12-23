"""SQLite 스키마와 저장 함수.

모든 테이블은 자연키(PK/UNIQUE)를 가지며 upsert로 저장하므로
같은 시리즈를 여러 번 저장해도 행 수가 늘지 않습니다.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "drafts.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS raw_series (
    series_id      TEXT PRIMARY KEY,
    fetched_at     TEXT NOT NULL,
    payload_sha256 TEXT NOT NULL,
    payload        TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tournament (
    tournament_id TEXT PRIMARY KEY,
    name          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS series (
    series_id      TEXT PRIMARY KEY,
    tournament_id  TEXT NOT NULL REFERENCES tournament(tournament_id),
    stage          TEXT,
    format         TEXT,
    scheduled_at   TEXT,
    started_at     TEXT,
    finished       INTEGER
);
CREATE TABLE IF NOT EXISTS series_team (
    series_id TEXT NOT NULL REFERENCES series(series_id),
    team_id   TEXT NOT NULL,
    name      TEXT,
    score     INTEGER,
    won       INTEGER,
    PRIMARY KEY (series_id, team_id)
);
CREATE TABLE IF NOT EXISTS game (
    game_id     TEXT PRIMARY KEY,
    series_id   TEXT NOT NULL REFERENCES series(series_id),
    seq         INTEGER NOT NULL,
    patch       TEXT,
    started_at  TEXT,
    duration_s  REAL,
    finished    INTEGER,
    UNIQUE (series_id, seq)
);
CREATE TABLE IF NOT EXISTS game_team (
    game_id    TEXT NOT NULL REFERENCES game(game_id),
    team_id    TEXT NOT NULL,
    name       TEXT,
    side       TEXT,
    won        INTEGER,
    kills      INTEGER,
    deaths     INTEGER,
    net_worth  INTEGER,
    structures INTEGER,
    PRIMARY KEY (game_id, team_id)
);
CREATE TABLE IF NOT EXISTS game_team_objective (
    game_id  TEXT NOT NULL,
    team_id  TEXT NOT NULL,
    type     TEXT NOT NULL,
    count    INTEGER,
    PRIMARY KEY (game_id, team_id, type)
);
CREATE TABLE IF NOT EXISTS game_player (
    game_id   TEXT NOT NULL REFERENCES game(game_id),
    player_id TEXT NOT NULL,
    team_id   TEXT NOT NULL,
    slot      INTEGER,
    name      TEXT,
    champion  TEXT,
    kills     INTEGER,
    deaths    INTEGER,
    assists   INTEGER,
    net_worth INTEGER,
    PRIMARY KEY (game_id, player_id)
);
-- 세트가 끝났을 때 갖고 있던 아이템 (GRID). 구매 순서나 판 아이템은 알 수 없다.
CREATE TABLE IF NOT EXISTS game_player_item (
    game_id   TEXT NOT NULL REFERENCES game(game_id),
    player_id TEXT NOT NULL,
    seq       INTEGER NOT NULL,
    name      TEXT,
    quantity  INTEGER,
    PRIMARY KEY (game_id, player_id, seq)
);
CREATE TABLE IF NOT EXISTS draft_action (
    game_id  TEXT NOT NULL REFERENCES game(game_id),
    seq      INTEGER NOT NULL,
    type     TEXT,
    team_id  TEXT,
    champion TEXT,
    PRIMARY KEY (game_id, seq)
);
-- 룬과 챔피언에게 준 피해량(damage)은 GRID에 없어 Leaguepedia에서 따로 가져온다 (src/runes.py). 출처를 섞지 않도록 표를 나눈다.
CREATE TABLE IF NOT EXISTS player_rune (
    game_id        TEXT NOT NULL REFERENCES game(game_id),
    champion       TEXT NOT NULL,
    keystone       TEXT,
    primary_tree   TEXT,
    secondary_tree TEXT,
    runes          TEXT,
    damage         INTEGER,
    source_game    TEXT,
    PRIMARY KEY (game_id, champion)
);
CREATE TABLE IF NOT EXISTS validation_issue (
    series_id   TEXT NOT NULL,
    game_seq    INTEGER NOT NULL DEFAULT 0,
    field       TEXT NOT NULL,
    issue       TEXT NOT NULL,
    detail      TEXT,
    detected_at TEXT NOT NULL,
    PRIMARY KEY (series_id, game_seq, field, issue)
);
"""

# 집계용 뷰. 정의가 바뀔 수 있으므로 연결할 때마다 다시 만든다 (D-004).
# 대회 구분: 이름이 "LCK Cup"을 포함하면 LCK Cup, "LCK"로 시작하면 LCK(정규 시즌), "Worlds"로 시작하면 Worlds.
# 지역 구분: GRID 팀 정보에는 지역 필드가 없다. 수집한 LCK·LCK Cup 대회에 나온 팀을 LCK 팀으로 본다.
VIEWS = """
DROP VIEW IF EXISTS v_team_draft;
DROP VIEW IF EXISTS v_team_game;
DROP VIEW IF EXISTS v_lck_team;
DROP VIEW IF EXISTS v_tournament;

CREATE VIEW v_tournament AS
SELECT tournament_id, name,
       CASE WHEN name LIKE '%LCK Cup%' THEN 'LCK Cup'
            WHEN name LIKE 'LCK%'      THEN 'LCK'
            WHEN name LIKE 'Worlds%'   THEN 'Worlds'
            ELSE 'other' END AS league
FROM tournament;

CREATE VIEW v_lck_team AS
SELECT DISTINCT st.team_id
FROM series_team st
JOIN series s USING (series_id)
JOIN v_tournament t USING (tournament_id)
WHERE t.league IN ('LCK', 'LCK Cup');

-- 끝난 세트에서 팀마다 한 줄: 집계의 분모.
CREATE VIEW v_team_game AS
SELECT g.game_id, s.series_id, t.tournament_id, t.name AS tournament, t.league, s.stage,
       s.format, g.seq AS game_seq, g.patch,
       gt.team_id, gt.name AS team, gt.side, gt.won,
       ot.team_id AS opp_id, ot.name AS opp,
       CASE WHEN ot.team_id IN (SELECT team_id FROM v_lck_team) THEN 'LCK' ELSE '타 지역' END AS opp_region
FROM game g
JOIN series s USING (series_id)
JOIN v_tournament t USING (tournament_id)
JOIN game_team gt ON gt.game_id = g.game_id
JOIN game_team ot ON ot.game_id = g.game_id AND ot.team_id <> gt.team_id
WHERE g.finished = 1;

-- 분자: 팀이 고른 챔피언(pick), 팀이 밴한 챔피언(ban), 상대가 이 팀을 상대로 밴한 챔피언(banned_against).
CREATE VIEW v_team_draft AS
SELECT tg.*, 'pick' AS kind, d.champion, d.seq AS draft_seq
FROM v_team_game tg JOIN draft_action d ON d.game_id = tg.game_id AND d.team_id = tg.team_id AND d.type = 'pick'
UNION ALL
SELECT tg.*, 'ban', d.champion, d.seq
FROM v_team_game tg JOIN draft_action d ON d.game_id = tg.game_id AND d.team_id = tg.team_id AND d.type = 'ban'
UNION ALL
SELECT tg.*, 'banned_against', d.champion, d.seq
FROM v_team_game tg JOIN draft_action d ON d.game_id = tg.game_id AND d.team_id = tg.opp_id AND d.type = 'ban';
"""


def connect(path: str | os.PathLike | None = None) -> sqlite3.Connection:
    path = Path(path or os.environ.get("DB_PATH") or DEFAULT_DB)
    if not path.is_absolute():
        path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    _migrate(conn)
    conn.executescript(VIEWS)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """기존 DB에 새 컬럼을 추가합니다 (이미 있으면 건너뜀)."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(series)")}
    if "stage" not in cols:
        conn.execute("ALTER TABLE series ADD COLUMN stage TEXT")
        conn.commit()
    if "damage" not in {r[1] for r in conn.execute("PRAGMA table_info(player_rune)")}:
        conn.execute("ALTER TABLE player_rune ADD COLUMN damage INTEGER")
        conn.commit()


def upsert(conn: sqlite3.Connection, table: str, row: dict, keys: tuple[str, ...]) -> None:
    cols = list(row)
    updates = [c for c in cols if c not in keys]
    sql = (
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
        f"ON CONFLICT ({', '.join(keys)}) "
        + (f"DO UPDATE SET {', '.join(f'{c}=excluded.{c}' for c in updates)}" if updates else "DO NOTHING")
    )
    conn.execute(sql, [row[c] for c in cols])
