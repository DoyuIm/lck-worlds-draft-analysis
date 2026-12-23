"""피어리스 드래프트 효과 화면 (LOL-11): 세트 번호별 주력 챔피언 소진과 보정 픽률."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.aggregate import tournament_ids
from src.app_data import open_db
from src.fearless import champion_rates, core_champions, game_number_summary, reuse_count
from src.ui import apply_style

st.set_page_config(page_title="피어리스 효과", layout="wide")
apply_style()

CONN, IS_SAMPLE = open_db()
SMALL = 5  # 분모가 이보다 작으면 * 표시


def cell(n: int, d: int) -> str:
    return f"{n / d:.0%} ({n}/{d}){'*' if d < SMALL else ''}" if d else "-"


teams = pd.read_sql_query(
    """SELECT DISTINCT team_id, team FROM v_team_game
       WHERE league = 'Worlds' AND team_id IN (SELECT team_id FROM v_lck_team) ORDER BY team""", CONN)
if teams.empty:
    st.info("월즈에 나간 LCK 팀 데이터가 없습니다. LCK와 월즈를 먼저 수집하세요.")
    st.stop()

st.sidebar.header("조건")
names = list(teams["team"])
team = st.sidebar.selectbox("팀 (월즈 진출 LCK 팀)", names, index=names.index("T1") if "T1" in names else 0)
team_id = teams.loc[teams["team"] == team, "team_id"].iloc[0]
scope = st.sidebar.radio("LCK 범위", ["Split 2 + Split 3", "Split 3만 (월즈와 가까운 패치)"])
lck_ids = tournament_ids(CONN, "LCK", "%Split 3%") if scope.startswith("Split 3만") else None
top_n = st.sidebar.slider("표에 보일 챔피언 수", 5, 40, 15)

rates = {"LCK": champion_rates(CONN, league="LCK", team_id=team_id, tournament_ids=lck_ids),
         "Worlds": champion_rates(CONN, league="Worlds", team_id=team_id)}
core = core_champions(rates["LCK"], 10)

st.title(f"{team}: 피어리스 드래프트 효과")
st.caption("피어리스: 시리즈 앞 세트에서 어느 팀이든 고른 챔피언은 양 팀 모두 다시 고를 수 없습니다(소진). "
           "괄호는 (픽한 세트 / 분모), *는 분모가 5세트 미만입니다. LCK와 월즈는 합산하지 않습니다.")
checks = [f"{label} {n}/{d}픽" for label, (n, d) in
          (("LCK", reuse_count(CONN, "LCK")), ("월즈", reuse_count(CONN, "Worlds")))]
st.markdown(f"- **규칙 확인** 앞 세트에 나온 챔피언을 2세트 이후 다시 고른 횟수(전체 팀): {', '.join(checks)}")

st.subheader("세트가 지날수록 주력 챔피언이 얼마나 남을까?")
st.caption(f"주력 = LCK에서 많이 고른 상위 10개(동률 포함 {len(core)}개): {', '.join(core)}. Bo1 시리즈는 뺐습니다. "
           "뒤 세트는 접전 시리즈에만 있어 세트 수가 적습니다.")
for col, (label, league, ids) in zip(st.columns(2), (("LCK", "LCK", lck_ids), ("월즈", "Worlds", None))):
    col.markdown(f"**{label}**")
    col.dataframe(pd.DataFrame([{
        "세트": f"{r['seq']}세트{'*' if r['games'] < SMALL else ''}",
        "세트 수": r["games"],
        "시작 때 소진된 주력": f"{r['core_burned']:.1f} / {len(core)}개",
        "픽 중 주력 비중": f"{r['core_picks'] / r['picks']:.0%} ({r['core_picks']}/{r['picks']}픽)" if r["picks"] else "-",
    } for r in game_number_summary(CONN, league=league, team_id=team_id, core=core, tournament_ids=ids)]),
        hide_index=True, width="stretch")

st.subheader("보정 픽률")
st.caption("보정 픽률의 분모는 그 챔피언이 소진되지 않아 고를 수 있던 세트입니다(밴된 세트는 분모에 남습니다). "
           "1세트와 2세트 이후를 비교하면 먼저 꺼내는 챔피언과 뒤 세트에 쓰는 챔피언을 볼 수 있습니다. "
           "2세트 이후 분모도 소진되지 않은 세트만 셉니다.")
for tab, (label, league) in zip(st.tabs(["LCK", "월즈"]), (("LCK", "LCK"), ("월즈", "Worlds"))):
    rows = rates[league][:top_n]
    tab.dataframe(pd.DataFrame([{
        "챔피언": r["champion"],
        "단순 픽률": cell(r["picks"], r["games"]),
        "보정 픽률": cell(r["picks"], r["available"]),
        "1세트": cell(r["g1_picks"], r["g1_games"]),
        "2세트 이후": cell(r["later_picks"], r["later_available"]),
    } for r in rows]), hide_index=True, width="stretch", height=35 * (len(rows) + 1) + 3)
