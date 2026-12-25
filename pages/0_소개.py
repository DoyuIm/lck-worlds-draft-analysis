"""첫 화면: 프로젝트의 질문, 답, 데이터 규모, 방법, 화면 안내."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.aggregate import carryover
from src.app_data import open_db
from src.ui import apply_style

REPO = "https://github.com/DoyuIm/lck-worlds-draft-analysis"

st.set_page_config(page_title="LCK·월즈 밴픽 비교 분석", layout="wide")
apply_style()

CONN, IS_SAMPLE = open_db()

st.title("LCK·월즈 밴픽 비교 분석")
st.markdown("LCK 팀이 리그에서 자주 고르던 챔피언을 같은 해 월즈에서도 골랐는지, 실제 횟수와 함께 비교합니다. "
            f"비상업적 개인 데이터 포트폴리오입니다. [GitHub 저장소]({REPO})")

# ---------------------------------------------------------------- 질문과 답
teams = CONN.execute(
    """SELECT DISTINCT team_id, team FROM v_team_game
       WHERE league = 'Worlds' AND team_id IN (SELECT team_id FROM v_lck_team) ORDER BY team""").fetchall()
if teams:
    team = next((t for t in teams if t["team"] == "T1"), teams[0])
    co = carryover(CONN, team["team_id"], 10)
    top = len(co["kept"]) + len(co["dropped"])
    st.subheader(f"{team['team']}: LCK에서 자주 고르던 챔피언을 월즈에서도 골랐을까?")
    c1, c2, c3 = st.columns(3)
    c1.metric("월즈에서도 고른 챔피언", f"{len(co['kept'])} / {top}개",
              help="LCK에서 많이 고른 상위 10개 챔피언 기준. 10위와 횟수가 같은 챔피언은 모두 넣습니다.")
    c2.metric("LCK 집계 세트", co["base_games"], help="Split 2와 Split 3. LCK Cup은 형식이 달라 뺍니다.")
    c3.metric("월즈 집계 세트", co["target_games"])
    st.markdown(f"- **월즈에서 고르지 않은 챔피언:** {', '.join(co['dropped']) or '없음'}\n"
                f"- **월즈에서 새로 고른 챔피언:** {', '.join(co['new']) or '없음'}")
    st.caption(("가상 데이터로 계산한 예시라서 실제 팀의 결과가 아닙니다. " if IS_SAMPLE else "")
               + "월즈는 세트 수가 훨씬 적고 패치와 상대도 달라서, 차이가 모두 전략 변화라고 볼 수는 없습니다.")

# ---------------------------------------------------------------- 화면 안내
st.subheader("무엇을 볼 수 있나요?")
for col, (page, label, text) in zip((*st.columns(2), *st.columns(2)), (
        ("pages/2_LCK_vs_월즈_비교.py", "LCK vs 월즈 비교", "팀과 진영을 골라 두 대회의 픽률과 밴율을 나란히 봅니다."),
        ("pages/3_피어리스_효과.py", "피어리스 효과", "앞 세트에 나온 챔피언을 다시 못 쓰는 규칙이 픽에 준 영향을 봅니다."),
        ("pages/4_선수별_챔피언_풀.py", "선수별 챔피언 풀", "선수가 월즈에서도 쓰던 챔피언을 골랐는지 봅니다."),
        ("pages/1_경기_리뷰.py", "경기 리뷰", "세트별 점수판, 룬, 아이템, 밴픽 순서를 봅니다."))):
    with col.container(border=True):
        st.page_link(page, label=f"**{label}**")
        st.caption(text)

# ---------------------------------------------------------------- 데이터와 방법
st.subheader("데이터")
scale = pd.read_sql_query(
    """SELECT t.name AS 대회, COUNT(DISTINCT s.series_id) AS 시리즈, COUNT(DISTINCT g.game_id) AS 세트,
              COUNT(DISTINCT gt.team_id) AS 팀
       FROM tournament t JOIN series s USING (tournament_id)
       LEFT JOIN game g USING (series_id) LEFT JOIN game_team gt USING (game_id)
       GROUP BY t.tournament_id ORDER BY MIN(s.scheduled_at)""", CONN)
st.dataframe(scale, hide_index=True, width="stretch")
if IS_SAMPLE:
    st.caption("실제 경기 데이터는 공개 범위를 확인하는 중이라, 이 앱은 같은 구조의 가상 데이터를 씁니다.")
else:
    n = CONN.execute("SELECT COUNT(*) FROM validation_issue").fetchone()[0]
    st.caption(f"출처: Riot Games Open Access powered by GRID. 원본에서 빠졌거나 맞지 않는 항목 {n}건은 채우지 않고 기록했습니다.")

st.subheader("어떻게 만들었나요?")
st.markdown("""
1. **수집:** GRID 공식 경기 API에서 시리즈를 받아 SQLite에 저장합니다. 다시 받아도 중복되지 않습니다.
2. **검증:** 시리즈 스코어와 세트 승패를 대조하고, 빠진 값은 채우지 않고 기록합니다.
3. **집계:** 팀·진영별로 픽과 밴을 세고, 비율 옆에 항상 `8/20세트`처럼 횟수를 적습니다.
4. **비교:** LCK와 월즈는 합산하지 않고 나란히 보여 줍니다.
""")
st.caption("비공식 프로젝트이며 Riot Games가 만들거나 보증한 것이 아닙니다.")
