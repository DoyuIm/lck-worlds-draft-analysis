"""Streamlit 화면이 쓸 DB를 고른다.

수집한 DB가 있으면 그것을, 없으면(공개 배포, 처음 받은 저장소) 가상 데이터를 쓴다.
SAMPLE_DATA=1이면 수집한 DB가 있어도 가상 데이터를 쓴다.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path

import streamlit as st

from .db import DEFAULT_DB, ROOT, connect
from .sample import fill_sample


def real_db() -> Path | None:
    """수집한 데이터가 들어 있는 DB 경로. 없거나 비어 있으면 None (파일을 새로 만들지 않는다)."""
    if os.environ.get("SAMPLE_DATA") == "1":
        return None
    path = Path(os.environ.get("DB_PATH") or DEFAULT_DB)
    path = path if path.is_absolute() else ROOT / path
    if not path.is_file():
        return None
    conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    try:
        return path if conn.execute("SELECT 1 FROM series LIMIT 1").fetchone() else None
    except sqlite3.OperationalError:  # 테이블이 없는 파일
        return None
    finally:
        conn.close()


@st.cache_resource(show_spinner="가상 데이터를 만드는 중…")
def _sample_path() -> str:
    path = Path(tempfile.mkdtemp(prefix="lck-sample-")) / "sample.sqlite"
    conn = connect(path)
    try:
        fill_sample(conn)
    finally:
        conn.close()
    return str(path)


def open_db() -> tuple[sqlite3.Connection, bool]:
    """(연결, 가상 데이터 여부). 가상 데이터면 화면 위에 안내를 띄운다."""
    path = real_db()
    if path:
        return connect(path), False
    st.warning("**가상 데이터**로 만든 데모입니다. 팀, 선수, 챔피언, 경기 결과가 모두 가상이며 실제 경기와 관계없습니다.")
    # 여러 방문자가 동시에 열어도 잠기지 않도록 읽기 전용으로 연다.
    conn = sqlite3.connect(f"{Path(_sample_path()).as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn, True
