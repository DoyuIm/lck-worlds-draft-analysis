"""경기 리뷰 화면: 시리즈를 고르면 세트별 진영·승패·밴픽·팀 지표·선수 기록을 보여줍니다.

실행:  streamlit run app.py
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.app_data import open_db

st.set_page_config(page_title="LCK·월즈 경기 리뷰", layout="wide")

# 표준 토너먼트 드래프트 순서 (1~20)
PHASES = {**{i: "밴 1페이즈" for i in range(1, 7)}, **{i: "픽 1페이즈" for i in range(7, 13)},
          **{i: "밴 2페이즈" for i in range(13, 17)}, **{i: "픽 2페이즈" for i in range(17, 21)}}
SIDE_KO = {"blue": "블루", "red": "레드"}
DRAKES = {"slayInfernalDrake": "화염", "slayMountainDrake": "대지", "slayOceanDrake": "바다",
          "slayCloudDrake": "바람", "slayHextechDrake": "마법공학", "slayChemtechDrake": "화학공학"}


# Streamlit은 실행마다 스레드가 바뀔 수 있어 SQLite 연결을 실행 단위로 새로 엽니다.
CONN, IS_SAMPLE = open_db()


def q(sql: str, *params) -> pd.DataFrame:
    return pd.read_sql_query(sql, CONN, params=params)


def fmt_duration(sec) -> str:
    if sec is None or pd.isna(sec):
        return "-"
    return f"{int(sec // 60)}:{int(sec % 60):02d}"


# ---------------------------------------------------------------- 사이드바
tournaments = q("SELECT tournament_id, name FROM tournament ORDER BY name")
if tournaments.empty:
    st.info("저장된 데이터가 없습니다. 먼저 `python -m src.collect --tournament <id>` 로 수집하세요.")
    st.stop()

st.sidebar.header("경기 선택")
t_name = st.sidebar.selectbox("대회", tournaments["name"])
t_id = tournaments.loc[tournaments["name"] == t_name, "tournament_id"].iloc[0]

series = q(
    """
    SELECT s.series_id, COALESCE(s.started_at, s.scheduled_at) AS at,
           GROUP_CONCAT(st.name || ' ' || COALESCE(st.score, '?'), ' : ') AS line,
           GROUP_CONCAT(st.name, '|') AS teams
    FROM series s JOIN series_team st USING (series_id)
    WHERE s.tournament_id = ?
    GROUP BY s.series_id ORDER BY at
    """,
    t_id,
)
all_teams = sorted({n for ts in series["teams"].dropna() for n in ts.split("|")})
team = st.sidebar.selectbox("팀 (선택)", ["전체"] + all_teams)
if team != "전체":
    series = series[series["teams"].str.split("|").apply(lambda ts: team in ts)]
if series.empty:
    st.warning("조건에 맞는 시리즈가 없습니다.")
    st.stop()

labels = [f"{str(r.at)[:10]} · {r.line}" for r in series.itertuples()]
choice = st.sidebar.selectbox("시리즈", range(len(labels)), format_func=lambda i: labels[i])
sid = series.iloc[choice]["series_id"]
st.sidebar.caption(f"이 대회 저장 시리즈 {len(series)}개 (필터 적용)")

# ---------------------------------------------------------------- 시리즈 헤더
s_teams = q("SELECT team_id, name, score, won FROM series_team WHERE series_id = ? ORDER BY team_id", sid)
s_info = q("SELECT format, started_at, scheduled_at FROM series WHERE series_id = ?", sid).iloc[0]

st.caption(f"{t_name} · {str(s_info.started_at or s_info.scheduled_at)[:16].replace('T', ' ')} UTC · "
           f"{s_info.format or ''} · 시리즈 ID {sid}")
if len(s_teams) == 2:
    a, b = s_teams.iloc[0], s_teams.iloc[1]
    c1, c2, c3 = st.columns([2, 1, 2])
    c1.markdown(f"### {'🏆 ' if a.won else ''}{a['name']}")
    c2.markdown(f"<h2 style='text-align:center'>{a.score} : {b.score}</h2>", unsafe_allow_html=True)
    c3.markdown(f"<h3 style='text-align:right'>{b['name']}{' 🏆' if b.won else ''}</h3>", unsafe_allow_html=True)

issues = q("SELECT game_seq AS 세트, field AS 항목, issue AS 문제, detail AS 내용 FROM validation_issue "
           "WHERE series_id = ? ORDER BY game_seq", sid)
if IS_SAMPLE:
    st.caption("가상 데이터라서 원본 대조 결과가 없습니다.")
elif issues.empty:
    st.success("검증 통과: 시리즈 스코어·세트 승패·밴픽 수가 원본과 일치합니다.", icon="✅")
else:
    with st.expander(f"⚠️ 검증 이슈 {len(issues)}건 (값은 채우지 않고 기록만 함)", expanded=True):
        st.dataframe(issues, hide_index=True, width="stretch")

# ---------------------------------------------------------------- 세트 요약표
games = q("SELECT game_id, seq, patch, duration_s FROM game WHERE series_id = ? ORDER BY seq", sid)
if games.empty:
    st.warning("저장된 세트가 없습니다.")
    st.stop()

gteams = q(
    """SELECT gt.*, g.seq FROM game_team gt JOIN game g USING (game_id)
       WHERE g.series_id = ?""",
    sid,
)
summary = []
for g in games.itertuples():
    t = gteams[gteams.seq == g.seq]
    blue = t[t.side == "blue"]
    red = t[t.side == "red"]
    winner = t[t.won == 1]
    summary.append({
        "세트": g.seq,
        "패치": g.patch or "-",
        "시간": fmt_duration(g.duration_s),
        "블루": blue.name.iloc[0] if len(blue) else "-",
        "레드": red.name.iloc[0] if len(red) else "-",
        "승리": (f"{winner.name.iloc[0]} ({SIDE_KO.get(winner.side.iloc[0], '?')})" if len(winner) else "-"),
        "킬 (블루:레드)": f"{blue.kills.iloc[0] if len(blue) else '?'} : {red.kills.iloc[0] if len(red) else '?'}",
    })
st.subheader("세트별 결과")
st.dataframe(pd.DataFrame(summary), hide_index=True, width="stretch")

# ---------------------------------------------------------------- 세트 상세
st.subheader("세트 상세")
tabs = st.tabs([f"세트 {g.seq}" for g in games.itertuples()])

for tab, g in zip(tabs, games.itertuples()):
    with tab:
        t = gteams[gteams.seq == g.seq].copy()
        t["order"] = t.side.map({"blue": 0, "red": 1}).fillna(2)
        t = t.sort_values("order")
        obj = q("SELECT team_id, type, count FROM game_team_objective WHERE game_id = ?", g.game_id)
        drafts = q("SELECT seq, type, team_id, champion FROM draft_action WHERE game_id = ? ORDER BY seq",
                   g.game_id)
        players = q("SELECT team_id, slot, name, champion, kills, deaths, assists, net_worth "
                    "FROM game_player WHERE game_id = ? ORDER BY team_id, slot", g.game_id)

        def o(team_id, typ):
            v = obj[(obj.team_id == team_id) & (obj.type == typ)]["count"]
            return int(v.iloc[0]) if len(v) else 0

        st.caption(f"패치 {g.patch or '미확인'} · 경기 시간 {fmt_duration(g.duration_s)}")
        cols = st.columns(len(t))
        for col, tm in zip(cols, t.itertuples()):
            with col:
                side = SIDE_KO.get(tm.side, "진영 미확인")
                color = {"blue": "#3b82f6", "red": "#ef4444"}.get(tm.side, "#888")
                st.markdown(
                    f"<div style='border-left:6px solid {color};padding-left:10px'>"
                    f"<b style='font-size:1.2rem'>{tm.name}</b> · {side} "
                    f"{'<b>· 승리 🏆</b>' if tm.won == 1 else '· 패배'}</div>",
                    unsafe_allow_html=True,
                )
                drakes = [DRAKES[k] for k in DRAKES for _ in range(o(tm.team_id, k))]
                stats = [
                    ("킬", tm.kills), ("골드", f"{(tm.net_worth or 0) / 1000:.1f}k"),
                    ("포탑", o(tm.team_id, "destroyTower")), ("억제기", o(tm.team_id, "destroyFortifier")),
                    ("드래곤", o(tm.team_id, "slayDragon") - o(tm.team_id, "slayElderDragon")),
                    ("바론", o(tm.team_id, "slayBaron")), ("전령", o(tm.team_id, "slayRiftHerald")),
                    ("유충", o(tm.team_id, "slayVoidGrub")),
                ]
                cells = "".join(
                    f"<div><div style='font-size:.75rem;opacity:.7'>{k}</div>"
                    f"<div style='font-size:1.3rem;font-weight:600'>{v}</div></div>" for k, v in stats
                )
                st.markdown(
                    f"<div style='display:grid;grid-template-columns:repeat(4,minmax(0,1fr));"
                    f"gap:6px 10px;margin:8px 0'>{cells}</div>",
                    unsafe_allow_html=True,
                )
                if drakes or o(tm.team_id, "slayElderDragon"):
                    st.caption("드래곤: " + ", ".join(drakes + ["장로"] * o(tm.team_id, "slayElderDragon")))

                # 밴픽 보드
                mine = drafts[drafts.team_id == tm.team_id]
                bans1 = mine[(mine.type == "ban") & (mine.seq <= 6)].champion.tolist()
                bans2 = mine[(mine.type == "ban") & (mine.seq > 6)].champion.tolist()
                st.markdown(f"**밴** &nbsp; {' · '.join(bans1) or '-'} &nbsp;|&nbsp; {' · '.join(bans2) or '-'}")
                pl = players[players.team_id == tm.team_id]
                champ_to_player = dict(zip(pl.champion, pl.name))
                picks = mine[mine.type == "pick"]
                pick_rows = [{"픽 순서": int(p.seq), "챔피언": p.champion,
                              "선수": champ_to_player.get(p.champion, "-")} for p in picks.itertuples()]
                st.markdown("**픽**")
                st.dataframe(pd.DataFrame(pick_rows), hide_index=True, width="stretch")

                st.markdown("**선수 기록**")
                st.dataframe(
                    pd.DataFrame({
                        "선수": pl.name, "챔피언": pl.champion,
                        "K/D/A": [f"{r.kills}/{r.deaths}/{r.assists}" for r in pl.itertuples()],
                        "골드": pl.net_worth,
                    }),
                    hide_index=True, width="stretch",
                )

        with st.expander("밴픽 전체 순서"):
            name_of = dict(zip(t.team_id, t.name))
            side_of = dict(zip(t.team_id, t.side))
            st.dataframe(
                pd.DataFrame({
                    "순서": drafts.seq,
                    "페이즈": drafts.seq.map(PHASES),
                    "진영": drafts.team_id.map(side_of).map(SIDE_KO),
                    "팀": drafts.team_id.map(name_of),
                    "행동": drafts.type.map({"ban": "밴", "pick": "픽"}),
                    "챔피언": drafts.champion,
                }),
                hide_index=True, width="stretch", height=740,
            )

st.caption("가상 데이터 · 비상업적 학습·포트폴리오 용도" if IS_SAMPLE else
           "데이터: Riot Games Open Access powered by GRID · 비상업적 학습·포트폴리오 용도")
