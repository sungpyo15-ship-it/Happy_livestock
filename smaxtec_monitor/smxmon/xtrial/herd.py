"""목장 우군별 그래프 — smaXtec 우군 일평균(반추·체온·하루 최고 체온·음수·활동), 마우스·터치로 수치 표시.

목장 모니터 앱 목장 상세 '4. 그룹 행동'의 '우군 그래프' 버튼에서 불러옴. 받은 날은 xtrial.db 저장본 사용.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from html import escape
from typing import Any

from .fetch import METRICS, Fetcher
from .store import days

PALETTE = ["#1f4e78", "#c62828", "#2e7d32", "#ef6c00", "#6a1b9a", "#00838f", "#8d6e63", "#ad1457", "#546e7a", "#9e9d24"]
MAX_GROUPS = 10
CHARTS = [  # (값 키, 제목, 소수 자리)
    ("rum", "반추", 0),
    ("temp", "체온 (하루 평균)", 2),
    ("temp_max", "체온 (하루 중 최고 · 시간 평균)", 2),
    ("water", "음수", 1),
    ("act", "활동", 1),
]


def e(s: Any) -> str:
    return escape("" if s is None else str(s), quote=True)


def herd_data(fx: Fetcher, farm_id: str, n_days: int, today: date) -> dict[str, Any]:
    y = today - timedelta(days=1)
    d0 = y - timedelta(days=n_days - 1)
    gs = [g for g in fx.groups(farm_id) if len(g["animal_ids"]) >= 3]
    gs.sort(key=lambda g: -len(g["animal_ids"]))
    gs = gs[:MAX_GROUPS]
    series = []
    for g in gs:
        series.append({"name": g["name"] or g["id"], "n": len(g["animal_ids"]), "data": fx.daily("groups", g["id"], d0, y)})
    return {"dates": [str(d) for d in days(d0, y)], "groups": series,
            "units": {k: fx.unit(k) for k in METRICS}, "errors": list(fx.errors), "calls": fx.calls}


def multi_chart(dates: list[str], groups: list[dict[str, Any]], key: str, dec: int) -> str:
    """우군 여러 개 꺾은선 + 마우스·터치 수치(smxTip)."""
    n = len(dates)
    ser = [(g["name"], [g["data"].get(key, {}).get(d) for d in dates], PALETTE[i % len(PALETTE)]) for i, g in enumerate(groups)]
    ser = [s for s in ser if any(v is not None for v in s[1])]
    vals = [v for _, vs, _ in ser for v in vs if v is not None]
    if n < 2 or not vals:
        return ""
    W, H, L, R, T, B = 640, 230, 70, 10, 16, 32
    mn, mx = min(vals), max(vals)
    pad = (mx - mn) * 0.1 or 1
    mn, mx = mn - pad, mx + pad
    X = lambda i: L + i * (W - L - R) / (n - 1)  # noqa: E731
    Y = lambda v: T + (mx - v) / (mx - mn) * (H - T - B)  # noqa: E731
    tip = {"d": [d[5:].replace("-", "/") for d in dates], "ph": [""] * n,
           "s": [[None if v is None else round(v, dec) for v in vs] for _, vs, _ in ser],
           "lab": [nm for nm, _, _ in ser], "c": [c for _, _, c in ser], "L": L, "R": R, "W": W, "T": T, "B": B, "H": H}
    out = [f"<div style='position:relative'><svg class='xc' data-tip='{e(json.dumps(tip, ensure_ascii=False))}' "
           f"viewBox='0 0 {W} {H}' width='100%' style='display:block;touch-action:pan-y' role='img'>"]
    if key == "rum":                                             # 착유 반추 기준선
        for lv in (400, 450, 500, 550):
            if mn < lv < mx:
                out.append(f"<line x1='{L}' x2='{W - R}' y1='{Y(lv):.1f}' y2='{Y(lv):.1f}' stroke='#d9631e' stroke-dasharray='6 5' "
                           f"stroke-width='1.2' opacity='.6'/><text x='{W - R - 2}' y='{Y(lv) - 3:.1f}' font-size='15' fill='#d9631e' "
                           f"text-anchor='end' opacity='.9'>{lv}</text>")
    if key in ("temp", "temp_max"):
        for lv in (39.5, 40.0):
            if mn < lv < mx:
                out.append(f"<line x1='{L}' x2='{W - R}' y1='{Y(lv):.1f}' y2='{Y(lv):.1f}' stroke='#c62828' stroke-dasharray='4 5' "
                           f"stroke-width='1' opacity='.45'/><text x='{W - R - 2}' y='{Y(lv) - 3:.1f}' font-size='15' fill='#c62828' "
                           f"text-anchor='end' opacity='.8'>{lv}</text>")
    for _, vs, col in ser:
        path, pen = "", False
        for i, v in enumerate(vs):
            if v is None:
                pen = False
                continue
            path += ("L" if pen else "M") + f"{X(i):.1f},{Y(v):.1f}"
            pen = True
        out.append(f"<path d='{path}' fill='none' stroke='{col}' stroke-width='3'/>")
        if sum(v is not None for v in vs) == 1:
            i = next(i for i, v in enumerate(vs) if v is not None)
            out.append(f"<circle cx='{X(i):.1f}' cy='{Y(vs[i]):.1f}' r='4' fill='{col}'/>")
    out.append(f"<line class='xl' x1='0' x2='0' y1='{T}' y2='{H - B}' stroke='currentColor' stroke-width='1' opacity='0'/>"
               f"<text x='2' y='{T + 14}' font-size='18' fill='currentColor' opacity='.6'>{mx - pad:.{dec}f}</text>"
               f"<text x='2' y='{H - B}' font-size='18' fill='currentColor' opacity='.6'>{mn + pad:.{dec}f}</text>"
               f"<text x='{L}' y='{H - 4}' font-size='18' fill='currentColor' opacity='.6'>{dates[0][5:]}</text>"
               f"<text x='{W - R}' y='{H - 4}' font-size='18' fill='currentColor' opacity='.6' text-anchor='end'>{dates[-1][5:]}</text>"
               "</svg><div class='xt' style='display:none'></div></div>")
    return "".join(out)


def herd_html(h: dict[str, Any], n_days: int) -> str:
    gs = h["groups"]
    sel = "".join(f"<button type='button' class='ch{' on' if d == n_days else ''}' data-hd='{d}'>{d}일</button>" for d in (14, 30, 60, 90))
    if not gs:
        return f"<div>{sel}</div><div class='sub'>smaXtec 우군(3두 이상)이 없습니다.</div>"
    legend = " ".join(f"<span style='white-space:nowrap'><i style='display:inline-block;width:10px;height:10px;border-radius:2px;"
                      f"background:{PALETTE[i % len(PALETTE)]};margin:0 3px 0 6px'></i>{e(g['name'])} {g['n']}두</span>"
                      for i, g in enumerate(gs))
    parts = [f"<div>{sel}</div><div class='sub' style='font-size:13.5px;margin:4px 0'>{legend}</div>"]
    for key, title, dec in CHARTS:
        unit = "°C" if key.startswith("temp") else h["units"].get(key, "")
        ch = multi_chart(h["dates"], gs, key, dec)
        if ch:
            parts.append(f"<div style='font-weight:700;margin-top:10px'>{e(title)}"
                         f"{f' <span class=sub style=font-weight:400>({e(unit)})</span>' if unit else ''}</div>{ch}")
    note = ("그래프에 마우스를 대거나 손가락으로 누르면 그날 우군별 수치 · smaXtec 우군 일평균(어제까지) · "
            "반추 점선 = 착유우 400·450·500·550분 · 체온 점선 39.5·40.0℃ · 우군 구성은 현재 기준")
    if h["errors"]:
        note += f" · ⚠ 일부 조회 실패 {len(h['errors'])}건(잠시 뒤 다시)"
    parts.append(f"<div class='sub' style='font-size:13.5px;margin-top:6px'>{e(note)}</div>")
    return "".join(parts)
