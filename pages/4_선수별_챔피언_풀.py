"""선수별 챔피언 풀 화면 (LOL-12): LCK에서 쓰던 챔피언을 월즈에서도 썼을까?"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.aggregate import tournament_ids
from src.app_data import open_db
from src.players import compare_pool, missing_champion_rows, roster
from src.ui import apply_style

st.set_page_config(page_title="선수별 챔피언 풀", layout="wide")
apply_style()

CONN, IS_SAMPLE = open_db()


def cell(n: int, d: int) -> str:
    return f"{n / d:.0%} ({n}/{d})" if n else "-"


def window_text(w: dict | None) -> str:
    return f"평균 {w['mean']:.1f}개 ({w['min']}~{w['max']})" if w else "-"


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
players = roster(CONN, "Worlds", team_id)
player_names = [p["name"] for p in players]
player = st.sidebar.selectbox("선수 (월즈 출전)", player_names,
                              index=player_names.index("Faker") if "Faker" in player_names else 0)
scope = st.sidebar.radio("LCK 범위", ["Split 2 + Split 3", "Split 3만 (월즈와 가까운 패치)"])
lck_ids = tournament_ids(CONN, "LCK", "%Split 3%") if scope.startswith("Split 3만") else None

pools = [compare_pool(CONN, team_id=team_id, player_id=p["player_id"], lck_tournament_ids=lck_ids) for p in players]

st.title(f"{team}: 선수별 챔피언 풀")
st.caption("분모는 선수가 챔피언을 고른 세트입니다. LCK와 월즈는 합산하지 않고, LCK Cup은 넣지 않았습니다. "
           f"명단에만 있고 챔피언이 비어 있어 뺀 교체 선수 기록: 이 팀 {missing_champion_rows(CONN, team_id)}건, "
           f"전체 팀 {missing_champion_rows(CONN)}건.")

st.subheader("팀 전체")
st.caption("월즈는 세트 수가 훨씬 적어서 챔피언 수를 LCK와 바로 비교하면 안 됩니다. "
           "**LCK 같은 세트 수**는 LCK 경기를 월즈 세트 수만큼 연속으로 잘라 셌을 때의 챔피언 수(최소~최대)입니다. "
           "**기존 챔피언 세트**는 월즈 세트 중 LCK에서도 쓴 챔피언을 고른 세트입니다.")
st.dataframe(pd.DataFrame([{
    "선수": p["name"],
    "LCK 챔피언": f"{r['lck_pool']}개 / {r['lck_games']}세트",
    "월즈 챔피언": f"{r['worlds_pool']}개 / {r['worlds_games']}세트",
    "LCK 같은 세트 수": window_text(r["lck_window"]),
    "기존 챔피언 세트": f"{r['worlds_on_kept']}/{r['worlds_games']}",
    "월즈 신규": ", ".join(r["new"]) or "-",
} for p, r in zip(players, pools)]), hide_index=True, width="stretch")

r = pools[player_names.index(player)]
st.subheader(player)
for col, (label, value) in zip(st.columns(4), (
        ("LCK 챔피언", f"{r['lck_pool']}개"), ("월즈 챔피언", f"{r['worlds_pool']}개"),
        ("두 대회 모두", f"{len(r['kept'])}개"), ("월즈에서 새로", f"{len(r['new'])}개"))):
    col.metric(label, value)
st.caption(f"LCK를 월즈와 같은 {r['worlds_games']}세트씩 잘라 보면 {window_text(r['lck_window'])}입니다. "
           "월즈에는 Bo1이 섞여 있어 피어리스 제약이 LCK와 완전히 같지는 않습니다.")
if r["worlds_games"] < 10:
    st.warning(f"월즈가 {r['worlds_games']}세트뿐이라 한두 세트로 결과가 크게 바뀝니다.")


def status(x: dict) -> str:
    return "두 대회 모두" if x["lck"] and x["worlds"] else "월즈에서만" if x["worlds"] else "LCK에서만"


st.dataframe(pd.DataFrame([{
    "챔피언": x["champion"], "구분": status(x),
    "LCK": cell(x["lck"], r["lck_games"]), "월즈": cell(x["worlds"], r["worlds_games"]),
} for x in r["rows"]]), hide_index=True, width="stretch", height=35 * (len(r["rows"]) + 1) + 3)
