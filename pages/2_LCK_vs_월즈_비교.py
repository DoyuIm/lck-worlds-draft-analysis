"""LCK vs 월즈 밴픽 비교 화면 (LOL-7).

팀·진영을 고르면 LCK와 월즈의 픽률·밴율을 대회별로 나란히 보여 줍니다.
두 대회는 합산하지 않고, 같은 대회 다른 팀 전체(메타 기준선)와 픽 순서를 함께 보여 줍니다.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.aggregate import carryover, draft_rates, meta_rates, patch_counts, pick_priority, tournament_ids
from src.app_data import open_db
from src.intervals import DESIGN_EFFECT, difference, is_clear, wilson
from src.ui import apply_style

st.set_page_config(page_title="LCK vs 월즈 밴픽 비교", layout="wide")
apply_style()

CONN, IS_SAMPLE = open_db()  # Streamlit 실행마다 새 연결 (스레드가 바뀔 수 있음)
SIDES = {"전체": None, "블루": "blue", "레드": "red"}
OPP = {"전체": None, "LCK 팀": "LCK", "타 지역 팀": "타 지역"}
SMALL = 5  # 세트 수가 이보다 적으면 경고


def rows_height(n: int) -> int:
    """표 안 스크롤 없이 n행이 모두 보이는 높이."""
    return 35 * (n + 1) + 3


def cell(n: int, d: int) -> str:
    return f"{n / d:.0%} ({n}/{d})" if d else "-"


def cell_ci(n: int, d: int, kind: str) -> str:
    """'31% (4/13) [13~58]': 비율, 횟수, 95% 구간."""
    ci = wilson(n, d, DESIGN_EFFECT[kind])
    return f"{cell(n, d)} [{ci[0] * 100:.0f}~{ci[1] * 100:.0f}]" if ci else "-"


def diff_cell(diff, clear: bool) -> str:
    if diff is None:
        return "-"
    d, lo, hi = (round(v * 100) for v in diff)
    return f"{d:+d}%p [{lo:+d}~{hi:+d}]" + (" ●" if clear else "")


def prio(p: dict | None) -> str:
    return f"{p['avg_pick_no']:.1f}번째 · 1페이즈 {p['phase1']}/{p['picks']}" if p else ""


# ---------------------------------------------------------------- 사이드바
teams = pd.read_sql_query(
    """SELECT DISTINCT w.team_id, w.team FROM v_team_game w
       WHERE w.league = 'Worlds' AND w.team_id IN (SELECT team_id FROM v_lck_team) ORDER BY w.team""",
    CONN,
)
if teams.empty:
    st.info("월즈에 나간 LCK 팀 데이터가 없습니다. LCK와 월즈를 먼저 수집하세요.")
    st.stop()

st.sidebar.header("비교 조건")
names = list(teams["team"])
team = st.sidebar.selectbox("팀 (월즈 진출 LCK 팀)", names, index=names.index("T1") if "T1" in names else 0)
team_id = teams.loc[teams["team"] == team, "team_id"].iloc[0]
side_label = st.sidebar.radio("진영", list(SIDES), horizontal=True)
side = SIDES[side_label]
scope = st.sidebar.radio("LCK 범위", ["Split 2 + Split 3", "Split 3만 (월즈와 가까운 패치)"])
lck_ids = tournament_ids(CONN, "LCK", "%Split 3%") if scope.startswith("Split 3만") else None
opp_label = st.sidebar.radio("월즈 상대", list(OPP), horizontal=True)
opp = OPP[opp_label]
top_n = st.sidebar.slider("표에 보일 챔피언 수", 5, 40, 15)
st.sidebar.caption("LCK Cup은 형식이 달라 비교에서 뺍니다. 경기 리뷰 화면에서는 볼 수 있습니다.")

# ---------------------------------------------------------------- 집계
lck = draft_rates(CONN, league="LCK", team_id=team_id, side=side, tournament_ids=lck_ids)
wld = draft_rates(CONN, league="Worlds", team_id=team_id, side=side, opp_region=opp)
lck_meta = meta_rates(CONN, league="LCK", exclude_team=team_id, side=side, tournament_ids=lck_ids)
wld_meta = meta_rates(CONN, league="Worlds", exclude_team=team_id, side=side)
lck_pr = pick_priority(CONN, league="LCK", team_id=team_id, side=side, tournament_ids=lck_ids)
wld_pr = pick_priority(CONN, league="Worlds", team_id=team_id, side=side, opp_region=opp)
co = carryover(CONN, team_id, 10, side=side, base_tournament_ids=lck_ids, opp_region=opp)

# ---------------------------------------------------------------- 헤더
st.title(f"{team}: LCK vs 월즈 밴픽 비교")
st.caption(f"진영 {side_label} · LCK {scope} · 월즈 상대 {opp_label}. "
           "비율 옆 괄호는 (해당 세트 수 / 집계 대상 세트 수)입니다. LCK와 월즈는 합산하지 않습니다.")

c1, c2, c3, c4 = st.columns(4)
c1.metric("LCK 집계 세트", lck.games)
c2.metric("월즈 집계 세트", wld.games)
c3.metric("LCK 기준선 팀-세트", lck_meta.games, help="같은 범위에서 이 팀을 뺀 모든 팀의 팀-세트 수")
c4.metric("월즈 기준선 팀-세트", wld_meta.games, help="월즈에서 이 팀을 뺀 모든 팀의 팀-세트 수 (상대 필터 미적용)")

for label, n in (("LCK", lck.games), ("월즈", wld.games)):
    if n < SMALL:
        st.warning(f"{label} 집계 세트가 {n}개뿐입니다. 비율보다 횟수를 보고 해석하세요.")

fmt_p = lambda rows: ", ".join(f"{p} {n}세트" for p, n in rows) or "-"
st.markdown(
    f"- **패치** LCK: {fmt_p(patch_counts(CONN, league='LCK', team_id=team_id, side=side, tournament_ids=lck_ids))} "
    f"/ 월즈: {fmt_p(patch_counts(CONN, league='Worlds', team_id=team_id, side=side, opp_region=opp))}\n"
    "- **드래프트 규칙** "
    + ("가상 데이터도 피어리스 규칙(시리즈 안에서 같은 챔피언 재선택 불가)을 따릅니다. " if IS_SAMPLE else
       "수집한 LCK·월즈 2026 모두 한 시리즈 안에서 같은 챔피언을 다시 고른 경우가 0건입니다 (피어리스로 보임). ")
    + "시리즈 뒤 세트일수록 주력 챔피언을 못 쓰므로 픽률이 낮게 나올 수 있습니다."
)

# ---------------------------------------------------------------- 유지·빠짐·신규
st.subheader("LCK 상위 10픽은 월즈에서도 골랐을까?")
n_top = len(co["kept"]) + len(co["dropped"])
if n_top > 10:
    st.caption(f"10위와 픽 횟수가 같은 챔피언을 모두 넣어 {n_top}개를 비교합니다.")
k1, k2, k3 = st.columns(3)
k1.markdown(f"**유지** ({len(co['kept'])})  \n" + (", ".join(co["kept"]) or "-"))
k2.markdown(f"**빠짐** ({len(co['dropped'])})  \n" + (", ".join(co["dropped"]) or "-"))
k3.markdown(f"**월즈에서 새로 고름** ({len(co['new'])})  \n" + (", ".join(co["new"]) or "-"))

# ---------------------------------------------------------------- 픽 표
def by_champ(res):
    return {r["champion"]: r for r in res.rows}


L, W, LM, WM = by_champ(lck), by_champ(wld), by_champ(lck_meta), by_champ(wld_meta)
z = {"pick": 0, "ban": 0, "banned_against": 0}

picked = sorted({c for c, r in L.items() if r["pick"]} | {c for c, r in W.items() if r["pick"]},
                key=lambda c: (-(L.get(c, z)["pick"] / max(lck.games, 1) + W.get(c, z)["pick"] / max(wld.games, 1)), c))
def gap(c: str, kind: str):
    """월즈 비율 - LCK 비율과 95% 구간."""
    return difference(W.get(c, z)[kind], wld.games, L.get(c, z)[kind], lck.games, DESIGN_EFFECT[kind])


def clear_champs(champs: list[str], kind: str) -> list[str]:
    """표에 안 보이는 챔피언까지 한꺼번에 비교해도 차이를 우연으로 보기 어려운 챔피언."""
    return [c for c in champs if is_clear(W.get(c, z)[kind], wld.games, L.get(c, z)[kind], lck.games,
                                          DESIGN_EFFECT[kind], compared=len(champs))]


def clear_note(champs: list[str], clear: list[str]) -> str:
    return (f"챔피언 {len(champs)}개 중 LCK와 월즈의 차이를 우연으로 보기 어려운 것(●)은 **{len(clear)}개**입니다"
            + (f": {', '.join(clear)}" if clear else "") + ".")


st.subheader("픽")
pick_clear = clear_champs(picked, "pick")
st.markdown(clear_note(picked, pick_clear))
st.caption("대괄호는 95% 구간입니다. 세트가 적을수록 넓어집니다. ● = 우연으로 보기 어려운 차이. "
           "챔피언을 한꺼번에 비교하는 만큼 95% 구간보다 엄격한 기준이지만, "
           "세트가 10개보다 적으면 우연히 붙을 가능성이 커집니다. ●가 없다고 두 대회가 같다는 뜻은 아닙니다. "
           "패치와 상대가 다른 영향은 구간에 들어 있지 않습니다.")
st.caption("기준선 = 같은 대회 다른 팀 전체의 팀-세트당 픽률. 팀 픽률이 기준선보다 크게 높으면 그 팀의 선택, "
           "비슷하면 메타 영향으로 읽을 수 있습니다. 픽 순서는 팀의 몇 번째 픽(1~5)인지의 평균입니다.")
st.dataframe(
    pd.DataFrame([{
        "챔피언": c,
        f"LCK {team}": cell_ci(L.get(c, z)["pick"], lck.games, "pick"),
        f"월즈 {team}": cell_ci(W.get(c, z)["pick"], wld.games, "pick"),
        "월즈 - LCK": diff_cell(gap(c, "pick"), c in pick_clear),
        "LCK 기준선": cell(LM.get(c, z)["pick"], lck_meta.games),
        "LCK 픽 순서": prio(lck_pr.get(c)),
        "월즈 기준선": cell(WM.get(c, z)["pick"], wld_meta.games),
        "월즈 픽 순서": prio(wld_pr.get(c)),
    } for c in picked[:top_n]]),
    hide_index=True, width="stretch", height=rows_height(min(top_n, len(picked))),
)

# ---------------------------------------------------------------- 밴 표
st.subheader("밴")
st.caption("같은 시리즈에서는 같은 밴이 되풀이되는 경향이 있어, 밴의 구간은 픽보다 넓게 잡았습니다.")
for tab, kind in zip(st.tabs([f"{team}이(가) 한 밴", f"상대가 {team}을(를) 상대로 한 밴"]), ("ban", "banned_against")):
    champs = sorted({c for c, r in L.items() if r[kind]} | {c for c, r in W.items() if r[kind]},
                    key=lambda c: (-(L.get(c, z)[kind] / max(lck.games, 1) + W.get(c, z)[kind] / max(wld.games, 1)), c))
    clear = clear_champs(champs, kind)
    tab.markdown(clear_note(champs, clear))
    tab.dataframe(
        pd.DataFrame([{
            "챔피언": c,
            "LCK": cell_ci(L.get(c, z)[kind], lck.games, kind),
            "월즈": cell_ci(W.get(c, z)[kind], wld.games, kind),
            "월즈 - LCK": diff_cell(gap(c, kind), c in clear),
            "월즈 기준선": cell(WM.get(c, z)[kind], wld_meta.games),
        } for c in champs[:top_n]]),
        hide_index=True, width="stretch", height=rows_height(min(top_n, len(champs))),
    )
