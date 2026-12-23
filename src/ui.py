"""화면 공통 스타일과 경기 점수판 HTML.

색의 기본값은 .streamlit/config.toml 테마가 정하고, 여기에는 테마로 안 되는 것만 둔다.
DB에서 온 문자열은 모두 esc()를 거쳐 HTML에 넣는다. 빠진 값은 채우지 않고 "-"로 쓴다.
"""

from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from .item_names import ITEM_ICON, ITEM_KO, TRINKETS
from .rune_names import KO, RUNE_ICON, TREES

SIDE_KO = {"blue": "블루", "red": "레드"}
DRAKES = {"slayInfernalDrake": "화염", "slayMountainDrake": "대지", "slayOceanDrake": "바다",
          "slayCloudDrake": "바람", "slayHextechDrake": "마법공학", "slayChemtechDrake": "화학공학"}

# 아이템·룬 그림은 저장소에 복사하지 않고 Riot의 공개 정적 데이터 서버에서 바로 불러온다.
CDN = "https://ddragon.leagueoflegends.com/cdn/"

CSS = """
<style>
/* Streamlit 기본 요소 */
.stApp { background: linear-gradient(180deg, #06182a 0, #010a13 420px) #010a13; }
[data-testid="stHeader"] { background: #06182a; }
[data-testid="stMetric"] { border-top: 1px solid #785a28; padding-top: 8px; }
[data-testid="stCaptionContainer"] { color: #a9a493; opacity: 1; }

/* 점수판 */
.sb { --gold: #c8aa6e; --text: #f0e6d2; --sub: #a9a493; --line: #1e2a35; --team: #a9a493;
      container-type: inline-size; color: var(--text); font-variant-numeric: tabular-nums; line-height: 1.35; }
.sb .blue { --team: #0ac8e4; }
.sb .red { --team: #ff5c66; }
.sb .sub { color: var(--sub); font-size: .8rem; font-weight: 400; }
.sb .panel { background: #020d18; border: 1px solid #785a28; padding: 18px 20px 20px; }
.sb .result { font-size: 1.9rem; font-weight: 800; line-height: 1.2; overflow-wrap: anywhere; }
.sb .team { margin-top: 20px; }
.sb .head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 18px; padding-bottom: 6px; }
.sb .head .name { color: var(--team); font-size: 1.15rem; font-weight: 800; overflow-wrap: anywhere; }
.sb .head .total { font-size: 1rem; font-weight: 600; }
.sb .objs { display: flex; flex-wrap: wrap; gap: 2px 16px; padding-bottom: 8px; font-size: .85rem; }
.sb .objs b { margin-left: 4px; }
.sb table { width: 100%; border-collapse: collapse; table-layout: fixed; margin: 0; }
.sb th, .sb td { border: 0; border-top: 1px solid var(--line); padding: 5px 8px; text-align: right;
                 vertical-align: middle; color: inherit; }
.sb thead th { color: var(--sub); font-size: .75rem; font-weight: 400; padding: 3px 8px; }
.sb th:first-child { text-align: left; border-left: 3px solid var(--team); padding-left: 14px; overflow-wrap: anywhere; }
.sb tbody th, .sb tbody td { font-size: .98rem; font-weight: 700; }
.sb tbody tr { background: linear-gradient(90deg, color-mix(in srgb, var(--team) 13%, transparent), transparent 45%); }
.sb th.who { width: 21%; }
.sb .kda { width: 17%; }
.sb .dmg, .sb .gold { width: 15%; }
.sb td.inv { text-align: left; }
.sb .icons { display: flex; flex-wrap: wrap; gap: 3px; }
.sb .slot { position: relative; display: inline-flex; }
.sb .slot img { width: 30px; height: 30px; border: 1px solid #6b5a30; background: #0a1622; display: block; }
.sb .slot.ward { margin-left: 4px; }
.sb .slot.ward img { border-radius: 50%; }
.sb .slot i { position: absolute; right: 1px; bottom: 0; padding: 0 3px; background: #010a13; font-size: .68rem; font-style: normal; line-height: 1.2; }
.sb .bar { height: 3px; background: #26323d; margin: 3px 0 2px auto; max-width: 150px; }
.sb .bar i { display: block; height: 100%; background: var(--text); }
.sb tr.top { --team: var(--gold); }
.sb tr.top th, .sb tr.top td.gold { color: #f0c45c; }
.sb tr.top .bar i { background: #f0b232; }
.sb .note { margin-top: 10px; }

/* 밴픽 */
.sb .title { color: var(--gold); font-weight: 700; margin-top: 24px; padding-top: 14px; border-top: 1px solid #3c3521; }
.sb .draft { margin-top: 12px; border-left: 3px solid var(--team); padding-left: 12px; }
.sb .draft .name { color: var(--team); font-weight: 700; }
.sb .bans { display: flex; flex-wrap: wrap; gap: 4px 18px; margin: 4px 0 8px; font-size: .85rem; }
.sb .ban { font-weight: 600; }
.sb .picks { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 6px; }
.sb .pick { background: #0a1622; border: 1px solid var(--line); padding: 6px 8px; overflow-wrap: anywhere; }
.sb .pick b { display: block; font-size: .95rem; }

/* 룬과 아이템 */
.sb .Precision { --tree: #d8b96a; }
.sb .Domination { --tree: #ff6b6b; }
.sb .Sorcery { --tree: #a9a2ff; }
.sb .Resolve { --tree: #8fd694; }
.sb .Inspiration { --tree: #5cc3cf; }
.sb .tree { color: var(--tree, var(--gold)); font-weight: 700; }
.sb th .key { color: var(--tree, var(--gold)); font-size: .8rem; font-weight: 600; }
.sb .runes { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr)); gap: 6px; margin-top: 6px; }
.sb .rune { background: #0a1622; border: 1px solid var(--line); padding: 8px 10px; font-size: .85rem; overflow-wrap: anywhere; }
.sb .rune .who { font-size: .95rem; font-weight: 700; }
.sb .rune .key { color: var(--tree, var(--gold)); font-weight: 700; }
.sb .items { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 8px; padding-top: 8px; border-top: 1px solid var(--line); }
.sb .item { display: inline-flex; align-items: center; gap: 6px; border: 1px solid #6b5a30; padding: 0 7px 0 0; font-size: .8rem; }
.sb .item img { width: 26px; height: 26px; }
.sb .item:not(:has(img)) { padding-left: 7px; }
.sb .item.ward { border-style: dashed; }
.sb .rune .key { display: flex; align-items: center; gap: 8px; margin: 2px 0; font-size: .95rem; }
.sb .rune .key img { width: 38px; height: 38px; }
.sb .perks { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 8px; margin-top: 3px; }
.sb .perk { display: inline-flex; align-items: center; gap: 3px; }
.sb .perk img { width: 22px; height: 22px; }
.sb th .key { display: flex; align-items: center; gap: 4px; }
.sb th .key img { width: 18px; height: 18px; }

/* 시리즈 스코어 */
.sb .series { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 16px; padding: 4px 0 10px; }
.sb .series div { font-size: 1.35rem; font-weight: 700; overflow-wrap: anywhere; }
.sb .series div:last-child { text-align: right; }
.sb .series .score { font-size: 2rem; font-weight: 800; white-space: nowrap; }
.sb .series .won { color: var(--gold); }

@container (max-width: 560px) {
  .sb .panel { padding: 14px 10px; }
  .sb .result { font-size: 1.5rem; }
  .sb th, .sb td { padding-left: 4px; padding-right: 4px; }
  .sb th:first-child { padding-left: 8px; }
  /* 좁은 화면: 선수 한 줄 아래에 아이템을 한 줄로 내린다 */
  .sb table, .sb thead, .sb tbody { display: block; }
  .sb tr { display: grid; grid-template-columns: 1.25fr 1.2fr .9fr .9fr; align-items: center;
           border-top: 1px solid var(--line); border-left: 3px solid var(--team); }
  .sb th, .sb td, .sb th:first-child { border: 0; }
  .sb th.who, .sb .kda, .sb .dmg, .sb .gold { width: auto; min-width: 0; }
  .sb .bar { width: 100%; }
  .sb thead .inv { display: none; }
  .sb tbody th, .sb tbody td { font-size: .85rem; }
  .sb td.inv { grid-column: 1 / -1; order: 1; padding: 0 4px 7px 8px; }
  .sb th .sub, .sb td .sub, .sb th .key { font-size: .72rem; }
  .sb .picks { grid-template-columns: 1fr; gap: 3px; }
  .sb .pick { display: grid; grid-template-columns: 4.2em 1fr 1fr; gap: 8px; align-items: baseline; }
  .sb .series { gap: 8px; }
  .sb .series div { font-size: 1.05rem; }
}
</style>
"""


def apply_style() -> None:
    """화면마다 set_page_config 바로 다음에 한 번 부른다."""
    st.html(CSS)


# ---------------------------------------------------------------- 값 표시
def missing(v) -> bool:
    return v is None or bool(pd.isna(v))


def esc(v) -> str:
    return "-" if missing(v) or v == "" else escape(str(v))


def num(v) -> str:
    return "-" if missing(v) else f"{int(v):,}"


def fmt_duration(sec) -> str:
    return "-" if missing(sec) else f"{int(sec // 60)}:{int(sec % 60):02d}"


def kda_ratio(kills, deaths, assists) -> str:
    """(킬+어시스트)/데스. 데스가 0이면 나눌 수 없어 Perfect, 셋 다 0이거나 값이 빠지면 "-"."""
    if any(missing(v) for v in (kills, deaths, assists)):
        return "-"
    if not deaths:
        return "Perfect" if kills + assists else "-"
    return f"{(kills + assists) / deaths:.1f}"


def per_min(value, duration_s) -> str:
    if missing(value) or missing(duration_s) or duration_s <= 0:
        return "-"
    return f"{value / (duration_s / 60):,.0f}"


def total(values) -> int | None:
    """합계. 하나라도 빠졌으면 일부만 더한 값을 내지 않고 None."""
    values = list(values)
    return None if not values or any(missing(v) for v in values) else int(sum(values))


# ---------------------------------------------------------------- HTML
def _side(side) -> str:
    return side if side in SIDE_KO else ""


def series_html(a, b) -> str:
    """시리즈 스코어 한 줄. a, b는 name·score·won을 가진 행."""
    def name(t) -> str:
        won = t["won"] == 1
        return f"<div class='{'won' if won else ''}'>{esc(t['name'])}{' <span class=sub>승리</span>' if won else ''}</div>"

    return (f"<div class='sb'><div class='series'>{name(a)}"
            f"<div class='score'>{num(a['score'])} : {num(b['score'])}</div>{name(b)}</div></div>")


def _objectives(counts: dict[str, int]) -> str:
    def n(typ: str) -> int | None:
        # 팀 기록이 있는데 항목이 없으면 0번, 팀 기록이 아예 없으면 알 수 없음
        return counts.get(typ, 0) if counts else None

    elder = n("slayElderDragon")
    dragons = None if missing(n("slayDragon")) or missing(elder) else n("slayDragon") - elder
    kinds = [ko for typ, ko in (*DRAKES.items(), ("slayElderDragon", "장로"))
             for _ in range(0 if missing(n(typ)) else int(n(typ)))]
    items = [("포탑", n("destroyTower")), ("억제기", n("destroyFortifier")), ("드래곤", dragons),
             ("바론", n("slayBaron")), ("전령", n("slayRiftHerald")), ("유충", n("slayVoidGrub"))]
    cells = [f"<span><span class='sub'>{k}</span><b>{num(v)}</b>"
             + (f" <span class='sub'>({', '.join(kinds)})</span>" if k == "드래곤" and kinds else "") + "</span>"
             for k, v in items]
    return f"<div class='objs'>{''.join(cells)}</div>"


def rune_ko(name) -> str:
    """룬의 한국어 이름. 표에 없으면 원문을 그대로 쓴다."""
    return "-" if missing(name) or name == "" else KO.get(name, str(name))


def split_runes(text) -> dict[str, list[str]] | None:
    """쉼표로 이은 룬 9개를 주 빌드 4·보조 빌드 2·능력치 파편 3으로 나눈다. 개수가 다르면 None."""
    names = [] if missing(text) else [n.strip() for n in str(text).split(",") if n.strip()]
    return {"main": names[:4], "sub": names[4:6], "shards": names[6:]} if len(names) == 9 else None


def _tree(name) -> str:
    return name if name in TREES else ""


def _img(path: str | None, alt: str) -> str:
    """이름을 대체 글자와 툴팁으로 단 그림. 그림을 모르면 빈 문자열."""
    return f"<img src='{CDN}{path}' alt='{esc(alt)}' title='{esc(alt)}' loading='lazy'>" if path else ""


def _bag(rows: pd.DataFrame) -> list[dict]:
    """화면에 보일 아이템. 라인 퀘스트 보상은 산 것이 아니라서 빼고, 장신구는 맨 뒤에 둔다."""
    out = []
    for r in rows.itertuples():
        if missing(r.name) or "Quest" in r.name or r.name == "Unleashed Teleport":  # 탑 퀘스트 보상
            continue
        out.append({"ko": ITEM_KO.get(r.name, r.name), "icon": ITEM_ICON.get(r.name), "ward": r.name in TRINKETS,
                    "n": int(r.quantity) if not missing(r.quantity) and r.quantity > 1 else 1})
    return sorted(out, key=lambda i: i["ward"])


def _icons(rows: pd.DataFrame) -> str:
    """점수판 줄에 넣는 아이템 그림."""
    slots = [f"<span class='slot{' ward' if i['ward'] else ''}'>{_img(i['icon'], i['ko']) or esc(i['ko'])}"
             f"{'<i>' + str(i['n']) + '</i>' if i['n'] > 1 else ''}</span>" for i in _bag(rows)]
    return f"<div class='icons'>{''.join(slots)}</div>" if slots else "-"


def _items(rows: pd.DataFrame) -> str:
    """세트가 끝났을 때 갖고 있던 아이템: 그림과 이름."""
    if rows.empty:
        return "<div class='items sub'>아이템 기록 없음</div>"
    cells = [f"<span class='item{' ward' if i['ward'] else ''}'>{_img(i['icon'], '')}{esc(i['ko'])}"
             f"{' ×' + str(i['n']) if i['n'] > 1 else ''}</span>" for i in _bag(rows)]
    return f"<div class='items'>{''.join(cells) or '-'}</div>"


def _perk(name) -> str:
    return f"<span class='perk'>{_img(RUNE_ICON.get(name), '')}{esc(rune_ko(name))}</span>"


def _build(tm, players: pd.DataFrame, rune_of: dict, items: pd.DataFrame) -> str:
    """팀의 챔피언마다 룬과 아이템 한 칸."""
    cells = []
    for p in players.itertuples():
        if missing(p.champion):
            continue
        r = rune_of.get(p.champion)
        if r is None or missing(r.runes):
            runes = "<span class='sub'>룬 기록 없음</span>"
        else:
            parts = split_runes(r.runes)

            def line(label: str, names: list[str], tree="") -> str:
                return (f"<div class='perks {_tree(tree)}'><span class='{'tree' if tree else 'sub'}'>{esc(label)}</span>"
                        f"{''.join(map(_perk, names))}</div>")

            runes = f"<div class='key {_tree(r.primary_tree)}'>{_perk(r.keystone)}</div>" + (
                line(rune_ko(r.primary_tree), parts["main"][1:], r.primary_tree)
                + line(rune_ko(r.secondary_tree), parts["sub"], r.secondary_tree)
                + line("파편", parts["shards"]) if parts else "<div class='sub'>세부 룬 기록이 완전하지 않음</div>")
        cells.append(f"<div class='rune'><div class='who'>{esc(p.champion)} <span class='sub'>{esc(p.name)}</span></div>"
                     f"{runes}{_items(items[items.player_id == p.player_id])}</div>")
    return (f"<div class='draft {_side(tm.side)}'><span class='name'>{esc(tm.name)}</span>"
            f"<div class='runes'>{''.join(cells) or '-'}</div></div>")


def _bar(value, top, digits: str) -> str:
    """숫자, 세트 최댓값 대비 막대, 아래 보조 글자."""
    width = 100 * value / top if top and not missing(value) else 0
    return f"{num(value)}<div class='bar'><i style='width:{width:.0f}%'></i></div><div class='sub'>{digits}</div>"


def _player(p, duration_s, top_gold, top_damage, rune, items: pd.DataFrame) -> str:
    top = top_gold and not missing(p.net_worth) and p.net_worth == top_gold
    damage = None if rune is None else rune.damage
    star = "★ " if top_damage and not missing(damage) and damage == top_damage else ""
    key = "" if rune is None or missing(rune.keystone) else (
        f"<div class='key {_tree(rune.primary_tree)}'>{_perk(rune.keystone)}</div>")
    return (
        f"<tr{' class=top' if top else ''}><th scope='row' class='who'>{esc(p.name)}<div class='sub'>{esc(p.champion)}</div>"
        f"{key}</th><td class='inv'>{_icons(items)}</td>"
        f"<td class='kda'>{num(p.kills)} / {num(p.deaths)} / {num(p.assists)}"
        f"<div class='sub'>KDA {kda_ratio(p.kills, p.deaths, p.assists)}</div></td>"
        f"<td class='dmg'>{star}{_bar(damage, top_damage, per_min(damage, duration_s) + ' / 분')}</td>"
        f"<td class='gold'>{_bar(p.net_worth, top_gold, per_min(p.net_worth, duration_s) + ' / 분')}</td></tr>"
    )


def _draft(tm, drafts: pd.DataFrame, players: pd.DataFrame) -> str:
    mine = drafts[drafts.team_id == tm.team_id]
    bans = mine[mine.type == "ban"]
    player_of = {p.champion: p.name for p in players.itertuples() if not missing(p.champion)}

    def ban_list(rows) -> str:
        return " · ".join(f"<span class='ban'>{esc(c)}</span>" for c in rows.champion) or "-"

    picks = "".join(
        f"<div class='pick'><span class='sub'>{int(p.seq)}번째</span><b>{esc(p.champion)}</b>"
        f"<span class='sub'>{esc(player_of.get(p.champion))}</span></div>"
        for p in mine[mine.type == "pick"].itertuples()
    )
    return (
        f"<div class='draft {_side(tm.side)}'><span class='name'>{esc(tm.name)}</span>"
        f"<div class='bans'><span><span class='sub'>밴 1페이즈</span> {ban_list(bans[bans.seq <= 6])}</span>"
        f"<span><span class='sub'>밴 2페이즈</span> {ban_list(bans[bans.seq > 6])}</span></div>"
        f"<div class='picks'>{picks or '-'}</div></div>"
    )


def scoreboard_html(game, teams: pd.DataFrame, players: pd.DataFrame, objectives: pd.DataFrame,
                    drafts: pd.DataFrame, runes: pd.DataFrame, items: pd.DataFrame) -> str:
    """한 세트의 점수판, 룬과 아이템, 밴픽. teams는 보여 줄 순서대로 정렬해 넘긴다."""
    winner = teams[teams.won == 1]
    result = f"{esc(winner.name.iloc[0])} 승리" if len(winner) else "승자 미확인"
    top_gold = players.net_worth.max()
    top_gold = None if missing(top_gold) else top_gold
    rune_of = {r.champion: r for r in runes.itertuples()}
    top_damage = runes.damage.max() if len(runes) else None
    top_damage = None if missing(top_damage) else top_damage
    blocks = []
    for tm in teams.itertuples():
        pl = players[players.team_id == tm.team_id]
        counts = {o.type: o.count_ for o in
                  objectives[objectives.team_id == tm.team_id].rename(columns={"count": "count_"}).itertuples()}
        outcome = "-" if missing(tm.won) else "승리" if tm.won == 1 else "패배"
        blocks.append(
            f"<section class='team {_side(tm.side)}'><div class='head'><span class='name'>{esc(tm.name)}</span>"
            f"<span class='sub'>{SIDE_KO.get(tm.side, '진영 미확인')} · {outcome}</span>"
            f"<span class='total'><span class='sub'>K/D/A</span> {num(tm.kills)} / {num(tm.deaths)} / "
            f"{num(total(pl.assists))}</span>"
            f"<span class='total'><span class='sub'>골드</span> {num(tm.net_worth)}</span></div>"
            f"{_objectives(counts)}"
            "<table><thead><tr><th scope='col' class='who'>선수 / 챔피언</th><th scope='col' class='inv' style='text-align:left'>아이템</th>"
            "<th scope='col' class='kda'>K / D / A</th><th scope='col' class='dmg'>피해량</th>"
            "<th scope='col' class='gold'>골드</th></tr></thead><tbody>"
            + "".join(_player(p, game.duration_s, top_gold, top_damage, rune_of.get(p.champion),
                              items[items.player_id == p.player_id]) for p in pl.itertuples())
            + "</tbody></table></section>"
        )
    return (
        f"<div class='sb'><div class='panel'><div class='result'>{result}</div>"
        f"<div class='sub'>세트 {num(game.seq)} · 패치 {esc(game.patch)} · 경기 시간 {fmt_duration(game.duration_s)}</div>"
        f"{''.join(blocks)}<div class='sub note'>금색 줄은 이 세트에서 골드가 가장 많은 선수입니다. "
        "피해량은 챔피언에게 준 피해이고 ★은 이 세트의 최고 기록입니다. "
        "막대는 각각 이 세트의 최댓값을 기준으로 한 비율입니다. 아이템 이름은 아래 '룬과 아이템'에 있습니다.</div>"
        "<div class='title'>룬과 아이템</div><div class='sub'>아이템은 세트가 끝났을 때 갖고 있던 것입니다. "
        "산 순서와 중간에 판 아이템은 데이터에 없습니다.</div>"
        f"{''.join(_build(tm, players[players.team_id == tm.team_id], rune_of, items) for tm in teams.itertuples())}"
        f"<div class='title'>밴픽</div>{''.join(_draft(tm, drafts, players) for tm in teams.itertuples())}</div></div>"
    )
