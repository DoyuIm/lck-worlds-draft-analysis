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
CREATE TABLE IF NOT EXISTS draft_action (
    game_id  TEXT NOT NULL REFERENCES game(game_id),
    seq      INTEGER NOT NULL,
    type     TEXT,
    team_id  TEXT,
    champion TEXT,
    PRIMARY KEY (game_id, seq)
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
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """기존 DB에 새 컬럼을 추가합니다 (이미 있으면 건너뜀)."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(series)")}
    if "stage" not in cols:
        conn.execute("ALTER TABLE series ADD COLUMN stage TEXT")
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
