"""비교시험 앱 화면 (/trial). 목장 모니터 앱과 분리 — 같은 로그인·smaXtec 연결만 사용."""
from __future__ import annotations

import html
import json
import logging
import sqlite3
import threading
from datetime import date, datetime
from typing import Any
from urllib.parse import quote

from flask import Response, abort, redirect, request

from ..config import load_toml
from ..normalize import AlertTypeMapper
from .analysis import DESIGNS, compute, split_labels
from .fetch import METRICS, Fetcher, FetchLimit
from .report import CAUTION, build_pptx, build_xlsx, daily_rows, metric_rows, p_txt, phase_avg_rows, range_rows, rum_band_rows
from .store import XStore
from ..charts import CHART_JS

log = logging.getLogger("smxmon")
e = html.escape
VCOL = {"개선(유의)": "#1e7b34", "개선 경향": "#4f8a2f", "악화(유의)": "#c62828", "악화 경향": "#d9631e"}
PH_COL = {"적응": "rgba(255,193,7,.16)", "투입": "rgba(47,117,181,.10)", "종료 후": "rgba(237,125,49,.14)"}
EXTRA_CSS = """
textarea{width:100%;min-height:70px;padding:10px;font-size:15px;border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--ink)}
input[type=number]{width:100%;padding:11px 12px;font-size:16px;border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--ink)}
.tbl td,.tbl th{text-align:center;white-space:nowrap}.tbl td.l,.tbl th.l{text-align:left;white-space:normal}
.scroll{overflow-x:auto}.kpi{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px}
.kpi div{border:1px solid var(--line);border-radius:10px;padding:10px 12px;background:var(--th)}.kpi b{display:block;font-size:22px;font-weight:800}
.chip{display:inline-block;border:1.5px solid var(--line);border-radius:16px;padding:7px 13px;font-size:14.5px;font-weight:600;background:transparent;color:var(--navy);cursor:pointer}
.chip.on{background:var(--navy);color:#fff}.warn{color:#b45309;font-size:15px;font-weight:600}details summary{cursor:pointer;font-weight:700;color:var(--navy)}
.xt{position:absolute;top:4px;width:150px;padding:6px 8px;border-radius:8px;background:rgba(27,36,48,.9);color:#fff;font-size:12px;line-height:1.45;pointer-events:none;z-index:2}
.lg{font-size:13px;color:var(--sub);font-weight:600}.lg i{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 3px 0 8px;vertical-align:-1px}
"""
TIP_JS = "<script>" + CHART_JS + "</script>"
COPY_JS = """<script>
function xcopy(b){const t=b.dataset.tsv,ok=()=>{const o=b.textContent;b.textContent='복사됨 ✓';setTimeout(()=>b.textContent=o,1500)};
 const fb=()=>{const a=document.createElement('textarea');a.value=t;a.style.position='fixed';a.style.opacity='0';document.body.appendChild(a);a.select();
  try{document.execCommand('copy');ok()}catch(x){alert('복사 실패')}a.remove()};
 if(navigator.clipboard&&window.isSecureContext)navigator.clipboard.writeText(t).then(ok,fb);else fb();}
</script>"""


def tsv(h, rows) -> str:
    return "\n".join("\t".join("" if v is None else str(v) for v in r) for r in [h] + rows)


def table_html(h, rows, fills=None) -> str:
    out = ["<div class='scroll'><table class='tbl'><tr>" + "".join(f"<th>{e(str(x))}</th>" for x in h) + "</tr>"]
    for i, r in enumerate(rows):
        st = f" style='background:{fills[i]}'" if fills and fills[i] else ""
        out.append(f"<tr{st}>" + "".join(
            f"<td{' class=l' if j == 0 else ''} style='{('color:' + VCOL[str(v)] + ';font-weight:700') if str(v) in VCOL else ''}'>"
            f"{e('' if v is None else str(v))}</td>" for j, v in enumerate(r)) + "</tr>")
    return "".join(out) + "</table></div>"


def svg_chart(r: dict[str, Any], key: str) -> str:
    """일평균 꺾은선 — 시험(남색)·대조(회색), 구간 음영(적응·투입·종료 후)."""
    daily = r["daily"]
    n = len(daily)
    extra = [a for a in r["arms"] if key == "temp" and any(d[a["key"]].get("temp_max") is not None for d in daily)]
    vals = [d[a["key"]].get(key) for d in daily for a in r["arms"]] + [d[a["key"]].get("temp_max") for d in daily for a in extra]
    vals = [v for v in vals if v is not None]
    if n < 2 or not vals:
        return ""
    W, H, L, R, T, B = 640, 230, 70, 10, 26, 32
    mn, mx = min(vals), max(vals)
    pad = (mx - mn) * 0.1 or 1
    mn, mx = mn - pad, mx + pad
    X = lambda i: L + i * (W - L - R) / (n - 1)  # noqa: E731
    Y = lambda v: T + (mx - v) / (mx - mn) * (H - T - B)  # noqa: E731
    k = 2 if key == "temp" else 0 if mx > 100 else 1
    tip = {"d": [d["date"][5:].replace("-", "/") for d in daily], "ph": [d["phase"] for d in daily],
           "s": [[None if d[a["key"]].get(key) is None else round(d[a["key"]][key], k) for d in daily] for a in r["arms"]]
           + [[None if d[a["key"]].get("temp_max") is None else round(d[a["key"]]["temp_max"], 2) for d in daily] for a in extra],
           "lab": [a["label"] + (" 평균" if extra else "") for a in r["arms"]] + [f"{a['label']} 하루 최고" for a in extra], "L": L, "R": R, "W": W, "T": T, "B": B, "H": H}
    out = [f"<div class='xcw' style='position:relative'><svg class='xc' data-tip='{e(json.dumps(tip, ensure_ascii=False))}' "
           f"viewBox='0 0 {W} {H}' width='100%' style='display:block;touch-action:pan-y' role='img'>"]
    i = 0
    while i < n:
        p = daily[i]["phase"]
        j = i
        while j + 1 < n and daily[j + 1]["phase"] == p:
            j += 1
        if p in PH_COL:
            x0, x1 = X(i) - (W - L - R) / (n - 1) / 2, X(j) + (W - L - R) / (n - 1) / 2
            out.append(f"<rect x='{max(L, x0):.1f}' y='{T}' width='{min(W - R, x1) - max(L, x0):.1f}' height='{H - T - B}' fill='{PH_COL[p]}'/>")
        i = j + 1
    for a, col in zip(extra, ("#c62828", "#e3a3a3")):                # 우군 하루 중 최고(시간별 평균) — 점선
        path, pen = "", False
        for i, d in enumerate(daily):
            v = d[a["key"]].get("temp_max")
            if v is None:
                pen = False
                continue
            path += ("L" if pen else "M") + f"{X(i):.1f},{Y(v):.1f}"
            pen = True
        out.append(f"<path d='{path}' fill='none' stroke='{col}' stroke-width='2.4' stroke-dasharray='7 5'/>")
    for a, col, wd in zip(r["arms"], ("#1f4e78", "#9aa5b1"), (3.6, 3)):
        path, pen = "", False
        for i, d in enumerate(daily):
            v = d[a["key"]].get(key)
            if v is None:
                pen = False
                continue
            path += ("L" if pen else "M") + f"{X(i):.1f},{Y(v):.1f}"
            pen = True
        out.append(f"<path d='{path}' fill='none' stroke='{col}' stroke-width='{wd}'/>")
    if key == "rum" and r.get("rum_bands"):                         # 착유 반추 기준선 400·450·500·550분
        for lv in (400, 450, 500, 550):
            if mn < lv < mx:
                out.append(f"<line x1='{L}' x2='{W - R}' y1='{Y(lv):.1f}' y2='{Y(lv):.1f}' stroke='#d9631e' stroke-dasharray='6 5' stroke-width='1.2' opacity='.7'/>"
                           f"<text x='{W - R - 2}' y='{Y(lv) - 3:.1f}' font-size='15' fill='#d9631e' text-anchor='end' opacity='.9'>{lv}</text>")
    tv = [(i, d["test"].get(key)) for i, d in enumerate(daily) if d["test"].get(key) is not None]
    if tv:                                                          # 시험군 최고·최저 표시
        for (i, v), lab, col, dy in ((max(tv, key=lambda x: x[1]), "최고", "#c62828", -10), (min(tv, key=lambda x: x[1]), "최저", "#1f4e78", 24)):
            anchor = "start" if X(i) < W / 2 else "end"
            out.append(f"<circle cx='{X(i):.1f}' cy='{Y(v):.1f}' r='6' fill='{col}'/>"
                       f"<text x='{X(i) + (5 if anchor == 'start' else -5):.1f}' y='{Y(v) + dy:.1f}' font-size='20' font-weight='700' "
                       f"fill='{col}' text-anchor='{anchor}'>{lab} {v:.{k}f}</text>")
    out.append(f"<line class='xl' x1='0' x2='0' y1='{T}' y2='{H - B}' stroke='currentColor' stroke-width='1' opacity='0'/>")
    out.append(f"<text x='2' y='{T + 14}' font-size='18' fill='currentColor' opacity='.6'>{mx - pad:.{k}f}</text>"
               f"<text x='2' y='{H - B}' font-size='18' fill='currentColor' opacity='.6'>{mn + pad:.{k}f}</text>"
               f"<text x='{L}' y='{H - 4}' font-size='18' fill='currentColor' opacity='.6'>{daily[0]['date'][5:]}</text>"
               f"<text x='{W - R}' y='{H - 4}' font-size='18' fill='currentColor' opacity='.6' text-anchor='end'>{daily[-1]['date'][5:]}</text></svg>"
               "<div class='xt' style='display:none'></div></div>")
    return "".join(out)


def register(app, *, store, need_login, check_csrf, user_farms, api_for, css: str) -> None:
    xs = XStore(store.root / "xtrial.db")
    running: set[int] = set()
    lock = threading.Lock()

    def page(title: str, body: str, wide: bool = True) -> Response:
        doc = (f'<!doctype html><html lang="ko"><head><meta charset="utf-8">'
               f'<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
               f'<meta name="theme-color" content="#1e6e3c"><meta name="apple-mobile-web-app-capable" content="yes">'
               f'<meta name="apple-mobile-web-app-title" content="비교시험"><link rel="manifest" href="/trial/manifest.webmanifest">'
               f'<link rel="apple-touch-icon" href="/trial/icon-180.png"><title>{e(title)}</title><style>{css}{EXTRA_CSS}</style></head>'
               f'<body><header style="background:#1e5a36"><div class="hw"><b>비교시험</b><a href="/trial">시험 목록</a></div></header>'
               f'<main{" class=wide" if wide else ""}>{body}</main></body></html>')
        return Response(doc, mimetype="text/html")

    def is_admin(user) -> bool:
        return bool(store.admin) and user.username == store.admin

    def own(tid: int):
        user, csrf = need_login()
        t = xs.get(tid)
        if not t or (t["owner"] != user.uid and not is_admin(user)):
            abort(404)
        return user, csrf, t

    icons: dict[int, bytes] = {}

    @app.get("/trial/icon-<int:n>.png")
    def xt_icon(n: int):
        from ..pwa import _png
        if n not in (180, 192, 512):
            abort(404)
        if n not in icons:
            icons[n] = _png(n, (30, 110, 60))        # 비교시험 = 초록 아이콘(목장 모니터는 남색)
        return Response(icons[n], mimetype="image/png", headers={"Cache-Control": "max-age=604800"})

    @app.get("/trial/manifest.webmanifest")
    def xt_manifest():
        from ..pwa import MANIFEST
        m = {**MANIFEST, "name": "비교시험 — smaXtec", "short_name": "비교시험", "start_url": "/trial", "scope": "/",
             "theme_color": "#1e6e3c", "icons": [{**i, "src": "/trial/" + i["src"]} for i in MANIFEST["icons"]]}
        return Response(json.dumps(m, ensure_ascii=False), mimetype="application/manifest+json")

    # ───── 목장 우군 그래프(목장 모니터 앱 목장 상세에서 불러옴) ─────
    herd_busy: set[tuple[str, str]] = set()

    @app.get("/api/herd")
    def api_herd():
        from .herd import herd_data, herd_html
        user, _ = need_login()
        fid = request.args.get("f", "")
        try:
            n = int(request.args.get("d", "30"))
        except ValueError:
            n = 30
        n = n if n in (14, 30, 60, 90) else 30
        js = lambda o, st=200: Response(json.dumps(o, ensure_ascii=False), status=st, mimetype="application/json")  # noqa: E731
        if fid not in user_farms(user.uid):
            return js({"error": "담당 목장이 아닙니다"}, 404)
        api, s = api_for(user.uid)
        if api is None:
            return js({"error": "smaXtec 로그인 정보가 없습니다(앱에 다시 로그인)"}, 400)
        key = (user.uid, fid)
        with lock:
            if key in herd_busy:
                return js({"error": "불러오는 중입니다 — 잠시 뒤 다시 누르세요"}, 429)
            herd_busy.add(key)
        try:
            h = herd_data(Fetcher(api, xs, s.timezone), fid, n, date.today())
        except FetchLimit as ex:
            return js({"error": str(ex)}, 429)
        except Exception as ex:  # noqa: BLE001
            log.exception("우군 그래프 실패")
            return js({"error": f"불러오기 실패({type(ex).__name__}) — 잠시 뒤 다시"}, 502)
        finally:
            with lock:
                herd_busy.discard(key)
        return js({"html": herd_html(h, n)})

    # ───── 목록 ─────
    @app.get("/trial")
    def xt_list():
        user, _ = need_login()
        ts = xs.list(None if is_admin(user) else user.uid)
        names = user_farms(user.uid)
        rows = []
        for t in ts:
            farm = names.get(t.get("farm")) or ", ".join(names.get(f, f) for f in (t.get("test_farms") or [])[:2])
            rows.append(f"<a class='card' href='/trial/{t['id']}' style='text-decoration:none;color:inherit'>"
                        f"<div><b>{e(t.get('name') or '(이름 없음)')}</b> <span class='sub'>{e(DESIGNS.get(t.get('design'), ''))}</span></div>"
                        f"<div class='sub'>{e(t.get('product') or '')} · {e(farm or '')} · 투입 {e(t.get('start') or '')} ~ {e(t.get('end') or '진행 중')}"
                        f"{' · 결과 ' + e(t['computed_at']) if t.get('computed_at') else ' · 아직 계산 전'}</div></a>")
        body = f"""<div class="card"><h1>비교시험</h1>
          <p class="sub">사료·첨가제 시험을 등록하면 smaXtec(카우톡) 반추·활동·체온·음수 일평균과 건강 메시지로 투입 전후·대조 비교 결과를 만들고,
          제출용 엑셀·영업용 PPT로 내려받을 수 있습니다.</p>
          <a class="btn" href="/trial/new">+ 새 시험 등록</a>
          <details><summary>처음 쓰는 방법</summary><ol class="sub">
          <li>새 시험 등록 → 방식 선택(한 목장 전후 / 시험·대조 목장 / 개체 시험·대조군) → 목장·우군 또는 소 번호, 투입일·종료일 입력</li>
          <li>저장하면 smaXtec에서 기간 자료를 받아 계산합니다(처음 1회 수십 초, 이후엔 저장본 사용).</li>
          <li>결과 화면에서 표 복사, 엑셀·PPT 받기. 시험이 진행 중이면 '다시 계산'으로 최신 자료 반영.</li>
          <li>홈 화면 앱: Safari 공유 → 홈 화면에 추가 (아이콘 이름 '비교시험')</li></ol></details>
          <p class="sub"><a href="/">‹ 목장 모니터 앱</a></p></div><div class="cols">{''.join(rows) or '<div class="card sub">등록된 시험이 없습니다.</div>'}</div>"""
        return page("비교시험", body)

    # ───── 등록·수정 ─────
    def form(user, csrf, t: dict[str, Any] | None, err: str = "") -> Response:
        t = t or {"design": "prepost", "adapt": 7, "pre_days": 7, "post_days": 7}
        names = user_farms(user.uid)
        opts = "".join(f"<option value='{e(n)}'>" for n in sorted(names.values()))
        fname = lambda fid: names.get(fid, fid or "")  # noqa: E731
        v = lambda k, d="": e(str(t.get(k) if t.get(k) not in (None, "") else d))  # noqa: E731
        radios = "".join(f"<label style='flex-direction:row;display:flex;gap:6px;align-items:center;color:var(--ink)'>"
                         f"<input type='radio' name='design' value='{k}' {'checked' if t.get('design') == k else ''} onchange='sh()'>{e(n)}</label>"
                         for k, n in DESIGNS.items())
        body = f"""<form class="card" method="post" action="/trial/save"><h1>{'시험 수정' if t.get('id') else '새 시험 등록'}</h1>
          {f'<div class="msg">{e(err)}</div>' if err else ''}
          <input type="hidden" name="csrf" value="{e(csrf)}"><input type="hidden" name="id" value="{v('id')}">
          <label>시험 이름<input type="text" name="name" value="{v('name')}" placeholder="예: 가나목장 효모 시험 12월" required></label>
          <label>제품·처리<input type="text" name="product" value="{v('product')}" placeholder="예: 효모배양물 50g/두/일"></label>
          <div><div class="sub">시험 방식</div>{radios}</div>
          <div id="d-one"><label>목장<input type="text" name="farm" list="farms" value="{e(fname(t.get('farm')))}" placeholder="목장 이름"></label></div>
          <div id="d-farms" style="display:grid;gap:10px">
            <label>시험 목장(투입) — 쉼표로 여러 곳<textarea name="test_farms">{e(', '.join(fname(f) for f in t.get('test_farms') or []))}</textarea></label>
            <label>대조 목장(미투입)<textarea name="ctrl_farms">{e(', '.join(fname(f) for f in t.get('ctrl_farms') or []))}</textarea></label></div>
          <div id="d-groups"><label>우군 이름에 들어간 말(비우면 착유 우군) — 예: 착유, 1군<input type="text" name="groups" value="{v('groups')}"></label></div>
          <div id="d-animals" style="display:grid;gap:10px">
            <label>시험군 소 번호(관리번호, 띄어쓰기·쉼표로)<textarea name="test_animals">{v('test_animals')}</textarea></label>
            <label>대조군 소 번호(없으면 시험군 투입 전후만 비교)<textarea name="ctrl_animals">{v('ctrl_animals')}</textarea></label></div>
          <div class="row"><label>투입 시작일<input type="date" name="start" value="{v('start')}" required></label>
            <label>종료일(비우면 진행 중)<input type="date" name="end" value="{v('end')}"></label></div>
          <div class="row"><label>적응 기간(일, 비교 제외)<input type="number" name="adapt" min="0" max="30" value="{v('adapt', 7)}"></label>
            <label>투입 전 비교(일)<input type="number" name="pre_days" min="5" max="60" value="{v('pre_days', 7)}"></label>
            <label>종료 후(일)<input type="number" name="post_days" min="0" max="30" value="{v('post_days', 7)}"></label></div>
          <label>메모(급여량·배합 변경 등)<textarea name="memo">{v('memo')}</textarea></label>
          <button>저장하고 결과 계산</button>
          <p class="sub"><a href="{'/trial/' + str(t['id']) if t.get('id') else '/trial'}">취소</a></p></form>
          <datalist id="farms">{opts}</datalist>
          <script>function sh(){{const d=document.querySelector('input[name=design]:checked').value;
            document.getElementById('d-one').style.display=d=='farms'?'none':'';document.getElementById('d-farms').style.display=d=='farms'?'grid':'none';
            document.getElementById('d-groups').style.display=d=='animals'?'none':'';document.getElementById('d-animals').style.display=d=='animals'?'grid':'none';}}sh();</script>"""
        return page("시험 등록", body, wide=False)

    @app.get("/trial/new")
    def xt_new():
        user, csrf = need_login()
        return form(user, csrf, None)

    @app.get("/trial/<int:tid>/edit")
    def xt_edit(tid: int):
        user, csrf, t = own(tid)
        return form(user, csrf, t)

    def resolve_farm(names: dict[str, str], key: str) -> tuple[str | None, str]:
        key = key.strip()
        if not key:
            return None, ""
        hit = [f for f, n in names.items() if n == key] or [f for f, n in names.items() if key in n]
        if len(hit) == 1:
            return hit[0], ""
        return None, f"'{key}' " + ("목장을 찾지 못함" if not hit else f"에 해당하는 목장이 여러 곳({', '.join(names[h] for h in hit[:3])}…)")

    @app.post("/trial/save")
    def xt_save():
        user, csrf = need_login()
        check_csrf(csrf)
        fm = request.form
        tid = int(fm["id"]) if (fm.get("id") or "").isdigit() else None
        if tid:
            own(tid)
        names = user_farms(user.uid)
        num = lambda k, d, lo, hi: max(lo, min(hi, int(fm.get(k)) if (fm.get(k) or "").isdigit() else d))  # noqa: E731
        t: dict[str, Any] = {"name": (fm.get("name") or "").strip()[:80], "product": (fm.get("product") or "").strip()[:120],
                             "design": fm.get("design") if fm.get("design") in DESIGNS else "prepost",
                             "groups": (fm.get("groups") or "").strip()[:80], "start": fm.get("start") or "", "end": fm.get("end") or "",
                             "adapt": num("adapt", 7, 0, 30), "pre_days": num("pre_days", 7, 5, 60), "post_days": num("post_days", 7, 0, 30),
                             "memo": (fm.get("memo") or "").strip()[:500],
                             "test_animals": (fm.get("test_animals") or "").strip()[:3000], "ctrl_animals": (fm.get("ctrl_animals") or "").strip()[:3000]}
        if tid:
            t["id"] = tid
        errs = []
        try:
            s0 = datetime.strptime(t["start"], "%Y-%m-%d").date()
            if t["end"] and datetime.strptime(t["end"], "%Y-%m-%d").date() < s0:
                errs.append("종료일이 시작일보다 앞섭니다")
            if s0 >= date.today():
                errs.append("투입 시작일이 오늘 이후입니다(자료가 쌓인 뒤 계산)")
        except ValueError:
            errs.append("투입 시작일·종료일 형식 확인")
        if t["design"] == "farms":
            for k in ("test_farms", "ctrl_farms"):
                ids = []
                for key in [x for x in (fm.get(k) or "").replace("，", ",").replace("\n", ",").split(",") if x.strip()]:
                    fid, err = resolve_farm(names, key)
                    if fid:
                        ids.append(fid)
                    else:
                        errs.append(err)
                t[k] = sorted(set(ids))
            if not t["test_farms"] or not t["ctrl_farms"]:
                errs.append("시험 목장과 대조 목장을 각각 한 곳 이상 입력")
            elif set(t["test_farms"]) & set(t["ctrl_farms"]):
                errs.append("같은 목장이 시험·대조에 함께 있습니다")
        else:
            fid, err = resolve_farm(names, fm.get("farm") or "")
            if not fid:
                errs.append(err or "목장을 입력하세요")
            t["farm"] = fid
            if t["design"] == "animals" and not split_labels(t["test_animals"]):
                errs.append("시험군 소 번호를 입력하세요")
            if t["design"] == "animals" and len(split_labels(t["test_animals"])) + len(split_labels(t["ctrl_animals"])) > 120:
                errs.append("개체는 시험군+대조군 합쳐 120두까지(smaXtec 조회 부담)")
        if errs:
            return form(user, csrf, t, " · ".join(errs))
        tid = xs.save(user.uid, t, tid)
        return redirect(f"/trial/{tid}?run=1")

    @app.post("/trial/<int:tid>/delete")
    def xt_delete(tid: int):
        user, csrf, t = own(tid)
        check_csrf(csrf)
        xs.delete(tid)
        return redirect("/trial")

    # ───── 계산 ─────
    def run(t: dict[str, Any]) -> dict[str, Any]:
        with lock:
            if t["id"] in running:
                return {"error": "이미 계산 중입니다. 잠시 뒤 새로고침하세요."}
            running.add(t["id"])
        try:
            api, s = api_for(t["owner"])
            if api is None:
                return {"error": "만든 팀원의 smaXtec 로그인 정보가 없습니다(그 팀원이 앱에 다시 로그인)."}
            p = store.user_dir(t["owner"]) / "data" / "smaxtec.db"
            if not p.exists():
                return {"error": "아직 수집 자료가 없습니다(목장 모니터 앱에서 첫 수집 후)."}
            conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            try:
                fx = Fetcher(api, xs, s.timezone)
                res = compute(t, fx, conn, AlertTypeMapper(load_toml("alert_types.toml")), farm_names=user_farms(t["owner"]))
            except FetchLimit as ex:
                res = {"error": str(ex)}
            except Exception as ex:   # noqa: BLE001
                log.exception("비교시험 계산 실패")
                res = {"error": f"계산 실패({type(ex).__name__}) — 잠시 뒤 '다시 계산'"}
            finally:
                conn.close()
            xs.set_result(t["id"], res)
            return res
        finally:
            with lock:
                running.discard(t["id"])

    @app.post("/trial/<int:tid>/run")
    def xt_run(tid: int):
        user, csrf, t = own(tid)
        check_csrf(csrf)
        run(t)
        return redirect(f"/trial/{tid}")

    # ───── 결과 ─────
    @app.get("/trial/<int:tid>")
    def xt_view(tid: int):
        user, csrf, t = own(tid)
        r = t.get("result")
        if request.args.get("run"):
            run(t)
            return redirect(f"/trial/{tid}")
        if r is None:
            r = run(t)
        hdr = f"""<div class="card"><h1>{e(t.get('name') or '')}</h1>
          <div class="sub">{e(t.get('product') or '')} · {e(DESIGNS.get(t.get('design'), ''))}</div>
          <form method="post" action="/trial/{tid}/run" class="row" style="gap:6px">
            <input type="hidden" name="csrf" value="{e(csrf)}">
            <button>다시 계산(최신 자료)</button><a class="btn ghost" href="/trial/{tid}/edit">설계 수정</a></form>"""
        if not r or r.get("error"):
            body = hdr + f"<div class='msg'>{e((r or {}).get('error') or '아직 결과가 없습니다')}</div></div>"
            return page(t.get("name") or "시험", body)
        ph = r["phases"]
        perd = " · ".join(f"<b>{k}</b> {v[0][5:]}~{v[1][5:]}" for k, v in ph.items() if v)
        hdr += f"""<div class="row" style="gap:6px"><a class="btn" href="/trial/{tid}/report.xlsx">제출용 엑셀</a>
            <a class="btn" href="/trial/{tid}/report.pptx">영업용 PPT</a></div>
          <div class="sub">{perd}</div>
          <div class="sub">그래프에 마우스를 대거나 손가락으로 누르면 그날 수치가 나옵니다.</div>
          {''.join(f"<div class='sub'><b>{e(a['label'])}</b> {a['n']}두 · {e(a['desc'])}</div>" for a in r['arms'])}
          {('<div class="sub">smaXtec 지표: ' + e(' · '.join(f"{'우군' if kd == 'groups' else '개체'} 체온={n.get('temp', '-')}" for kd, n in (r.get('metric_names') or {}).items())) + ' · 우군 체온은 시간별 값으로 하루 평균·최고 계산</div>') if r.get('metric_names') else ''}
          <div class="sub">계산 {e(r['computed'])} · smaXtec 조회 {r.get('calls', 0)}회(이미 받은 날은 저장본)</div></div>"""
        summ = ("<div class='card'><h2>결론 요약</h2><ul>" + "".join(f"<li>{e(s)}</li>" for s in r["summary"]) + "</ul>"
                + "".join(f"<div class='warn'>⚠ {e(w)}</div>" for w in r["warnings"]) + "</div>")
        legend = ("<div class='lg'>" + "".join(f"<i style='background:{c}'></i>{e(a['label'])}" for a, c in zip(r["arms"], ("#1f4e78", "#9aa5b1")))
                  + "".join(f"<i style='background:{c}'></i>{k}" for k, c in PH_COL.items()) + "</div>")
        cards = []
        for m in r["metrics"]:
            eff = m.get("net") if m.get("net") is not None else m.get("delta")
            def mm(a):
                st = (m[a["key"]].get("stats") or {}).get("투입")
                return "" if not st else (f"<br><span class='sub'>투입 중 최고 <b style='color:#c62828'>{_n(st['max'])}</b>({st['max_d'][5:].replace('-', '/')})"
                                          f" · 최저 <b>{_n(st['min'])}</b>({st['min_d'][5:].replace('-', '/')})</span>")
            bd = m.get("band") or {}
            bt = lambda a, p: (f" <span class='sub'>[{e(bd[a['key']][p])}]</span>" if bd.get(a["key"], {}).get(p) else "")  # noqa: E731
            pk = m.get("peak") or {}
            def pkl(a):
                x = pk.get(a["key"])
                if not x:
                    return ""
                hi = max((x[p] for p in x if x[p].get("max") is not None), key=lambda z: z["max"], default=None)
                return (f"<br><span class='sub'>하루 중 최고(우군 시간 평균) {_n(x['투입 전']['mean'])} → <b>{_n(x['투입']['mean'])}</b>"
                        + (f" · 기간 최고 <b style='color:#c62828'>{hi['max']:.2f}</b>({hi['max_d'][5:].replace('-', '/')})" if hi else "") + "</span>")
            lines = "".join(f"<div><span class='sub'>{e(a['label'])} 평균 (전 → 투입 → 후)</span><br>{_n(m[a['key']]['투입 전'])}{bt(a, '투입 전')} → <b>{_n(m[a['key']]['투입'])}</b>{bt(a, '투입')}"
                            + (f" → <span style='color:#d9631e'>{_n(m[a['key']]['종료 후'])}</span>" if m[a['key']]['종료 후'] is not None else "")
                            + mm(a) + pkl(a) + "</div>" for a in r["arms"])
            cards.append(f"""<div class="card"><h2>{e(m['name'])} <span class="sub">{e(m['unit'])} · 일평균</span></h2>{svg_chart(r, m['key'])}{legend}
              <div class="kpi">{lines}<div><span class="sub">{'순효과(대조 보정)' if m.get('net') is not None else '변화'}</span>
              <b style="color:{VCOL.get(m['verdict'], 'inherit')}">{'-' if eff is None else f'{eff:+.2f}'}</b>
              <span style="color:{VCOL.get(m['verdict'], 'var(--sub)')};font-weight:700">{e(m['verdict'])}</span> <span class="sub">p {p_txt(m.get('p'))}</span></div></div></div>""")
        hb, rb_ = rum_band_rows(r)
        if rb_:
            idx = next((i for i, m in enumerate(r["metrics"]) if m["key"] == "rum"), len(cards) - 1)
            cards.insert(idx + 1, f"""<div class="card"><h2>착유 반추 구간 판정 <span class="sub">400·450·500·550분</span></h2>
              {table_html(hb, rb_)}
              <div class="sub">판정: 400분 미만 위험 · 400~450 부족 · 450~500 보통 · 500~550 양호 · 550 이상 우수 ·
              괄호 = {e(r['rum_bands']['basis'])} 비율({'개체별 구간 평균' if r['rum_bands']['basis'] == '두수' else '하루하루 일평균'} 기준)</div>
              <div class="row" style="gap:6px"><button type="button" class="chip on" data-tsv="{e(tsv(hb, rb_))}" onclick="xcopy(this)">반추 구간표 복사</button></div></div>""")
        h, mh = metric_rows(r)
        msg_card = ""
        if r["messages"]:
            hm = ["건강 메시지", "군", "투입 전", "투입", "종료 후", "p값", "판정"]
            rm = []
            for m in r["messages"]:
                for a in r["arms"]:
                    first = a["key"] == "test"
                    v = m[a["key"]]
                    rm.append([m["name"] if first else "", a["label"], _n(v["투입 전"]), _n(v["투입"]), _n(v["종료 후"]),
                               p_txt(m.get("p")) if first else "", m["verdict"] if first else ""])
            msg_card = f"<div class='card'><h2>건강 메시지 <span class='sub'>100두·일당 발생 두수</span></h2>{table_html(hm, rm)}</div>"
        ah, arows = phase_avg_rows(r)
        rh, rrows = range_rows(r)
        dh, drows = daily_rows(r)
        rep = f"""<div class="card"><h2>보고서용 표</h2>
          <div class="row" style="gap:6px"><button type="button" class="chip on" data-tsv="{e(tsv(ah, arows))}" onclick="xcopy(this)">구간 평균 복사</button>
          <button type="button" class="chip" data-tsv="{e(tsv(h, mh))}" onclick="xcopy(this)">비교·판정 표 복사</button>
          <button type="button" class="chip" data-tsv="{e(tsv(rh, rrows))}" onclick="xcopy(this)">최고·최저 표 복사</button>
          <button type="button" class="chip" data-tsv="{e(tsv(dh, drows))}" onclick="xcopy(this)">일별 표 복사</button></div>
          {table_html(ah, arows)}
          <details><summary>구간별 평균·최저·최고</summary>{table_html(rh, rrows, [PH_COL.get(x[3]) for x in rrows])}</details>
          <details><summary>비교·판정 표</summary>{table_html(h, mh)}</details>
          <details><summary>일별 표 ({len(drows)}일)</summary>{table_html(dh, drows, [PH_COL.get(x[1]) for x in drows])}</details>
          <div class="sub">복사 후 엑셀·한글·워드·PPT 표에 붙여넣기(Ctrl+V)</div></div>"""
        ani = ""
        if r["animals"]:
            ks = [k for k in METRICS if any(m["key"] == k for m in r["metrics"])]
            ahh = ["개체", "군"] + [f"{METRICS[k][0]} 변화" for k in ks] + ["투입 중 메시지"]
            arr = [[x["animal"], x["arm"]] + [_n(x[k]["delta"]) for k in ks] + [x["msg"]] for x in r["animals"]]
            ani = f"<div class='card'><details><summary>개체별 변화 ({len(arr)}두)</summary>{table_html(ahh, arr)}</details></div>"
        ev = "".join(f"<tr><td>{e(x['t'][5:])}</td><td>{e(x['arm'])}</td><td><b>{e(x['animal'])}</b> "
                     f"<button type='button' class='chip' style='padding:2px 7px;font-size:12px' "
                     f"onclick=\"smxChart(this,'/api/chart?f={quote(x['farm'])}&a={quote(x['aid'])}&d=6&c={quote(x['t'])}')\">그래프</button></td>"
                     f"<td>{e(x['type'])}</td><td>{e(x['phase'])}</td></tr><tr class='smxc' style='display:none'><td colspan='5' class='smxcb'></td></tr>"
                     for x in r["events"][:150])
        evc = (f"<div class='card'><details><summary>건강 메시지 목록 ({len(r['events'])}건) — 그래프 = 카우톡 체온·활동·반추</summary>"
               f"<div class='scroll'><table class='tbl'><tr><th>시각</th><th>군</th><th>개체</th><th>메시지</th><th>구간</th></tr>{ev}</table></div></details></div>"
               if r["events"] else "")
        foot = (f"<div class='card'><details><summary>방법·주의</summary><ul class='sub'>" + "".join(f"<li>{e(c)}</li>" for c in CAUTION)
                + f"</ul></details><form method='post' action='/trial/{tid}/delete' onsubmit=\"return confirm('이 시험을 지울까요?')\">"
                f"<input type='hidden' name='csrf' value='{e(csrf)}'><button class='ghost' style='color:var(--bad)'>시험 삭제</button></form></div>")
        body = (f"<div class='top2'>{hdr}{summ}</div><div class='cols'>{''.join(cards)}</div>"
                + msg_card + rep + ani + evc + foot + COPY_JS + TIP_JS)
        return page(t.get("name") or "시험", body)

    def _file(tid: int, kind: str):
        user, csrf, t = own(tid)
        r = t.get("result")
        if not r or r.get("error"):
            abort(404)
        name = quote(f"비교시험_{t.get('name') or tid}_{r['computed'][:10]}.{kind}")
        if kind == "xlsx":
            data, mt = build_xlsx(t, r), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            data, mt = build_pptx(t, r), "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        return Response(data, mimetype=mt, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"})

    @app.get("/trial/<int:tid>/report.xlsx")
    def xt_xlsx(tid: int):
        return _file(tid, "xlsx")

    @app.get("/trial/<int:tid>/report.pptx")
    def xt_pptx(tid: int):
        return _file(tid, "pptx")


def _n(v):
    return "-" if v is None else f"{v:.2f}" if abs(v) < 100 else f"{v:.0f}"
