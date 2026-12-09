"""smaXtec 목장 모니터 '앱' — HTML 1개 파일(외부 연결 없음, 오프라인 동작).

일일 리포트(엑셀)·방문요약(엑셀)의 내용을 모든 목장에 대해 한 화면에서 봄.
- 탭: 요약표 · 목장별 · 7일추세 · 그룹행동 · 집단신호
- PC(넓은 화면): 왼쪽 목장 목록 + 오른쪽 목장 요약 / 휴대폰: 목록 → 상세
- reports/smaxtec_app.html 이 항상 최신본 (5_OPEN_APP.bat 로 열기)
"""
from __future__ import annotations

import json
from pathlib import Path

from .actions import guides, visible_guides  # noqa: F401
from .analysis import Analysis
from .normalize import AlertTypeMapper
from .pwa import write_pwa
from .trials_report import trial_payload
from .transition import INDICATORS
from .visit import KPI_TYPES, benchmarks, farm_payload


def build_dashboard(an: Analysis, mapper: AlertTypeMapper, out_path: Path) -> Path:
    bench = benchmarks(an)
    f0 = next(iter(an.farms), None)
    data = {
        "asOf": f"{an.as_of:%Y-%m-%d %H:%M}",
        "bench": {k: round(v, 1) for k, v in bench.items()} if bench else None,
        "kpiLabels": {c: mapper.label(c) for c in KPI_TYPES},
        "dates": [f"{d:%m/%d}" for d in sorted(f0.trend)] if f0 else [],
        "farms": [farm_payload(s, an, mapper, bench) for s in an.farms],
        "clusters": len(an.clusters),
        "tbench": {k: round(v, 1) for k, v in an.transition_bench.items()},
        "tInd": [[c, lbl] for c, lbl in INDICATORS],
        "months": f0.history.months if f0 and f0.history else [],
        "hbench": an.history_bench,
        "trials": [trial_payload(r) for r in getattr(an, "trials", [])],
        "guides": visible_guides(getattr(an, "show_dhi", False), getattr(an, "show_ph", False)),
        "showDhi": bool(getattr(an, "show_dhi", False)),
    }
    blob = json.dumps(data, ensure_ascii=False, default=str).replace("</", "<\\/")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    from .pwa import NAV_JS
    from .charts import CHART_JS
    html = (TEMPLATE.replace("__DATA__", blob).replace("__ASOF__", data["asOf"]).replace("__NAV_JS__", NAV_JS)
            .replace("__CHART_JS__", CHART_JS))
    out_path.write_text(html, encoding="utf-8")
    (out_path.parent / "smaxtec_app.html").write_text(html, encoding="utf-8")  # 항상 최신본
    write_pwa(html, out_path.parent / "app")   # 아이폰 홈 화면 앱(서버용)
    # 자동 업무지시(알림)용 판정 요약 — 서버 발송 작업이 읽음
    state = {"asOf": data["asOf"], "farms": [
        {k: f.get(k) for k in ("id", "name", "grade", "score", "reasons", "headline", "hl", "guides")}
        | {"animals": [{"label": a["label"], "types": a["types"]} for a in f["animals"][:3]],
           "checklist0": f["checklist"][0] if f["checklist"] else None,
           "cluster": f["cluster"]["text"] if f["cluster"] else ""} for f in data["farms"]]}
    (out_path.parent / "latest_state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    return out_path


TEMPLATE = r"""<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#173f66">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="목장모니터">
<link rel="manifest" href="manifest.webmanifest">
<link rel="apple-touch-icon" href="icon-180.png">
<title>smaXtec 목장 모니터</title>
<style>
:root{--bg:#eef1f5;--card:#fff;--ink:#111827;--sub:#4b5563;--mute:#6b7280;--line:#d9dee6;--navy:#173f66;--head:#173f66;
--accent:#2563eb;--urgent:#c62828;--high:#d9631e;--watch:#2f6fb0;--ok:#3f7d25;--chip:#e9eef5;--warn-bg:#fff3e0;--sel:#e3edf9;
--th:#f3f5f9;--heat:248,105,107;--shadow:0 1px 2px rgba(16,24,40,.06),0 1px 3px rgba(16,24,40,.05)}
@media (prefers-color-scheme:dark){:root{--bg:#0e131a;--card:#17202b;--ink:#eef2f6;--sub:#b3bfcc;--mute:#94a3b3;--line:#2c3846;
--navy:#8ec0f0;--head:#10243a;--accent:#7fb2e5;--chip:#223040;--warn-bg:#3a2a12;--sel:#1d2e42;--th:#1c2632;--heat:235,87,87;--shadow:none}}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.55 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Pretendard","Malgun Gothic",sans-serif;
word-break:keep-all;overflow-wrap:anywhere;-webkit-font-smoothing:antialiased}
header{position:sticky;top:0;z-index:5;background:var(--head);color:#fff;padding:12px 20px 0;
padding-top:max(12px,env(safe-area-inset-top));box-shadow:0 2px 6px rgba(0,0,0,.12)}
header .top{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:2px 12px;max-width:1680px;margin:0 auto}
header h1{white-space:nowrap;font-size:19px;font-weight:800;margin:0;letter-spacing:-.2px}
header .asof{font-size:13px;opacity:.92}header .asof a{color:#fff}
.tabs{display:flex;gap:2px;overflow-x:auto;margin:10px auto 0;max-width:1680px;scrollbar-width:none}
.tabs::-webkit-scrollbar{display:none}
.tabs button{flex:none;border:0;border-radius:10px 10px 0 0;padding:10px 16px;background:transparent;color:#fff;
opacity:.8;font-size:15px;font-weight:600;cursor:pointer}.tabs button:hover{opacity:1}
.tabs button.on{background:var(--bg);color:var(--navy);opacity:1;font-weight:800}
main{padding:16px 20px 48px;max-width:1680px;margin:0 auto}
.filters{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px}
.filters button{border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:999px;
padding:6px 13px;font-size:14px;font-weight:600;cursor:pointer}.filters button.on{background:var(--navy);border-color:var(--navy);color:#fff}
input[type=search]{width:100%;padding:10px 14px;border:1px solid var(--line);border-radius:10px;
background:var(--card);color:var(--ink);font-size:16px;margin-bottom:12px}
.split{display:grid;grid-template-columns:360px minmax(0,1fr);gap:22px;align-items:start}
.split aside{position:sticky;top:112px;max-height:calc(100vh - 124px);overflow:auto;padding-right:4px}
@media (max-width:900px){.split{display:block}.split aside{position:static;max-height:none;overflow:visible}
.split.has-detail aside{display:none}.split:not(.has-detail) section{display:none}}
@media (min-width:901px){.back{display:none}}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:13px 15px;margin-bottom:10px;
border-left:6px solid var(--g);cursor:pointer;box-shadow:var(--shadow)}.card.sel{background:var(--sel);border-color:var(--accent)}
.card:hover{border-color:var(--accent)}
.row{display:flex;justify-content:space-between;align-items:center;gap:8px}
.name{font-weight:800;font-size:17px}.badge{font-size:13px;font-weight:800;color:#fff;background:var(--g);
border-radius:7px;padding:3px 9px;white-space:nowrap}.badge.lg{font-size:16px;padding:6px 14px;border-radius:9px}
.meta{color:var(--sub);font-size:14px;margin-top:3px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.chip{background:var(--chip);border-radius:7px;
padding:3px 9px;font-size:13px;font-weight:500}
.g-긴급{--g:var(--urgent)}.g-우선{--g:var(--high)}.g-관찰{--g:var(--watch)}.g-정상{--g:var(--ok)}
h2{font-size:18px;font-weight:800;margin:26px 0 10px;color:var(--navy);padding-left:10px;border-left:4px solid var(--accent);line-height:1.3}
h2 small{font-size:14px;font-weight:500;color:var(--sub);margin-left:4px}
.back{border:0;background:none;color:var(--navy);font-size:16px;font-weight:700;padding:4px 0;margin-bottom:8px;cursor:pointer}
.big{font-size:25px;font-weight:800;letter-spacing:-.3px}
.fhead{display:flex;justify-content:space-between;align-items:center;gap:12px;background:var(--card);border:1px solid var(--line);
border-left:8px solid var(--g);border-radius:14px;padding:14px 18px;box-shadow:var(--shadow)}
.sumbar{font-size:16px;padding:14px 18px;border-left:6px solid var(--accent)}
/* 모니터형 배치: 넓은 화면에서 블록을 좌우 2단(아주 넓으면 3단)으로 */
.dg{display:grid;grid-template-columns:minmax(0,1fr);gap:0 22px;align-items:start}
.blk{min-width:0}.blk>h2:first-child{margin-top:22px}
@media (min-width:1360px){.dg{grid-template-columns:repeat(2,minmax(0,1fr))}.blk.wide{grid-column:1/-1}}
.cgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:0 14px;align-items:start}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:9px 4px;text-align:center;box-shadow:var(--shadow)}
.kpi b{display:block;font-size:24px;font-weight:800;line-height:1.25;color:var(--mute)}.kpi.hot b{color:var(--urgent)}
.kpi span{display:block;font-size:13px;font-weight:700;color:var(--ink)}.kpi small{font-size:12px;color:var(--sub)}
.box{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 15px;box-shadow:var(--shadow)}
.warn{background:var(--warn-bg)}
ul.hl{margin:0;padding-left:20px}ul.hl li{margin:5px 0;font-size:16px}
.scroll{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:12px;box-shadow:var(--shadow)}
.tbl{width:100%;border-collapse:collapse;font-size:14.5px}
.tbl th,.tbl td{padding:8px 9px;border-bottom:1px solid var(--line);text-align:center;white-space:nowrap}
.tbl th{color:var(--ink);font-weight:700;font-size:13px;background:var(--th);position:sticky;top:0}
.tbl tr:last-child td{border-bottom:0}
.td{display:flex;gap:8px;align-items:flex-start;margin-top:9px;font-size:15px}.td .tl{flex:none;width:62px;color:var(--sub);font-size:13px;font-weight:700;padding-top:2px}
.td .chip{margin:0 3px 3px 0;display:inline-block}.tcs{flex:1;min-width:0}
.af .afl{font-size:13px;font-weight:700;color:var(--sub);margin:10px 0 3px}.af .afl:first-child{margin-top:0}
button.ch,a.ch{border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:999px;padding:6px 13px;font-size:14px;font-weight:600;cursor:pointer;margin:2px 2px 0 0;display:inline-block}
button.ch.on{background:var(--navy);color:#fff;border-color:var(--navy)}
input.afi,select.afi{border:1px solid var(--line);border-radius:8px;padding:6px 9px;font-size:14px;background:var(--card);color:var(--ink);min-width:0}
td.few{opacity:.5}
small.cn{color:var(--sub);font-size:12px;font-weight:400}
details.gd{background:var(--card);border:1px solid var(--line);border-radius:12px;margin-bottom:8px;box-shadow:var(--shadow)}
details.gd summary{padding:12px 14px;cursor:pointer;font-weight:800;font-size:16px}details.gd[open] summary{border-bottom:1px solid var(--line)}
.gs{padding:10px 14px 6px;font-size:15px}.gs ul{margin:3px 0 12px;padding-left:20px}.gs li{margin:3px 0}
.gs .gref{font-size:13px;color:var(--sub);margin:0 0 8px}
.gs b.h1,.gs .h1{color:var(--navy)}.gs .h2{color:var(--ok)}.gs .h3{color:var(--urgent)}
.tbl td.l,.tbl th.l{text-align:left}.tbl td.wrap{white-space:normal;text-align:left;min-width:180px}
.tbl tr.click{cursor:pointer}.tbl tr.click:hover td{background:var(--sel)}
.tbl th.sort{cursor:pointer}.tbl th.sort:after{content:" ↕";opacity:.4}
.tbl .stick{position:sticky;left:0;background:var(--card);z-index:1;font-weight:700}
.tbl tr.tot td{font-weight:800;background:var(--chip)}
.neg{color:var(--urgent);font-weight:800}.flag{color:var(--urgent);font-size:13px;font-weight:600}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--g);margin-right:6px}
label.ck{display:flex;gap:10px;align-items:flex-start;padding:10px 0;border-bottom:1px solid var(--line)}
label.ck:last-child{border-bottom:0}
label.ck input{width:21px;height:21px;margin-top:2px;flex:none}label.ck b{display:block;font-size:15px}
label.ck span{font-size:14px;color:var(--sub)}
textarea{width:100%;min-height:96px;border:1px solid var(--line);border-radius:10px;padding:10px;
background:var(--card);color:var(--ink);font-size:15px;font-family:inherit}
.foot{color:var(--sub);font-size:12px;margin-top:28px;text-align:center}
.empty{color:var(--sub);text-align:center;padding:30px 0;font-size:15px}
.placeholder{color:var(--sub);text-align:center;padding:80px 0;font-size:16px}
.note{color:var(--sub);font-size:13.5px;margin:8px 2px;line-height:1.5}
/* 메뉴: PC 위쪽 탭 4개, 휴대폰 아래쪽 고정 메뉴 */
.tabs .nb{display:inline-block;min-width:20px;padding:0 6px;margin-left:4px;border-radius:999px;background:var(--urgent);color:#fff;font-size:12px;line-height:20px;text-align:center}
.subnav{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 14px}.subnav::-webkit-scrollbar{display:none}
.subnav button{flex:none;border:1.5px solid var(--line);background:var(--card);color:var(--ink);border-radius:999px;padding:8px 15px;font-size:15px;font-weight:700;cursor:pointer}
.subnav button.on{background:var(--navy);border-color:var(--navy);color:#fff}.subnav b{color:var(--urgent)}.subnav button.on b{color:#ffd0d0}
a.mlink{display:block;text-decoration:none;color:inherit;border-left-color:var(--accent);padding:18px}
.bnav{display:none}
@media (max-width:900px){
 header .tabs{display:none}header{padding-bottom:10px}
 .bnav{display:flex;position:fixed;left:0;right:0;bottom:0;z-index:20;background:var(--card);border-top:1px solid var(--line);
  padding:4px 4px max(4px,env(safe-area-inset-bottom));box-shadow:0 -2px 10px rgba(0,0,0,.08)}
 .bnav button{flex:1;position:relative;border:0;background:none;color:var(--sub);display:flex;flex-direction:column;align-items:center;gap:2px;padding:6px 0 4px;font-size:12.5px;font-weight:700;cursor:pointer}
 .bnav svg{width:25px;height:25px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
 .bnav circle{fill:currentColor;stroke:none}
 .bnav button.on{color:var(--navy)}
 .bnav i{position:absolute;top:2px;left:calc(50% + 8px);font-style:normal;min-width:18px;padding:0 5px;border-radius:999px;background:var(--urgent);color:#fff;font-size:11px;line-height:18px}
 main{padding-bottom:calc(84px + env(safe-area-inset-bottom))}
 .split aside{top:auto}
}
.hlx{display:grid;gap:10px}.hli{display:flex;gap:10px;align-items:flex-start}
.hli .tg{flex:none;min-width:68px;text-align:center;font-size:13px;font-weight:800;border-radius:7px;padding:3px 8px;margin-top:1px;background:var(--chip);color:var(--ink)}
.hli.lv-bad .tg{background:var(--urgent);color:#fff}.hli.lv-warn .tg{background:#fde7c8;color:#8a4b00}.hli.lv-ok .tg{background:#dcefd3;color:#2f6a1c}
.hli b{font-size:16.5px;font-weight:800}.hli .ac{font-size:15px;color:var(--navy);font-weight:600;margin-top:1px}
@media (prefers-color-scheme:dark){.hli.lv-warn .tg{background:#5a3b12;color:#ffd9a8}.hli.lv-ok .tg{background:#24401b;color:#bfe3b0}}
/* 자세히 보기: 접힘 칸(닫힌 칸은 타일처럼 2~3열, 연 칸은 전체 폭) */
h2.more{margin-top:30px}
.sd{display:grid;grid-template-columns:minmax(0,1fr);gap:10px;align-items:start}
@media (min-width:760px){.sd{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (min-width:1500px){.sd{grid-template-columns:repeat(3,minmax(0,1fr))}}
details.sec{background:var(--card);border:1px solid var(--line);border-radius:12px;box-shadow:var(--shadow);min-width:0}
details.sec[open]{grid-column:1/-1;border-color:var(--accent)}
details.sec>summary{list-style:none;cursor:pointer;padding:13px 16px;display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 10px}
details.sec>summary::-webkit-details-marker{display:none}
details.sec>summary b{font-size:16.5px;font-weight:800;color:var(--navy)}
details.sec>summary:before{content:"▸";color:var(--sub);margin-right:2px}details.sec[open]>summary:before{content:"▾"}
details.sec .hint{font-size:14px;color:var(--sub)}
details.sec[open]>summary{border-bottom:1px solid var(--line)}
.sb{padding:12px 14px 14px}.sb>h2:first-child{margin-top:4px}
.recs{display:grid;gap:8px;margin-top:10px}
.rec{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}.rec.due{border-left:5px solid var(--urgent)}
.rh{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}.rh b{font-size:15.5px}.rt{flex:1 1 160px;font-weight:600;min-width:0}
.rx{border:0;background:none;color:var(--sub);font-size:20px;line-height:1;cursor:pointer;padding:0 4px;margin-left:auto}
.ra{margin:4px 0 6px;font-size:15px}.recs{margin-top:4px}details.add>summary{color:var(--navy)}.rr{display:flex;flex-wrap:wrap;align-items:center;gap:4px}.rr .ch{margin:0}.rn{font-size:13px;margin-left:4px}
@media (max-width:600px){html,body{font-size:15.5px}main{padding:12px 14px 40px}header{padding-left:14px;padding-right:14px}
.big{font-size:22px}h2{font-size:17px}.tbl{font-size:14px}.tbl th,.tbl td{padding:7px 7px}.fhead{padding:12px 14px}
.cgrid{grid-template-columns:minmax(0,1fr)}}
</style></head>
<body>
<header><div class="top"><h1>smaXtec 목장 모니터</h1><div class="asof">기준 __ASOF__ · 최근 24시간<!--CLOUD_NAV--></div></div>
<nav class="tabs" id="tabs"></nav></header>
<main id="app"></main>
<nav class="bnav" id="bnav"></nav>
<script>
const D = __DATA__;
/* 메뉴 = 4개(오늘·목장·분석·더보기). 분석 안에서 7가지 표를 칩으로 고름. 휴대폰은 아래쪽 고정 메뉴 */
const ICON = {
 today:'<path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
 farm:'<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r="1.4"/><circle cx="3.5" cy="12" r="1.4"/><circle cx="3.5" cy="18" r="1.4"/>',
 ana:'<path d="M4 20V10M10 20V4M16 20v-8M22 20H2"/>',
 more:'<circle cx="5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="19" cy="12" r="1.6"/>'};
const ANA = [["sum","요약표"],["trend","7일 추세"],["hist","누적·월별"],["tr","전환기"],["beh","그룹 행동"],["clu","집단신호"],["trial","투입 비교"]];
const NAV = [["today","오늘"],["farm","목장"],["ana","분석"],...(window.SMX_CLOUD?[["more","더보기"]]:[])];
const navOf = t => ANA.some(a=>a[0]==t) ? "ana" : t;
const TABS = [["today","오늘 할 일"],["sum","요약표"],["farm","목장별"],["trend","7일추세"],["hist","누적·월별"],["tr","전환기"],["trial","투입비교"],["beh","그룹행동"],["clu","집단신호"]];
const KPI = Object.keys(D.kpiLabels);
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const sgn = v => v==null ? "-" : (v>0?"+":"")+v;
const day = D.asOf.slice(0,10);
// 클라우드 앱이면 서버가 window.SMX_CLOUD 를 넣어 줌 → 메모·체크리스트를 모든 기기에 동기화
const CLOUD = window.SMX_CLOUD || null;
const NOTE_KEY = /^(memo:[\w.-]+|ck:[\w.-]+:\d{4}-\d{2}-\d{2}|act:[\w.-]+:[\w-]+)$/;
const syncT = {};
function pushNote(k, v){
  if(!CLOUD || !NOTE_KEY.test(k)) return;
  clearTimeout(syncT[k]);
  syncT[k] = setTimeout(() => {
    fetch("/api/notes", {method:"POST", credentials:"same-origin",
      headers:{"Content-Type":"application/json", "X-CSRF":CLOUD.csrf}, body: JSON.stringify({key:k, value:v})})
      .then(r => { const e=document.getElementById("syncst"); if(e) e.textContent = r.ok ? "모든 기기에 저장됨" : "저장 실패 — 다시 로그인해 주세요"; })
      .catch(() => { const e=document.getElementById("syncst"); if(e) e.textContent = "오프라인 — 연결되면 다시 입력해 주세요"; });
  }, 700);
}
const store = { get(k){ try { return JSON.parse(localStorage.getItem(k)); } catch(e){ return null; } },
                set(k,v){ try { localStorage.setItem(k, JSON.stringify(v)); } catch(e){} pushNote(k, v); } };
const st = Object.assign({ tab:"sum", grade:"전체", q:"", cat:"건강 전체", sortK:null, sortD:1, behAll:false },
                         store.get("ui") || {});
st.q = "";
if(!location.hash) st.tab = "today";   // 앱을 열면 항상 '오늘 할 일'부터
const save = () => store.set("ui", {tab:st.tab, lastAna:st.lastAna, grade:st.grade, cat:st.cat, behAll:st.behAll, hcat:st.hcat, hunit:st.hunit});
const heat = (v, mx) => v ? `background:rgba(var(--heat),${Math.min(.85, .12 + .73*v/Math.max(1,mx))})` : "";
// 검색창: 검색창 자체는 절대 다시 만들지 않고 그 아래 목록(#qlist)만 바꿈
//  → 휴대폰 한글 키보드(조합 신호를 안 보내는 경우 포함)에서도 자음·모음이 끊기지 않음
const qwrap = h => { const i = h.indexOf('<input type="search"'); if(i < 0) return h;
  const j = h.indexOf('>', i) + 1; return h.slice(0, j) + '<div id="qlist">' + h.slice(j) + '</div>'; };
function qIn(e, el){
  st.q = el.value;
  const box = document.getElementById("qlist");
  if(!box){ return; }
  const tmp = document.createElement("div");
  tmp.innerHTML = viewHtml();
  const nl = tmp.querySelector("#qlist");
  if(nl) box.innerHTML = nl.innerHTML;
}
const go = id => { location.hash = "f=" + encodeURIComponent(id); };

function bars(tr){
  if(!tr.length) return "";
  const w=320,h=90,mx=Math.max(1,...tr.map(x=>x.n)),bw=w/tr.length;
  return `<svg viewBox="0 0 ${w} ${h+16}" width="100%" style="max-width:440px;display:block" role="img" aria-label="건강알림 7일 추세">`+
  tr.map((x,i)=>{ const bh=x.n/mx*(h-14); return `<rect x="${i*bw+6}" y="${h-bh}" width="${bw-12}" height="${bh}" rx="3"
  fill="var(--navy)" opacity="${i==tr.length-1?1:.55}"/><text x="${i*bw+bw/2}" y="${h-bh-3}" font-size="11"
  text-anchor="middle" fill="currentColor">${x.n}</text><text x="${i*bw+bw/2}" y="${h+13}" font-size="10"
  text-anchor="middle" fill="currentColor" opacity=".7">${x.d}</text>`; }).join("")+"</svg>";
}

/* ───── 요약표 ───── */
function sumTab(){
  const cols = [["rank","순위"],["grade","등급"],["name","목장"],["herd","센서두수"],
    ...KPI.map(k=>[k, D.kpiLabels[k]]),["h","건강알림 두수"],["ha","참고:건수"],["per100","100두당"],["d1","전일"],["d7","7일평균"],
    ["surge","급증"],["clu","집단"],["score","점수"]];
  let rows = D.farms.map((f,i)=>({f, rank:i+1, grade:f.grade, name:f.name, herd:f.herd??0, ...f.row.c, h:f.health_d0,
    ha:f.health_events, per100:f.row.per100??0, d1:f.health_d1, d7:f.health_7d??0, surge:f.surge?1:0,
    clu:f.row.cluster_n, score:f.score}));
  if(st.q) rows = rows.filter(r=>r.name.includes(st.q));
  if(st.grade!=="전체") rows = rows.filter(r=>st.grade==="방문" ? ["긴급","우선"].includes(r.grade) : r.grade===st.grade);
  if(st.sortK){ const k=st.sortK; rows.sort((a,b)=>(typeof a[k]=="string"?a[k].localeCompare(b[k]):a[k]-b[k])*st.sortD); }
  const mx = {}; KPI.forEach(k=>mx[k]=Math.max(1,...D.farms.map(f=>f.row.c[k])));
  return `${gradeFilter()}<input type="search" placeholder="목장 검색" value="${esc(st.q)}" oninput="qIn(event,this)">
  <div class="scroll"><table class="tbl"><tr>${cols.map(([k,l])=>`<th class="sort ${k=='name'?'l stick':''}" onclick="sortBy('${k}')">${l}</th>`).join("")}</tr>
  ${rows.map(r=>`<tr class="click g-${r.grade}" onclick="go('${r.f.id}')"><td>${r.rank}</td><td><span class="badge">${r.grade}</span></td>
   <td class="l stick"><b>${esc(r.name)}</b></td><td>${r.f.herd??"-"}</td>
   ${KPI.map(k=>`<td style="${heat(r[k],mx[k])}">${r[k]}</td>`).join("")}
   <td><b>${r.h}</b></td><td>${r.ha}</td><td>${r.f.row.per100??"-"}</td><td>${r.d1}</td><td>${r.f.health_7d??"-"}</td>
   <td>${r.surge?'<span class="neg">▲</span>':""}</td><td>${r.clu?`<span class="neg">${r.clu}두</span>`:""}</td><td><b>${r.score}</b></td></tr>`).join("")}
  </table></div><div class="note">행을 누르면 목장 요약으로 이동 · 제목을 누르면 정렬</div>`;
}
function sortBy(k){ st.sortD = st.sortK===k ? -st.sortD : (["name","grade"].includes(k)?1:-1); st.sortK=k; render(); }
function gradeFilter(){
  const c={}; D.farms.forEach(f=>c[f.grade]=(c[f.grade]||0)+1);
  const g=[["전체",`전체 ${D.farms.length}`],["방문",`방문(긴급·우선) ${(c["긴급"]||0)+(c["우선"]||0)}`],
    ["긴급",`긴급 ${c["긴급"]||0}`],["우선",`우선 ${c["우선"]||0}`],["관찰",`관찰 ${c["관찰"]||0}`],["정상",`정상 ${c["정상"]||0}`]];
  return `<div class="filters">${g.map(([k,l])=>`<button class="${st.grade==k?'on':''}" onclick="st.grade='${k}';save();render()">${l}</button>`).join("")}</div>`;
}

/* ───── 목장별 ───── */
function farmList(selId){
  let fs = D.farms.filter(f => st.grade=="전체" || (st.grade=="방문" ? ["긴급","우선"].includes(f.grade) : f.grade==st.grade));
  if(st.q) fs = fs.filter(f => f.name.includes(st.q));
  return qwrap(`<input type="search" placeholder="목장 검색" value="${esc(st.q)}" oninput="qIn(event,this)">${gradeFilter()}
  ${fs.length ? fs.map(f => `<div class="card g-${f.grade} ${f.id==selId?'sel':''}" onclick="go('${f.id}')">
    <div class="row"><div class="name">${esc(f.name)}</div><span class="badge">${f.grade} ${f.score}</span></div>
    <div class="meta">건강알림 <b>${f.health_d0}</b>두 · 전일 ${f.health_d1}두${f.herd?` · ${f.herd}두`:""}${f.stale?" · ⚠지연":""}</div>
    ${f.reasons.length?`<div class="chips">${f.reasons.slice(0,3).map(r=>`<span class="chip">${esc(r)}</span>`).join("")}</div>`:""}
  </div>`).join("") : `<div class="empty">해당 목장 없음</div>`}`);
}
function farmTab(id){
  return `<div class="split ${id?'has-detail':''}"><aside>${farmList(id)}</aside>
  <section>${id ? detail(id) : `<div class="placeholder">왼쪽에서 목장을 선택하세요</div>`}</section></div>`;
}
/* 목장 상세: 첫 화면 = 판단에 꼭 필요한 4칸, 나머지는 제목만 보이는 접힘 칸(연 칸은 기억) */
let SO = {}; try{ SO = JSON.parse(localStorage.getItem("smx-sec")||"{}"); }catch(e){}
function secT(el){ const k=el.dataset.k; if(!!SO[k]===el.open) return; SO[k]=el.open; try{ localStorage.setItem("smx-sec", JSON.stringify(SO)); }catch(e){} }
function secOpen(k){ SO[k]=true; try{ localStorage.setItem("smx-sec", JSON.stringify(SO)); }catch(e){} }
const splitH2 = h => { const m=(h||"").match(/^\s*<h2>([\s\S]*?)<\/h2>/); if(!m) return {hint:"", body:h||""};
  const sm=m[1].match(/<small[^>]*>([\s\S]*?)<\/small>/); return {hint: sm?sm[1]:"", body:h.slice(m[0].length)}; };
function detail(id){
  const f = D.farms.find(x => x.id == id); if(!f) return `<div class="empty">목장을 찾을 수 없음</div>`;
  const ck = store.get(`ck:${f.id}:${day}`) || {}, memo = store.get(`memo:${f.id}`) || "";
  const cats = Object.keys(f.trend_types), mxT = Math.max(1,...cats.filter(c=>c!="건강 전체").flatMap(c=>f.trend_types[c]));
  const B = (title, body, cls="") => `<section class="blk ${cls}"><h2>${title}</h2>${body}</section>`;
  const S = (k, title, hint, body) => `<details class="sec" data-k="${k}"${SO[k]?" open":""} ontoggle="secT(this)" id="sec-${k}">
    <summary><b>${title}</b>${hint?`<span class="hint">${hint}</span>`:""}</summary><div class="sb">${body}</div></details>`;
  const trials = D.trials.filter(t=>t.farm_id==f.id);
  const gids = f.guides||[], acts = actsOf(f.id), pend = acts.filter(needResult).length;
  const ANI = 6, hot = f.counts.filter(c=>c.n24);
  const gflag = f.groups.filter(g=>g.flags.length && !g.flags.includes("데이터 불완전(판정 제외)"));
  const hs = splitH2(histSection(f)), ts = splitH2(trSection(f)), ds = D.showDhi ? splitH2(dhiSection(f)) : null;
  const aniRows = xs => xs.map(a=>`<tr><td class="l"><b>${esc(a.label)}</b></td><td><b>${a.n}</b></td><td class="wrap">${esc(a.types)}</td><td>${a.last}</td></tr>`).join("");
  const aniHead = `<tr><th class="l">개체</th><th>알림</th><th class="l">알림 종류</th><th>마지막</th></tr>`;
  return `<button class="back" onclick="location.hash='';">‹ 목록</button>
  <div class="fhead g-${f.grade}"><div><div class="big">${esc(f.name)}</div>
  <div class="meta">센서 ${f.herd??"-"}두 · 마지막 수집 ${f.last_ok??"없음"}${f.stale?" · <b class='neg'>⚠데이터 지연</b>":""}</div></div>
  <span class="badge lg">${f.grade} · ${f.score}점</span></div>
  <div class="dg">
  ${B("핵심 요약", `<div class="box hlx">${(f.hl||[]).length?f.hl.map(h=>`<div class="hli lv-${h.lv}"><span class="tg">${esc(h.tag)}</span><div><b>${esc(h.text)}</b>${h.act?`<div class="ac">→ ${esc(h.act)}</div>`:""}</div></div>`).join("")
     :`<ul class="hl">${f.headline.map(h=>`<li>${esc(h)}</li>`).join("")}</ul>`}</div>`)}
  ${B("알림 현황 <small>24시간 두수</small>", `<div class="kpis">${(hot.length?hot:f.counts.slice(0,4)).map(c=>`<div class="kpi${c.n24?' hot':''}"><span>${esc(c.label)}</span><b>${c.n24}</b><small>72h ${c.n72}</small></div>`).join("")}</div>
  <div class="note">건강알림 24h <b>${f.health_d0}두</b> · 전일 ${f.health_d1}두 · 7일평균 ${f.health_7d??"-"}두${f.surge?" · <b class='neg'>급증</b>":""}${hot.length<f.counts.length?` · 0두 항목 ${f.counts.length-hot.length}개 숨김`:""}</div>`)}
  ${B(`지금 할 조치 <small>해당 신호 ${gids.length}개</small>`, gids.length
     ? gids.slice(0,3).map(id=>guideBox(id)).join("") + (gids.length>3?`<details class="gd"><summary style="color:var(--sub)">신호 ${gids.length-3}개 더 보기</summary><div class="gs">${gids.slice(3).map(id=>guideBox(id)).join("")}</div></details>`:"")
     : `<div class="box empty" style="padding:16px 0">지금 해당하는 신호 없음</div>`)}
  ${B(`확인할 개체 <small>72시간 · ${f.animals.length}두</small>`, f.animals.length?`<div class="scroll"><table class="tbl">${aniHead}${aniRows(f.animals.slice(0,ANI))}</table></div>
     ${f.animals.length>ANI?`<details class="gd" style="margin-top:8px"><summary style="color:var(--sub)">나머지 ${f.animals.length-ANI}두 보기</summary><div class="scroll" style="border:0">
     <table class="tbl">${aniRows(f.animals.slice(ANI))}</table></div></details>`:""}`
     :`<div class="box empty" style="padding:16px 0">해당 개체 없음</div>`)}
  </div>
  <h2 class="more">자세히 보기 <small>눌러서 펼치기 · 펼친 칸은 다음에도 열려 있음</small></h2>
  <div class="sd">
  ${S("act", "담당자·조치 기록", `${ctOf(f.id).length?`담당자 ${ctOf(f.id).length}명`:"담당자 미등록"} · 기록 ${acts.length}건${pend?` · <b class="neg">결과 입력 ${pend}건</b>`:""}`, ctSection(f)+actSection(f))}
  ${S("trend", "7일 추세", `7일 건강알림 ${f.trend_total["건강 전체"]??"-"}두`, `<div class="scroll"><table class="tbl"><tr><th class="l">구분</th>${D.dates.map(d=>`<th>${d}</th>`).join("")}<th>7일 두수</th></tr>
    ${cats.map(c=>`<tr class="${c=='건강 전체'?'tot':''}"><td class="l">${esc(c)}</td>${f.trend_types[c].map(v=>`<td style="${c=='건강 전체'?'':heat(v,mxT)}">${v||""}</td>`).join("")}
     <td><b>${f.trend_total[c]}</b></td></tr>`).join("")}</table></div>
    <div class="box" style="margin-top:8px">${bars(f.trend)}<div class="note">막대 = 건강알림 두수(일별, 같은 개체 반복은 1두)</div></div>`)}
  ${S("beh", "그룹 행동·우군 그래프", gflag.length?`<b class="neg">이상 ${gflag.length}그룹</b>`:`${f.groups.length}그룹 · 이상 없음`,
    (f.groups.length?`<div class="scroll"><table class="tbl"><tr><th class="l">그룹</th><th>두수</th><th>반추(분)</th><th>7일평균</th><th>Δ반추</th><th>누운시간(h)</th><th>Δ누운</th><th>누워반추%</th><th class="l">판정</th></tr>
    ${f.groups.map(g=>`<tr><td class="l"><b>${esc(g.name)}</b></td><td>${g.n??""}</td><td><b>${g.rum??"-"}</b></td><td>${g.rum7??"-"}</td>
    <td class="${g.drum<0?'neg':''}">${sgn(g.drum)}</td><td>${g.lying_h??"-"}</td><td>${sgn(g.dlying)}</td><td>${g.share??"-"}</td>
    <td class="wrap flag">${g.flags.map(esc).join(", ")}</td></tr>`).join("")}
    </table></div>${D.bench?`<div class="note">비교 기준(담당목장 착유그룹 ${D.bench.n}개 중앙값): 반추 ${Math.round(D.bench.rum)}분 · 누운 시간 ${D.bench.lying_h}h · 누워반추 ${Math.round(D.bench.rum_lying_share)}%</div>`:""}`
    :`<div class="empty">행동 데이터 없음</div>`)+
    (CLOUD?`<div class="row" style="justify-content:flex-start;margin-top:8px"><button type="button" class="ch on" onclick="smxHerd(this,'${esc(f.id)}')">📈 우군별 그래프 — 반추·체온·음수·활동</button></div>${smxHerdBox(esc(f.id))}`:""))}
  ${f.cluster?S("clu", "집단신호", `<b class="neg">${f.cluster.n}두</b> · ${f.cluster.from} ~ ${f.cluster.to}`, `<div class="box warn">${esc(f.cluster.text)}
    <div class="meta">개체: ${f.cluster.animals.map(esc).join(", ")} · 의심 신호(진단 아님)</div></div>`):""}
  ${S("a24", "최근 24시간 알림", `${f.alerts24.length}건`, f.alerts24.length?`<div class="scroll" style="max-height:420px;overflow:auto"><table class="tbl"><tr><th>발생</th><th class="l">개체</th><th class="l">알림</th><th>상태</th></tr>
    ${f.alerts24.map(a=>`<tr><td>${a.t}</td><td class="l"><b>${esc(a.animal)}</b></td><td class="l">${esc(a.type)}</td><td>${esc(a.status)}</td></tr>`).join("")}</table></div>`
    :`<div class="empty">없음</div>`)}
  ${S("ck", "현장 점검 체크리스트", `${f.checklist.length}항목 · 오늘 ${Object.values(ck).filter(Boolean).length}개 확인`, `<div class="box">${f.checklist.map((c,i)=>`<label class="ck"><input type="checkbox" ${ck[i]?"checked":""}
    onchange="tick('${f.id}',${i},this.checked)"><div><b>${esc(c.topic)}</b><span>${esc(c.text)}</span></div></label>`).join("")}</div>`)}
  ${f.hist?S("hist", "누적·월별 알림", hs.hint, hs.body):""}
  ${f.transition?S("tr", "전환기 성적", ts.hint, ts.body):""}
  ${ds?S("dhi", "검정성적·경제성", ds.hint, ds.body):""}
  ${trials.length?S("trial", "투입 전후 비교", `${trials.length}건`, trials.map(trialCard).join("")):""}
  ${S("memo", "자유 메모", memo?esc(memo.slice(0,30))+(memo.length>30?"…":""):"없음", `<textarea placeholder="농장주 의견·조치·다음 방문 (${CLOUD?"휴대폰·PC 모두에 자동 저장":"이 기기에만 저장"})" oninput="store.set('memo:${f.id}',this.value)">${esc(memo)}</textarea>
    <div class="note" id="syncst">${CLOUD?"휴대폰·PC 모두에 자동 저장됩니다":"이 기기에만 저장됩니다"}</div>`)}
  </div>
  <details class="gd" style="margin-top:14px"><summary style="color:var(--sub);font-weight:600">조치 가이드 전체·엑셀</summary><div class="gs">${guideSection([])}</div></details>
  <div class="foot">센서 알림·행동지표 기반 선별 자료(진단 아님) · 목장 데이터 외부 공유 금지</div>`;
}
const GD = Object.fromEntries((D.guides||[]).map(g=>[g.id,g]));
const flagGuide = x => x.startsWith("누운 시간")?"lying":x.startsWith("함께 눕기")?"sync":x.startsWith("반추")?"group_rum":null;
const gList = (cls, t, xs) => xs.length?`<b class="${cls}">${t}</b><ul>${xs.map(x=>`<li>${esc(x)}</li>`).join("")}</ul>`:"";
function guideBox(id, open){ const g=GD[id]; if(!g) return "";
  return `<details class="gd"${open?" open":""}><summary>${esc(g.title)}</summary><div class="gs">
  ${gList("h1","① 먼저 확인",g.check)}${gList("h2","② 바로 할 조치 (사양·환경)",g.act)}${gList("h3","③ 수의사 연락 기준",g.vet)}
  ${(g.ref||[]).length?`<div class="gref"><b>근거</b> ${g.ref.map(esc).join(" · ")}</div>`:""}</div></details>`; }
function guideSection(ids){
  const rest = (D.guides||[]).filter(g=>!ids.includes(g.id));
  return `${ids.length?ids.map(id=>guideBox(id)).join(""):rest.map(g=>guideBox(g.id)).join("")}
  ${ids.length&&rest.length?`<details class="gd"><summary style="color:var(--sub)">다른 알림 조치 가이드 보기 (${rest.length})</summary><div class="gs">${rest.map(g=>guideBox(g.id)).join("")}</div></details>`:""}
  ${CLOUD?`<div class="row" style="justify-content:flex-start;margin-top:6px"><a class="ch" href="/admin/guides.xlsx" style="text-decoration:none">조치 가이드 엑셀 받기</a><span class="note" style="margin:0 0 0 6px">고친 엑셀은 관리자가 계정 → '조치 가이드 편집'에서 올림</span></div>`:""}
  <div class="note">센서 알림은 의심 신호(진단 아님) · [문헌] = 논문·공식 지침 근거, [관행] = 현장 경험 기준(목장마다 조정) · 약품 사용·치료는 반드시 수의사 진료·처방에 따름</div>`; }
/* ───── 담당자(딜러·판매과장)·업무지시 문자 ───── */
let CT = {};          // {목장ID: [{role,name,phone}]}
const CTE = {};       // 수정 중인 목장
let SENT = null;   // 오늘 보낸 업무요청(클라우드)
function loadSent(){ if(!CLOUD) return; fetch("/api/dispatches",{credentials:"same-origin"}).then(r=>r.ok?r.json():{items:[]})
  .then(d=>{ SENT=d.items||[]; if(st.tab=="today" && document.activeElement?.tagName!=="INPUT") keepY(()=>{}); }).catch(()=>{}); }
function sentSection(){
  if(!CLOUD || !SENT || !SENT.length) return "";
  return `<h2>오늘 보낸 업무요청 (자동 알림 ${SENT.length}건)</h2>${SENT.map(x=>`<div class="box" style="margin-bottom:6px">
   <div class="row"><div><b>${esc(x.name)}</b> <small class="cn">${x.slot=="am"?"08시":"14시"}</small></div>
    ${x.devices?(x.delivered?'<span class="chip">알림 전달됨</span>':'<span class="chip neg">전달 실패</span>'):'<span class="chip neg">알림 미설정 — 직접 연락 필요</span>'}</div>
   <div class="chips">${x.farms.map(f=>`<span class="chip">${f.acked?"✓ ":""}${esc(f.name)} ${esc(f.grade)}${f.note?" "+esc(f.note):""}${f.acked?" · 완료 보고":""}</span>`).join("")}</div>
   <details style="margin-top:4px"><summary class="cn" style="cursor:pointer">보낸 내용 보기</summary><pre style="white-space:pre-wrap;font-size:13px;margin:6px 0 0">${esc(x.text)}</pre></details></div>`).join("")}`;
}
function loadCT(){
  if(CLOUD){ fetch("/api/contacts",{credentials:"same-origin"}).then(r=>r.ok?r.json():{}).then(d=>{ CT=d||{}; if(document.activeElement?.tagName!=="INPUT") keepY(()=>{}); }).catch(()=>{}); }
  else { try { for(const f of D.farms){ const v=store.get("ct:"+f.id); if(v) CT[f.id]=v; } } catch(e){} }
}
const ctOf = fid => CT[fid] || [];
function ctEdit(fid){ CTE[fid] = ctOf(fid).map(x=>({...x})); if(!CTE[fid].length) CTE[fid].push({role:"딜러",name:"",phone:""}); keepY(()=>{}); }
function ctAdd(fid){ (CTE[fid]=CTE[fid]||[]).push({role:"판매과장",name:"",phone:""}); keepY(()=>{}); }
function ctSave(fid){
  const items = (CTE[fid]||[]).filter(x=>x.name.trim()||x.phone.trim());
  items.forEach(x=>{ let d=x.phone.replace(/\D/g,""); if(/^82\d{9,10}$/.test(d)) d="0"+d.slice(2); if(/^1\d{8,9}$/.test(d)) d="0"+d; x.phone=d; });
  if(items.some(x=>!/^0\d{8,10}$/.test(x.phone))){ alertBox(fid,"휴대폰 번호를 확인하세요 (예: 010-1234-5678)"); return; }
  const done = list => { CT[fid]=list; delete CTE[fid]; keepY(()=>{}); };
  if(CLOUD){
    fetch("/api/contacts",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-CSRF":CLOUD.csrf},body:JSON.stringify({farm_id:fid,items})})
     .then(r=>r.json()).then(d=>d.ok?done(d.items):alertBox(fid,d.error||"저장 실패")).catch(()=>alertBox(fid,"저장 실패 — 인터넷 연결 확인"));
  } else { const fmt=p=>{ const d=p.replace(/\D/g,""); return d.startsWith("01")?`${d.slice(0,3)}-${d.slice(3,-4)}-${d.slice(-4)}`:d; };
    const list=items.map(x=>({role:x.role||"담당",name:x.name.trim()||x.role,phone:fmt(x.phone)}));
    try{ localStorage.setItem("ct:"+fid, JSON.stringify(list)); }catch(e){} done(list); }
}
function alertBox(fid,msg){ const e=document.getElementById("cterr-"+fid); if(e) e.textContent=msg; }
const plain = t => String(t||"").replace(/\s*\[(문헌|관행)[^\]]*\]/g,"").trim();
function orderLines(f){
  const a=oneAction(f), cows=f.animals.slice(0,3).map(c=>`${c.label}(${c.types})`).join(", ");
  const why=[...f.reasons].slice(0,2).join(", ") || (f.headline[0]||"");
  return [`■ ${f.name} — ${f.grade}(${f.score}점)`, `· 사유: ${why}`, cows?`· 확인 개체: ${cows}`:"", a?`· 요청: ${a.title} — ${plain(a.text)}`:""].filter(Boolean);
}
function orderMsg(name, farms){
  const due = farms.some(f=>f.grade=="긴급") ? "오늘 중" : "내일까지";
  return [`[목장모니터 업무요청] ${name} 님`, `${D.asOf.slice(5,10).replace("-","/")} 기준 확인이 필요한 목장입니다.`, "",
          ...farms.flatMap(f=>[...orderLines(f),""]), `${due} 확인 후 결과 회신 부탁드립니다.`].join("\n");
}
const isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent);
const smsHref = (phone, body) => `sms:${phone.replace(/[^\d+]/g,"")}${isIOS?"&":"?"}body=${encodeURIComponent(body)}`;
function logOrder(farms, c){
  const id=Date.now().toString(36);
  farms.forEach((f,i)=>store.set(`act:${f.id}:${id}${i}`, {d:day, target:"담당자:"+c.name, sig:"업무지시", acts:["담당자 업무지시"],
    memo:`${c.role} ${c.name}(${c.phone})에게 문자`, res:null, rd:null}));
}
function sendOrder(key){ const o=ORD[key]; if(!o) return; const ta=document.getElementById("om-"+key); const body=ta?ta.value:o.msg;
  logOrder(o.farms, o.c); location.href = smsHref(o.c.phone, body); setTimeout(()=>keepY(()=>{}), 400); }
function copyOrder(key){ const o=ORD[key]; const ta=document.getElementById("om-"+key); const body=ta?ta.value:o.msg;
  const ok=()=>{ logOrder(o.farms,o.c); const b=document.getElementById("oc-"+key); if(b) b.textContent="복사됨 · 기록함"; };
  try{ navigator.clipboard.writeText(body).then(ok,()=>{ ta&&ta.select(); }); }catch(e){ ta&&ta.select(); } }
const ORD = {};
function orderCard(key, c, farms){
  const msg = orderMsg(c.name, farms); ORD[key] = {c, farms, msg};
  const sentToday = farms.every(f=>actsOf(f.id).some(a=>a.d==day && a.target=="담당자:"+c.name));
  return `<div class="box" style="margin-bottom:8px">
   <div class="row"><div><b>${esc(c.name)}</b> <small class="cn">${esc(c.role)} · ${esc(c.phone)}</small></div>${sentToday?'<span class="chip">오늘 보냄</span>':""}</div>
   <div class="chips">${farms.map(f=>`<span class="chip"><span class="dot g-${f.grade}" style="background:var(--g)"></span>${esc(f.name)} ${f.grade}</span>`).join("")}</div>
   <details style="margin-top:6px"><summary class="cn" style="cursor:pointer">보낼 내용 보기·고치기</summary>
    <textarea id="om-${key}" rows="${Math.min(14, msg.split("\n").length+1)}" style="margin-top:6px;font-size:13px">${esc(msg)}</textarea></details>
   <div class="row" style="justify-content:flex-start;gap:6px;margin-top:6px">
    <button type="button" class="ch on" onclick="sendOrder('${key}')">문자 보내기</button>
    <button type="button" class="ch" id="oc-${key}" onclick="copyOrder('${key}')">카카오톡용 복사</button></div></div>`;
}
function orderSection(){
  const targets = D.farms.filter(f=>f.grade=="긴급"||f.grade=="우선");
  if(!targets.length) return "";
  const by = {}, none = [];
  targets.forEach(f=>{ const cs=ctOf(f.id).filter(c=>!["수정사","목장주"].includes(c.role)); if(!cs.length) none.push(f);
    cs.forEach(c=>{ const k=c.phone.replace(/\D/g,""); (by[k]=by[k]||{c, farms:[]}).farms.push(f); }); });
  const keys = Object.keys(by);
  return `<h2>업무지시 보내기 — 긴급·우선 ${targets.length}곳</h2>
   ${keys.length?keys.map(k=>orderCard("o"+k, by[k].c, by[k].farms)).join(""):""}
   ${none.length?`<div class="note">담당자 미등록: ${none.map(f=>`<a href="#f=${encodeURIComponent(f.id)}">${esc(f.name)}</a>`).join(", ")} — 목장 상세 '담당자·조치 기록'에서 등록${CLOUD?" (관리자는 계정 화면에서 엑셀로 한 번에)":""}</div>`:""}
   <div class="note">[문자 보내기]를 누르면 휴대폰 문자 앱이 받는 사람·내용이 채워진 채 열립니다. 확인 후 직접 전송하세요(PC에서는 '카카오톡용 복사'). 보낸 지시는 각 목장 조치 기록에 '업무지시'로 남고, 7일 뒤 완료 보고·미이행을 누릅니다.</div>`;
}
function ctSection(f){
  const fid=f.id.replace(/'/g,""), ed=CTE[f.id], cs=ctOf(f.id);
  if(ed) return `<div class="box af"><div class="afl">담당자 (최대 5명)</div>
    ${ed.map((x,i)=>`<div class="row" style="gap:6px;margin-top:4px;justify-content:flex-start">
      <select class="afi" onchange="CTE['${fid}'][${i}].role=this.value">${["딜러","판매과장","수정사","목장주","수의사","기타"].map(r=>`<option${x.role==r?" selected":""}>${r}</option>`).join("")}</select>
      <input class="afi" placeholder="이름" value="${esc(x.name)}" oninput="CTE['${fid}'][${i}].name=this.value" style="width:90px">
      <input class="afi" type="tel" placeholder="010-1234-5678" value="${esc(x.phone)}" oninput="CTE['${fid}'][${i}].phone=this.value" style="width:140px">
      <button type="button" class="ch" onclick="CTE['${fid}'].splice(${i},1);keepY(()=>{})">×</button></div>`).join("")}
    <div class="row" style="gap:6px;margin-top:8px;justify-content:flex-start">${ed.length<5?`<button type="button" class="ch" onclick="ctAdd('${fid}')">+ 추가</button>`:""}
     <button type="button" class="ch on" onclick="ctSave('${fid}')">저장</button><button type="button" class="ch" onclick="delete CTE['${fid}'];keepY(()=>{})">취소</button>
     <span id="cterr-${fid}" class="neg" style="font-size:13px"></span></div>
    <div class="note">${CLOUD?"팀 공용으로 저장 — 이 목장을 담당하는 팀원 모두에게 보입니다":"이 기기에만 저장됩니다"}</div></div>`;
  const key="f"+fid.replace(/\W/g,"");
  return `<div class="box" style="margin-bottom:8px"><div class="row"><div><b>담당자</b> ${cs.length?cs.map(c=>`<span class="chip">${esc(c.role)} ${esc(c.name)} <small class="cn">${esc(c.phone)}</small></span>`).join(" "):'<span class="cn">미등록</span>'}</div>
   <button type="button" class="ch" onclick="ctEdit('${fid}')">${cs.length?"수정":"등록"}</button></div>
   ${cs.length?`<div class="row" style="justify-content:flex-start;gap:6px;margin-top:6px">${cs.map((c,i)=>{ const k=key+"_"+i; ORD[k]={c, farms:[f], msg:orderMsg(c.name,[f])};
     return `<button type="button" class="ch on" onclick="sendOrder('${k}')">${esc(c.name)}에게 업무지시 문자</button><button type="button" class="ch" id="oc-${k}" onclick="copyOrder('${k}')">복사</button>`; }).join("")}</div>`:""}</div>`;
}

/* ───── 오늘 할 일 (첫 화면) ───── */
const G_PRI = ["group_rum","ph_low","heat_stress","lying","sync","temp_high","rumination","ketosis","mastitis","milk_fever","drinking","activity","temp_low"];
function oneAction(f){
  // 집단신호가 있으면 그 내용(체온/고온/반추·pH)에 맞는 가이드를 먼저
  const ct = f.cluster ? f.cluster.text : "", pri = [];
  if(/고온|THI/.test(ct)) pri.push("heat_stress");
  if(/체온|감염/.test(ct)) pri.push("temp_high");
  if(/SARA|pH|반추/.test(ct)) pri.push("group_rum","rumination");
  const gid = [...pri, ...G_PRI].find(g=>(f.guides||[]).includes(g));
  const g = gid && GD[gid];
  if(g && g.act.length) return {title:g.title, text:g.act[0], check:g.check[0]||""};
  const c = f.checklist[0]; return c ? {title:c.topic, text:c.text, check:""} : null;
}
function goAct(id){ secOpen("act"); location.hash = "f=" + encodeURIComponent(id); setTimeout(()=>{ const e=document.getElementById('sec-act'); if(e){ e.open=true; window.scrollBy(0,e.getBoundingClientRect().top-100); } }, 80); }
function todayTab(){
  const vis = D.farms.filter(f=>f.grade=="긴급"||f.grade=="우선");
  const pick = [...vis, ...D.farms.filter(f=>f.grade=="관찰")].slice(0,3);
  const pend = allActs().filter(needResult).sort((a,b)=>a.d.localeCompare(b.d));
  const fresh = D.farms.reduce((n,f)=>n+(f.transition?f.transition.fresh.filter(x=>x.n).length:0),0);
  return `<div class="box sumbar"><b>${D.asOf.slice(5,10).replace("-","/")}</b> 기준 · 방문 권장(긴급·우선) <b>${vis.length}곳</b> · 집단신호 <b>${D.clusters}건</b>${fresh?` · 알림 있는 FRESH COW <b>${fresh}두</b>`:""}${pend.length?` · 결과 입력 대기 <b class="neg">${pend.length}건</b>`:""}</div>
  <section class="blk wide"><h2>오늘 가볼 목장 <small>${pick.length}곳</small></h2><div class="cgrid">
  ${pick.length?pick.map((f,i)=>{ const a=oneAction(f), cows=f.animals.slice(0,3);
    return `<div class="card g-${f.grade}" style="cursor:default">
     <div class="row"><div class="name">${i+1}. ${esc(f.name)}</div><span class="badge">${f.grade} ${f.score}점</span></div>
     <div class="meta">${esc(f.headline[0]||"")}${f.reasons.length?` · ${f.reasons.slice(0,2).map(esc).join(" · ")}`:""}</div>
     <div class="td"><span class="tl">볼 개체</span>${cows.length?`<span class="tcs">${cows.map(c=>`<span class="chip"><b>${esc(c.label)}</b> ${esc(c.types)}</span>`).join(" ")}</span>`:'<span class="meta">특정 개체 없음(그룹·환경 신호)</span>'}</div>
     ${a?`<div class="td"><span class="tl">할 조치</span><span><b>${esc(a.title)}</b> — ${esc(a.text)}${a.check?`<br><small class="cn">먼저 확인: ${esc(a.check)}</small>`:""}</span></div>`:""}
     <div class="row" style="justify-content:flex-start;gap:6px;margin-top:8px">
      <button type="button" class="ch" onclick="go('${f.id}')">목장 상세 ›</button>
      <button type="button" class="ch on" onclick="goAct('${f.id}')">조치 기록하기</button></div></div>`; }).join("")
   :`<div class="empty">오늘은 방문이 필요한 목장이 없습니다 — 정기 방문 일정대로</div>`}</div></section>
  <div class="dg">
  ${(x=>x?`<section class="blk">${x}</section>`:"")(orderSection())}
  ${(x=>x?`<section class="blk">${x}</section>`:"")(sentSection())}
  ${pend.length?`<section class="blk"><h2>결과 입력 대기 <small>조치 후 7일 지남</small></h2>
   ${pend.slice(0,8).map(x=>`<div class="box" style="margin-bottom:6px"><b>${esc(x.fname)}</b> · ${x.d.slice(5)} <small class="cn">(${daysAgo(x.d)}일 전)</small> · ${esc(x.target)}
    <div class="meta">${x.acts.map(esc).join(", ")}${x.memo?` — ${esc(x.memo)}`:""}</div>
    <div>${resSet(x).map(r=>chip(false,r,`actRes('${x.k}','${r}')`)).join("")}</div></div>`).join("")}
    ${pend.length>8?`<div class="note">외 ${pend.length-8}건 — 각 목장 상세 '담당자·조치 기록'에서</div>`:""}</section>`:""}
  </div>
  <div class="note">순서 = 방문 우선순위 점수(긴급 → 우선 → 관찰) · 할 조치 = 지금 신호에 맞는 조치 가이드의 첫 항목(전체는 목장 상세 '지금 할 조치') · 센서 신호 기반(진단 아님)</div>`;
}

/* ───── 조치·결과 기록 (act:<목장>:<id> 1건 = 1키, 기기 간 동기화) ───── */
const ACTS = ["담당자 업무지시","사료 배합 조정","급여·TMR 관리","조사료 교체·점검","첨가제 투입","음수 개선","우사 환경 개선","해충 방제",
              "과밀 완화·그룹 재편","개체 격리·집중 관찰","수의사 진료 의뢰","삭제·발굽 관리","기타"];
const RES_COW = ["회복","치료 후 회복","치료 중","도태","변화 없음"], RES_FARM = ["개선","변화 없음","악화"], RES_ORDER = ["완료 보고","진행 중","미이행"];
const resSet = x => (x.acts||[]).includes("담당자 업무지시") ? RES_ORDER : isCow(x) ? RES_COW : RES_FARM;
const AF = {};   // 입력 중인 양식 (목장별)
function actsOf(fid){
  const out=[]; try { for(let i=0;i<localStorage.length;i++){ const k=localStorage.key(i);
    if(k.startsWith(`act:${fid}:`)){ const v=store.get(k); if(v&&v.d&&!v.del) out.push({k,...v}); } } } catch(e){}
  return out.sort((a,b)=>b.d.localeCompare(a.d)||b.k.localeCompare(a.k));
}
function allActs(){ const out=[]; for(const f of D.farms) actsOf(f.id).forEach(a=>out.push({...a, fid:f.id, fname:f.name})); return out; }
const daysAgo = d => Math.round((new Date(day) - new Date(d)) / 864e5);
const isCow = a => (a.target||"").startsWith("개체");
const needResult = a => !a.res && daysAgo(a.d) >= 7;
function keepY(fn){ const y=window.scrollY; fn(); render(); window.scrollTo(0,y); }
function afTog(fid, key, v, multi){ const a=AF[fid]||(AF[fid]={target:"목장 전체",sig:"",acts:[],memo:"",d:day});
  keepY(()=>{ if(multi){ const i=a[key].indexOf(v); i<0?a[key].push(v):a[key].splice(i,1); } else a[key]= a[key]===v&&key!=="target" ? "" : v; }); }
function afSave(fid){ const a=AF[fid]; if(!a||!a.acts.length){ alert("조치를 하나 이상 고르세요"); return; }
  const id = Date.now().toString(36);
  store.set(`act:${fid}:${id}`, {d:a.d||day, target:a.target, sig:a.sig, acts:a.acts, memo:(a.memo||"").slice(0,300), res:null, rd:null});
  delete AF[fid]; keepY(()=>{}); }
function actRes(k, r){ const v=store.get(k); if(!v) return; v.res = v.res===r ? null : r; v.rd = v.res ? day : null; store.set(k, v); keepY(()=>{}); }
function actDel(k){ if(!confirm("이 기록을 지울까요?")) return; store.set(k, {del:1, d:day}); keepY(()=>{}); }   // 지운 표시(다른 기기에서 되살아나지 않게)
const chip = (on, txt, js) => `<button type="button" class="ch${on?' on':''}" onclick="${js}">${esc(txt)}</button>`;
function actSection(f){
  const a = AF[f.id] || {target:"목장 전체",sig:"",acts:[],memo:"",d:day}, fid=f.id.replace(/'/g,"");
  const targets = ["목장 전체", ...f.groups.map(g=>"그룹:"+g.name), ...f.animals.slice(0,8).map(x=>"개체:"+x.label)];
  if(a.target && !targets.includes(a.target)) targets.push(a.target);
  const sigs = [...(f.guides||[]).map(g=>(GD[g]||{}).title).filter(Boolean), "정기 점검"];
  const list = actsOf(f.id);
  return `${list.length?`<div class="recs">${list.map(x=>`<div class="rec${needResult(x)?' due':''}">
    <div class="rh"><b>${x.d.slice(5).replace("-","/")}</b><small class="cn">${daysAgo(x.d)}일 전</small><span class="rt">${esc(x.target)}${x.sig?` · ${esc(x.sig)}`:""}</span>
     <button type="button" class="rx" onclick="actDel('${x.k}')" title="지우기">×</button></div>
    <div class="ra">${x.acts.map(esc).join(", ")}${x.memo?` <span class="cn">— ${esc(x.memo)}</span>`:""}</div>
    <div class="rr">${resSet(x).map(r=>chip(x.res==r,r,`actRes('${x.k}','${r}')`)).join("")}
     ${needResult(x)?'<b class="neg rn">결과 입력 필요</b>':x.res?`<small class="cn">${x.rd||""} 입력</small>`:""}</div></div>`).join("")}</div>`
   :`<div class="note">아직 기록 없음 — 아래에서 대상·신호·조치를 골라 저장하면, 7일 뒤 결과(회복·치료·도태 등)를 누르라고 알려 줍니다.</div>`}
  <details class="gd add"${AF[f.id]||!list.length?" open":""} style="margin-top:10px"><summary>+ 새 조치 기록</summary><div style="padding:0 8px 8px"><div class="box af">
   <div class="afl">대상</div><div class="chips">${targets.map(t=>chip(a.target==t,t,`afTog('${fid}','target',${esc(JSON.stringify(t))})`)).join("")}
     <input class="afi" placeholder="다른 개체번호" onchange="afTog('${fid}','target','개체:'+this.value)"></div>
   <div class="afl">관련 신호</div><div class="chips">${sigs.map(t=>chip(a.sig==t,t,`afTog('${fid}','sig',${esc(JSON.stringify(t))})`)).join("")}</div>
   <div class="afl">한 조치 (여러 개 선택)</div><div class="chips">${ACTS.map(t=>chip(a.acts.includes(t),t,`afTog('${fid}','acts',${esc(JSON.stringify(t))},true)`)).join("")}</div>
   <div class="row" style="gap:6px;margin-top:8px"><input type="date" class="afi" value="${a.d}" onchange="(AF['${fid}']||(AF['${fid}']={target:'목장 전체',sig:'',acts:[],memo:''})).d=this.value">
     <input class="afi" style="flex:1" placeholder="내용 (예: 조사료 볏짚→티모시, 2kg 증량)" value="${esc(a.memo)}" oninput="(AF['${fid}']||(AF['${fid}']={target:'목장 전체',sig:'',acts:[],memo:'',d:day})).memo=this.value">
     <button type="button" class="ch on" onclick="afSave('${fid}')">저장</button></div></div></div></details>
  ${CLOUD?`<div class="note">기록은 휴대폰·PC 모두에 저장 · 계정 → '조치 기록(엑셀)'에서 조치 전후 알림 변화와 함께 받기</div>`
    :`<div class="note"><a href="#" onclick="actCsv();return false">조치 기록 CSV 받기(전체 목장)</a></div>`}`;
}
function actCsv(){
  const rows=[["목장","날짜","대상","신호","조치","내용","결과","결과입력일"]].concat(allActs().map(a=>[a.fname,a.d,a.target,a.sig,a.acts.join("/"),a.memo,a.res||"",a.rd||""]));
  const csv="\ufeff"+rows.map(r=>r.map(v=>`"${String(v??"").replace(/"/g,'""')}"`).join(",")).join("\n");
  const u=URL.createObjectURL(new Blob([csv],{type:"text/csv"})), l=document.createElement("a"); l.href=u; l.download=`조치기록_${day}.csv`; l.click(); URL.revokeObjectURL(u);
}
function tick(id,i,v){ const k=`ck:${id}:${day}`, o=store.get(k)||{}; o[i]=v; store.set(k,o); }

/* ───── 7일추세 ───── */
function trendTab(){
  const cats = D.farms.length ? Object.keys(D.farms[0].trend_types) : [];
  if(!cats.includes(st.cat)) st.cat = "건강 전체";
  let fs = [...D.farms]; if(st.q) fs = fs.filter(f=>f.name.includes(st.q));
  if(st.sortK==="t7") fs.sort((a,b)=>(a.trend_total[st.cat]-b.trend_total[st.cat])*st.sortD);
  const mx = Math.max(1,...D.farms.flatMap(f=>f.trend_types[st.cat]));
  return `<div class="filters">${cats.map(c=>`<button class="${st.cat==c?'on':''}" onclick="st.cat='${c}';save();render()">${esc(c)}</button>`).join("")}</div>
  <input type="search" placeholder="목장 검색" value="${esc(st.q)}" oninput="qIn(event,this)">
  <div class="scroll"><table class="tbl"><tr><th class="l stick">목장</th><th>센서두수</th>${D.dates.map(d=>`<th>${d}</th>`).join("")}
  <th class="sort" onclick="sortBy('t7')">7일 두수</th><th>100두당</th></tr>
  ${fs.map(f=>{ const t=f.trend_total[st.cat]; return `<tr class="click" onclick="go('${f.id}')"><td class="l stick g-${f.grade}"><span class="dot"></span>${esc(f.name)}</td>
   <td>${f.herd??"-"}</td>${f.trend_types[st.cat].map(v=>`<td style="${heat(v,mx)}">${v||""}</td>`).join("")}
   <td><b>${t}</b></td><td>${f.herd?(t/f.herd*100).toFixed(1):"-"}</td></tr>`; }).join("")}</table></div>
  <div class="note">두수 = 그날 해당 알림이 1번 이상 나온 개체 수(중복 제외) · 7일 두수 = 7일 동안 1번 이상 해당된 개체 수</div>`;
}

/* ───── 그룹행동 ───── */
function behTab(){
  const rows=[]; D.farms.forEach(f=>f.groups.forEach(g=>rows.push({f,g})));
  const ok = r => r.g.flags.length && !r.g.flags.includes("데이터 불완전(판정 제외)");
  let show = st.behAll ? rows : rows.filter(ok);
  if(st.q) show = show.filter(r=>r.f.name.includes(st.q));
  const b = D.bench;
  return `${b?`<div class="box">담당 목장 착유그룹 기준값 (${b.n}개 그룹 중앙값): 반추 <b>${Math.round(b.rum)}</b>분 · 누운 시간 <b>${b.lying_h}</b>h · 누워반추 <b>${Math.round(b.rum_lying_share)}</b>%</div>`:""}
  <div class="note">용어 · <b>누운 시간</b>: 하루 중 누워 쉰 시간 · <b>누워반추</b>: 되새김 중 누워서 한 비율(높을수록 편안) · <b>함께 눕기</b>: 같은 시간에 그룹 소들이 함께 누워 있는 비율(떨어지면 누울 자리 부족·과밀·더위 의심) · <b>Δ</b>: 7일 평균 대비 변화</div>
  <div class="filters" style="margin-top:10px"><button class="${!st.behAll?'on':''}" onclick="st.behAll=false;save();render()">이상 그룹 ${rows.filter(ok).length}</button>
  <button class="${st.behAll?'on':''}" onclick="st.behAll=true;save();render()">전체 그룹 ${rows.length}</button></div>
  <input type="search" placeholder="목장 검색" value="${esc(st.q)}" oninput="qIn(event,this)">
  ${show.length?`<div class="scroll"><table class="tbl"><tr><th class="l stick">목장</th><th class="l">그룹</th><th>두수</th><th>반추</th><th>7일</th><th>Δ반추</th><th>누운시간h</th><th>Δ누운시간</th><th>누워반추%</th><th>함께눕기%</th><th class="l">판정</th></tr>
  ${show.map(({f,g})=>`<tr class="click" onclick="go('${f.id}')"><td class="l stick">${esc(f.name)}</td><td class="l">${esc(g.name)}</td><td>${g.n??""}</td>
  <td>${g.rum??"-"}</td><td>${g.rum7??"-"}</td><td class="${g.drum<0?'neg':''}">${sgn(g.drum)}</td><td>${g.lying_h??"-"}</td><td>${sgn(g.dlying)}</td>
  <td>${g.share??"-"}</td><td>${g.sync??"-"}</td><td class="wrap flag">${g.flags.map(esc).join(", ")}</td></tr>`).join("")}</table></div>`
  : `<div class="empty">해당 그룹 없음</div>`}
  ${(()=>{ const ids=[...new Set(show.flatMap(r=>r.g.flags.map(flagGuide)).filter(Boolean))].filter(id=>GD[id]);
     return ids.length?`<h2>조치 가이드 — 위 판정 관련</h2>${ids.map(id=>guideBox(id)).join("")}<div class="note">약품 사용·치료는 반드시 수의사 진료·처방에 따름</div>`:""; })()}`;
}

/* ───── 누적·월별 ───── */
const MLBL = () => D.months.map((m,i)=>`${m.slice(2,4)}.${m.slice(5)}${i==D.months.length-1?"*":""}`);
// 목장별 종류 내역 (30·90일 누적표 / 월별 표) — 누적·월별 탭 펼침과 목장 상세에서 함께 사용
function cumTable(f){
  const h=f.hist, cats=Object.keys(h.cum["90"]), b=D.hbench["90"]||{};
  return `<table class="tbl"><tr><th class="l">구분</th><th>30일 두수</th><th>100두당</th><th>90일 두수</th><th>100두당</th><th>중앙값(90일)</th></tr>
  ${cats.map(c=>`<tr class="${c=='건강 전체'?'tot':''}"><td class="l">${esc(c)}</td><td>${h.cum["30"][c]}</td><td>${h.per100["30"][c]??"-"}</td>
   <td>${h.cum["90"][c]}</td><td style="${b[c]!=null&&h.per100["90"][c]!=null&&h.per100["90"][c]>b[c]*1.3?'color:var(--urgent);font-weight:700':''}">${h.per100["90"][c]??"-"}</td><td>${b[c]??"-"}</td></tr>`).join("")}</table>`;
}
function monthTable(f, unit, hi){
  const h=f.hist, cats=Object.keys(h.cum["90"]);
  const val = v => unit=="p100" && f.herd ? +(v/f.herd*100).toFixed(1) : v;
  const mx = Math.max(1,...cats.filter(c=>c!="건강 전체").flatMap(c=>h.monthly[c].slice(0,-1).map(val)));
  const hs = i => i===hi ? "outline:2px solid var(--navy);outline-offset:-2px;font-weight:700;" : "";
  return `<table class="tbl"><tr><th class="l">구분 (${unit=="p100"&&f.herd?"100두당":"두수"})</th>${MLBL().map((m,i)=>`<th style="${hs(i)}">${m}</th>`).join("")}</tr>
  ${cats.map(c=>`<tr class="${c=='건강 전체'?'tot':''}"><td class="l">${esc(c)}</td>${h.monthly[c].map((v,i)=>`<td style="${hs(i)}${c!='건강 전체'&&i<D.months.length-1?heat(val(v),mx):''}">${val(v)||""}</td>`).join("")}</tr>`).join("")}</table>`;
}
const HX = {};   // 펼친 목장: HX["c:"+id] / HX["m:"+id] = 강조할 달 번호
function hx(kind, id, month){
  const k = kind+":"+id;
  if (month === undefined) { if (k in HX) delete HX[k]; else HX[k] = null; }
  else HX[k] = (HX[k] === month) ? (delete HX[k], undefined) : month;
  const y = window.scrollY; render(); window.scrollTo(0, y);   // 화면 위치 유지, 검색창 포커스 안 함
}
const farmLink = f => `<span class="dot"></span>${esc(f.name)} <a href="#f=${encodeURIComponent(f.id)}" onclick="event.stopPropagation()" style="color:var(--navy);text-decoration:none;font-weight:700" title="목장 상세">›</a>`;

function histTab(){
  const fs0 = D.farms.filter(f=>f.hist);
  if(!fs0.length) return `<div class="empty">기록 없음</div>`;
  const cats = Object.keys(fs0[0].hist.cum["90"]);
  if(!cats.includes(st.hcat)) st.hcat = "건강 전체";
  const c = st.hcat, unit = st.hunit || "p100";
  let fs = fs0.filter(f=>!st.q || f.name.includes(st.q));
  const p = (f,w) => f.hist.per100[w][c];
  const k = st.sortK || "p90";
  const val = f => k=="p30"?p(f,"30") : k=="n30"?f.hist.cum["30"][c] : k=="n90"?f.hist.cum["90"][c] : p(f,"90");
  fs.sort((a,b)=>((val(b)??-1)-(val(a)??-1))*(st.sortK?-st.sortD:1));
  const rk = w => { const ok=fs0.filter(f=>p(f,w)!=null).sort((a,b)=>p(a,w)-p(b,w)); const m={}; ok.forEach((f,i)=>m[f.id]=i+1); return [m, ok.length]; };
  const [r30,n30] = rk("30"), [r90,n90] = rk("90");
  const b = (D.hbench["90"]||{})[c];
  const mv = f => f.hist.monthly[c].map(v => unit=="p100" && f.herd ? +(v/f.herd*100).toFixed(1) : v);
  const mx = Math.max(1,...fs.flatMap(f=>mv(f).slice(0,-1)));
  const sub = (n, inner) => `<tr class="sub"><td colspan="${n}" style="background:var(--chip);padding:8px;white-space:normal;text-align:left">
     <div class="scroll" style="background:var(--card)">${inner}</div>
     <div class="note">종류별 두수 · 한 개체가 여러 종류에 해당할 수 있어 종류별 합이 '건강 전체'보다 클 수 있음</div></td></tr>`;
  return `<div class="filters">${cats.map(x=>`<button class="${c==x?'on':''}" onclick="st.hcat='${x}';save();render()">${esc(x)}</button>`).join("")}</div>
  ${b!=null?`<div class="box">담당 목장 중앙값 (90일, 100두당): <b>${b}</b>두 · ${esc(c)}</div>`:""}
  <input type="search" placeholder="목장 검색" value="${esc(st.q)}" oninput="qIn(event,this)" style="margin-top:10px">
  <h2>30·90일 누적 — ${esc(c)}</h2>
  <div class="scroll"><table class="tbl"><tr><th class="l stick">목장</th><th>센서두수</th>
   <th class="sort" onclick="sortBy('n30')">30일 두수</th><th class="sort" onclick="sortBy('p30')">100두당</th><th>순위</th>
   <th class="sort" onclick="sortBy('n90')">90일 두수</th><th class="sort" onclick="sortBy('p90')">100두당</th><th>순위</th></tr>
  ${fs.map(f=>`<tr class="click" onclick="hx('c','${f.id}')"><td class="l stick g-${f.grade}">${("c:"+f.id) in HX?"▾":"▸"} ${farmLink(f)}</td><td>${f.herd??"-"}</td>
   <td>${f.hist.cum["30"][c]}</td><td>${p(f,"30")??"-"}</td><td>${r30[f.id]?r30[f.id]+"/"+n30:"-"}</td>
   <td>${f.hist.cum["90"][c]}</td><td style="${b!=null&&p(f,"90")!=null&&p(f,"90")>b*1.3?'color:var(--urgent);font-weight:700':''}">${p(f,"90")??"-"}</td><td>${r90[f.id]?r90[f.id]+"/"+n90:"-"}</td></tr>
   ${("c:"+f.id) in HX ? sub(8, cumTable(f)) : ""}`).join("")}
  </table></div>
  <div class="note">목장 줄을 누르면 종류별 내역 · › 는 목장 상세 · 순위: 100두당이 적을수록 1위 · 빨간 숫자 = 담당목장 중앙값보다 30% 이상 많음</div>
  <h2>월별 추이 (12개월) — ${esc(c)}</h2>
  <div class="filters"><button class="${unit=='p100'?'on':''}" onclick="st.hunit='p100';save();render()">100두당</button>
   <button class="${unit=='n'?'on':''}" onclick="st.hunit='n';save();render()">두수</button></div>
  <div class="scroll"><table class="tbl"><tr><th class="l stick">목장</th>${MLBL().map(m=>`<th>${m}</th>`).join("")}</tr>
  ${fs.map(f=>{ const k="m:"+f.id, open = k in HX, hi = HX[k];
    return `<tr class="click" onclick="hx('m','${f.id}')"><td class="l stick">${open?"▾":"▸"} ${farmLink(f)}</td>${mv(f).map((v,i)=>
      `<td onclick="event.stopPropagation();hx('m','${f.id}',${i})" style="${i<D.months.length-1?heat(v,mx):''}${open&&hi===i?'outline:2px solid var(--navy);outline-offset:-2px;font-weight:700':''}">${v||""}</td>`).join("")}</tr>
    ${open ? sub(D.months.length+1, monthTable(f, unit, hi)) : ""}`; }).join("")}
  </table></div><div class="note">목장 줄을 누르면 종류별 월별 내역 · 숫자를 누르면 그 달을 강조해서 펼침 · * 이번 달은 진행 중 · 100두당은 현재 센서 두수 기준</div>`;
}
function histSection(f){
  const h=f.hist; if(!h) return "";
  return `<h2>누적·월별 알림 <small style="color:var(--sub);font-weight:400">${h.rank["90"]?`90일 건강알림 ${h.rank["90"]}/${h.of}위 (적을수록 1위)`:""}</small></h2>
  <div class="scroll">${cumTable(f)}</div>
  <div class="scroll" style="margin-top:6px">${monthTable(f, "n")}</div>
  <div class="note">* 이번 달은 진행 중 · 빨간 숫자 = 담당목장 중앙값보다 30% 이상 많음 · 한 개체가 여러 종류에 해당할 수 있음</div>`;
}

/* ───── 전환기 ───── */
const pc = v => v==null ? "-" : Math.round(v)+"%";
const cn = (t,k) => { const c=(t.cnt||{})[k]; return c&&c[1]?` <small class="cn">${c[0]}/${c[1]}</small>`:""; };
const cm = n => n!=null?` <small class="cn">${n}두</small>`:"";
function trTab(){
  const b = D.tbench;
  let fs = D.farms.filter(f=>f.transition);
  if(st.q) fs = fs.filter(f=>f.name.includes(st.q));
  const k = st.sortK || "healthy";
  const val = (f,k) => { const t=f.transition; return k=="healthy"?t.healthy : k=="n"?t.n : k=="pre"?t.pre_rum : k=="yr"?t.healthy_year : k=="fresh"?t.fresh.length : k=="up"?t.upcoming.length : t.rates[k]; };
  fs.sort((a,c)=> (a.transition.small-c.transition.small) || ((val(a,k)??999)-(val(c,k)??999))*(st.sortK?st.sortD:1));
  const mx = {}; D.tInd.forEach(([c])=>mx[c]=Math.max(1,...fs.map(f=>f.transition.rates[c]||0)));
  return `${b&&b.n?`<div class="box">담당 목장 중앙값(${b.n}곳, 분만 후 21일 · 최근 90일 완료 분만${b.healthy_year!=null?` · 12개월 무사통과 ${pc(b.healthy_year)}`:""}): 무사통과 <b>${pc(b.healthy)}</b> · ${D.tInd.map(([c,l])=>`${l} <b>${pc(b[c])}</b>`).join(" · ")} · 분만전 반추↓ <b>${pc(b.pre_rum)}</b></div>`:""}
  <input type="search" placeholder="목장 검색" value="${esc(st.q)}" oninput="qIn(event,this)" style="margin-top:10px">
  ${fs.length?`<div class="scroll"><table class="tbl"><tr><th>순위</th><th class="l stick">목장</th><th class="sort" onclick="sortBy('n')">분만</th>
  <th class="sort" onclick="sortBy('healthy')">무사통과</th>${D.tInd.map(([c,l])=>`<th class="sort" onclick="sortBy('${c}')">${l}</th>`).join("")}
  <th class="sort" onclick="sortBy('pre')">분만전반추↓</th><th class="sort" onclick="sortBy('yr')">12개월<br>무사통과</th><th>입력률</th><th class="sort" onclick="sortBy('fresh')">FRESH COW</th><th class="sort" onclick="sortBy('up')">분만예정</th><th class="l">판정</th></tr>
  ${fs.map(f=>{const t=f.transition; return `<tr class="click" style="${t.small?'opacity:.55':''}" onclick="go('${f.id}')"><td>${t.rank??(t.small?"참고":"-")}</td>
   <td class="l stick">${esc(f.name)}</td><td>${t.n}${t.n_first?` <small>(초산${t.n_first})</small>`:""}</td>
   <td style="${t.healthy!=null?`background:rgba(var(--heat),${Math.max(0,Math.min(.8,(70-t.healthy)/70))})`:""}"><b>${pc(t.healthy)}</b>${cn(t,"healthy")}</td>
   ${D.tInd.map(([c])=>`<td style="${heat(t.rates[c],mx[c])}">${pc(t.rates[c])}${cn(t,"rate:"+c)}</td>`).join("")}
   <td>${pc(t.pre_rum)}${cn(t,"pre_rum")}</td><td>${pc(t.healthy_year)}${t.cnt&&t.cnt.healthy_year?cn(t,"healthy_year"):t.n_year?` <small>(${t.n_year})</small>`:""}</td><td>${pc(t.confirm)}${cn(t,"confirm")}</td><td>${t.fresh.length}</td><td>${t.upcoming.length}</td>
   <td class="wrap flag">${t.flags.map(esc).join("<br>")}${t.small&&t.n?'<span style="color:var(--sub)">분만 적음(참고)</span>':""}</td></tr>`;}).join("")}
  </table></div>` : `<div class="empty">분만 기록 없음 (과거 1년 이력 수집 후 계산)</div>`}
  <div class="note">발생률 = 분만 후 21일 안에 해당 알림이 1번 이상 나온 두수 ÷ 분만 두수 · 작은 숫자 = 해당 두수/분만 두수 · 센서 '의심' 알림 기준(진단 아님) · 담당 목장 간 비교용</div>`;
}
function dhiSection(f){
  const d=f.dhi;
  if(!d) return `<h2>검정성적·경제성</h2><div class="note">검정성적 엑셀을 올리면(${CLOUD?"계정 → 검정성적 올리기":"명령: python -m smxmon dhi 파일 --farm 목장이름"}) 유량·유성분·체세포를 알림과 연결해 유량 손실을 추정합니다.</div>`;
  const T=d.tests, f1=(v,k=1)=>v==null?"-":(+v).toFixed(k);
  const row=(l,fn,cls)=>`<tr><td class="l">${l}</td>${T.map(t=>`<td${cls?` class="${cls(t)||''}"`:""}>${fn(t)}</td>`).join("")}</tr>`;
  const last=T[T.length-1];
  const cnt = c => c&&c[1] ? ` <small class="cn">${c[0]}/${c[1]}두</small>` : "";
  const warns = [...new Set(T.flatMap(t=>(t.warn||[]).map(w=>`${t.date.slice(2)} ${w}`)))];
  return `<h2>검정성적·경제성 <small style="color:var(--sub);font-weight:400">최근 ${T.length}회 · 원유 ${d.milk_price.toLocaleString()}원/kg 가정</small></h2>
  <div class="scroll"><table class="tbl"><tr><th class="l">검정일</th>${T.map(t=>`<th>${t.date.slice(2)}</th>`).join("")}</tr>
   ${row("검정 두수 (센서 연결)",t=>`${t.n} <small class="cn">${t.matched}</small>`)}
   ${row("평균 유량 kg",t=>`<b>${f1(t.milk)}</b>`)}
   ${row("유지방 %",t=>f1(t.fat,2))}${row("유단백 %",t=>f1(t.protein,2))}
   ${row("유지방/유단백",t=>f1(t.fp,2))}
   ${row("분만 60일 내 F/P>1.5 %",t=>`${f1(t.fp_high_early)}${cnt(t.fp_early_n)}`,t=>t.fp_early_n&&t.fp_early_n[1]<5?"few":t.fp_high_early>=40?"neg":"")}
   ${row("&nbsp;&nbsp;└ 분만 60일 내 유지방/유단백",t=>t.early_fat==null?"-":`${f1(t.early_fat,2)} / ${f1(t.early_protein,2)}`)}
   ${row("F/P<1.0 %",t=>`${f1(t.fp_low)}${cnt(t.fp_low_n)}`,t=>t.fp_low>=15?"neg":"")}
   ${row("체세포 천/ml",t=>f1(t.scc,0))}${row("체세포 20만↑ %",t=>`${f1(t.scc200)}${cnt(t.scc200_n)}`,t=>t.scc200>=20?"neg":"")}
   ${row("MUN mg/dl",t=>f1(t.mun))}
   ${row("검정 전 30일 알림 소",t=>t.alert_cows??"-")}
   ${row("알림 소 유량 차이 kg",t=>t.milk_diff==null?"-":(t.milk_diff>0?"+":"")+t.milk_diff,t=>t.milk_diff<0?"neg":"")}
   ${row("월 손실 추정 (만원)",t=>t.loss_month==null?"-":`<b>${t.loss_month}</b>`)}
   ${row("체세포: 유방염알림 소 / 나머지",t=>t.scc_mastitis?`${t.scc_mastitis[0]} / ${t.scc_mastitis[1]}`:"-")}
  </table></div>
  ${warns.length?`<div class="box warn" style="margin-top:6px">⚠ 읽기 점검: ${warns.map(esc).join(" · ")}</div>`:""}
  <div class="note">${last.milk_diff!=null&&last.milk_diff<0?`최근 검정: 알림 소 ${last.alert_cows}두가 같은 비유 시기 소보다 하루 ${-last.milk_diff}kg 적음 → 월 약 ${last.loss_month}만원(추정). `:""}
  유량 차이 = 검정일 전 30일 안에 건강알림이 있던 소 − 없던 소(비유일수 구간별로 맞춰 비교) · 원래 유량이 낮은 소가 알림도 많을 수 있어 인과가 아닌 연관 · F/P>1.5 = 케토시스 위험, F/P<1.0 = 산독증 위험 지표(참고 기준) · 작은 숫자 = 해당 두수/대상 두수, 흐린 값 = 대상 5두 미만(참고만)</div>`;
}
function trSection(f){
  const t=f.transition, b=D.tbench; if(!t) return "";
  const cell = (v,bv,hi) => { if(v==null) return "-"; const bad = bv!=null && (hi ? v<=bv-15 : v>=bv+10); return `<span class="${bad?'neg':''}">${Math.round(v)}%</span>`; };
  return `<h2>전환기 성적 <small style="color:var(--sub);font-weight:400">분만 후 21일 · 최근 90일 완료 분만 ${t.n}두${t.rank?` · 무사통과 ${t.rank}/${t.of}위`:t.small?" · 참고용":""}</small></h2>
  <div class="scroll"><table class="tbl"><tr><th class="l">구분</th><th>무사통과</th>${D.tInd.map(([,l])=>`<th>${l}</th>`).join("")}<th>분만전반추↓</th></tr>
  <tr><td class="l"><b>이 목장 (90일)</b></td><td><b>${cell(t.healthy,b.healthy,true)}</b>${cn(t,"healthy")}</td>${D.tInd.map(([c])=>`<td>${cell(t.rates[c],b[c],false)}${cn(t,"rate:"+c)}</td>`).join("")}<td>${cell(t.pre_rum,b.pre_rum,false)}${cn(t,"pre_rum")}</td></tr>
  ${t.n_first?`<tr><td class="l">초산우</td><td>-</td>${D.tInd.map(([c])=>`<td>${pc(t.rates_first[c])}${cn(t,"first:"+c)}</td>`).join("")}<td>-</td></tr>
  <tr><td class="l">경산우</td><td>-</td>${D.tInd.map(([c])=>`<td>${pc(t.rates_multi[c])}${cn(t,"multi:"+c)}</td>`).join("")}<td>-</td></tr>`:""}
  ${t.n_year?`<tr><td class="l">최근 12개월 <small>(${t.n_year}두)</small></td><td><b>${pc(t.healthy_year)}</b>${cn(t,"healthy_year")}</td>${D.tInd.map(([c])=>`<td>${pc(t.rates_year[c])}${cn(t,"year:"+c)}</td>`).join("")}<td>-</td></tr>`:""}
  ${b&&b.n?`<tr class="tot"><td class="l">담당목장 중앙값</td><td>${pc(b.healthy)}</td>${D.tInd.map(([c])=>`<td>${pc(b[c])}</td>`).join("")}<td>${pc(b.pre_rum)}</td></tr>`:""}
  </table></div>
  <div class="note">첫 알림까지 평균 ${t.first_dim??"-"}일 · 최근 30일 분만 ${t.n_recent}두 무사통과 ${pc(t.healthy_recent)}${cn(t,"healthy_recent")} · 분만 입력률 ${pc(t.confirm)}${cn(t,"confirm")} · 작은 숫자 = 해당 두수/분만 두수${t.flags.length?` · <b class="neg">${t.flags.map(esc).join(" / ")}</b>`:""}</div>
  ${t.monthly.length?`<div class="scroll" style="margin-top:6px"><table class="tbl"><tr><th class="l">분만월</th>${t.monthly.map(m=>`<th>${m.month.slice(2)}</th>`).join("")}</tr>
   <tr><td class="l">분만 두수</td>${t.monthly.map(m=>`<td>${m.n}</td>`).join("")}</tr>
   <tr><td class="l">무사통과</td>${t.monthly.map(m=>`<td><b>${pc(m.healthy)}</b>${cm(m.healthy_n)}</td>`).join("")}</tr>
   <tr><td class="l">케토시스</td>${t.monthly.map(m=>`<td>${pc(m.ketosis)}${cm(m.ketosis_n)}</td>`).join("")}</tr>
   <tr><td class="l">반추↓</td>${t.monthly.map(m=>`<td>${pc(m.rum)}${cm(m.rum_n)}</td>`).join("")}</tr></table></div>`:""}
  <h2>현재 FRESH COW (분만 후 21일 이내 ${t.fresh.length}두)</h2>${t.fresh.length?`<div class="scroll"><table class="tbl"><tr><th class="l">개체</th><th>산차</th><th>분만</th><th>경과일</th><th class="l">알림</th></tr>
   ${t.fresh.map(x=>`<tr><td class="l"><b>${esc(x.label)}</b></td><td>${x.parity??"-"}</td><td>${x.calved}</td><td>${x.dim}</td><td class="wrap ${x.n?'flag':''}">${esc(x.alerts)||"없음"}</td></tr>`).join("")}</table></div>`
   :`<div class="empty">없음</div>`}
  <h2>분만 예정 (14일 이내 ${t.upcoming.length}두)</h2>${t.upcoming.length?`<div class="chips">${t.upcoming.map(u=>`<span class="chip">${u.imminent?'<b class="neg">임박</b> ':""}${esc(u.label)} ${u.due!="-"?u.due+` (${u.days<0?"예정일 지남":u.days+"일 후"})`:""}</span>`).join("")}</div>`
   :`<div class="empty">없음</div>`}`;
}

/* ───── 개체 그래프 (클라우드 앱에서만: smaXtec 체온·활동·반추, 누를 때만 조회) ───── */
__CHART_JS__
const chartBtn = (fid,aid,d,c) => CLOUD&&fid&&aid ? ` <button type="button" class="ch" style="padding:2px 7px;font-size:12px" onclick="event.stopPropagation();smxChart(this,'/api/chart?f=${encodeURIComponent(fid)}&a=${encodeURIComponent(aid)}&d=${d}${c?"&c="+encodeURIComponent(c):""}')">그래프</button>` : "";
const chartRow = n => CLOUD ? `<tr class="smxc" style="display:none"><td colspan="${n}" class="smxcb l" style="white-space:normal"></td></tr>` : "";

/* ───── 투입비교 ───── */
const VC = {"개선(유의)":"#1e7b34","개선 경향":"#4f8a2f","악화(유의)":"var(--urgent)","악화 경향":"#d9631e"};
const f1 = (v,k=1) => v==null ? "-" : v.toFixed(k);
const s1 = (v,k=1) => v==null ? "-" : (v>0?"+":"")+v.toFixed(k);
const pv = v => v==null ? "-" : v<0.001 ? "<0.001" : v.toFixed(3);
function rumChart(t){
  const pts = t.rum.filter(x=>x[1]!=null); if(pts.length<3) return "";
  const W=320,H=110,vals=pts.map(x=>x[1]),mn=Math.min(...vals)-5,mx=Math.max(...vals)+5,n=t.rum.length;
  const X=i=>8+i*(W-16)/Math.max(1,n-1), Y=v=>H-8-(v-mn)/(mx-mn)*(H-24);
  const idx = d => t.rum.findIndex(x=>x[0]==d);
  const bi=t.before?idx(t.before[1]):-1, ai=t.after?idx(t.after[0]):-1, pi=t.post?idx(t.post[0]):-1;
  const seg=(from,to)=>t.rum.map((x,i)=>[i,x[1]]).filter(([i,v])=>i>=from&&i<=to&&v!=null).map(([i,v])=>`${X(i)},${Y(v)}`).join(" ");
  return `<svg viewBox="0 0 ${W} ${H+14}" width="100%" style="max-width:520px;display:block" role="img" aria-label="일별 반추 시간">
   ${ai>0?`<rect x="${X(bi)}" y="4" width="${X(ai)-X(bi)}" height="${H-12}" fill="currentColor" opacity=".06"/>`:""}
   <polyline points="${seg(0,bi)}" fill="none" stroke="var(--sub)" stroke-width="2"/>
   <polyline points="${seg(ai,pi>0?pi-1:n-1)}" fill="none" stroke="var(--navy)" stroke-width="2.5"/>
   ${pi>0?`<polyline points="${seg(pi,n-1)}" fill="none" stroke="var(--high)" stroke-width="2" stroke-dasharray="4 3"/>
     <line x1="${X(pi)}" x2="${X(pi)}" y1="4" y2="${H-8}" stroke="currentColor" opacity=".25"/>
     <text x="${X(pi)}" y="12" font-size="10" fill="currentColor" opacity=".7" text-anchor="middle">종료</text>`:""}
   <text x="8" y="12" font-size="10" fill="currentColor" opacity=".7">${Math.round(mx)}분</text>
   <text x="8" y="${H-10}" font-size="10" fill="currentColor" opacity=".7">${Math.round(mn)}분</text>
   <text x="8" y="${H+12}" font-size="10" fill="currentColor" opacity=".7">${t.rum[0][0]}</text>
   ${ai>0?`<text x="${X(ai)}" y="${H+12}" font-size="10" fill="currentColor" opacity=".7" text-anchor="middle">투입후 ${t.rum[ai][0]}</text>`:""}
   <text x="${W-8}" y="${H+12}" font-size="10" fill="currentColor" opacity=".7" text-anchor="end">${t.rum[n-1][0]}</text></svg>
   <div class="note">회색 = 투입 전 · 남색 = 투입 ${t.end?"기간":"후"} · 음영 = 적응기간(비교 제외)${t.post?" · 주황 점선 = 종료 후":""}</div>`;
}
function metricTable(ms, cnt){
  const k = cnt?2:1;
  return `<div class="scroll"><table class="tbl" style="table-layout:fixed"><colgroup><col style="width:30%"><col style="width:30%"><col></colgroup>
  <tr><th class="l">지표</th><th>투입 전 → 후</th><th class="l">순효과 · 판정</th></tr>
  ${ms.map(m=>`<tr><td class="l" style="white-space:normal">${esc(m.name)}<br><small style="color:var(--sub)">${esc(m.unit)}</small></td>
   <td style="white-space:normal">${f1(m.before,k)} → <b>${f1(m.after,k)}</b>${m.post!=null?` → <span style="color:var(--high)">${f1(m.post,k)}</span>`:""}<br><small style="color:var(--sub)">${s1(m.delta,k)}${cnt?` · ${m.nb}→${m.na}두일`:""}${m.post!=null?" · 주황=종료 후":""}</small></td>
   <td class="l" style="white-space:normal"><b>${s1(m.net ?? m.delta,k)}</b> <span style="color:${VC[m.verdict]||'var(--sub)'};font-weight:${VC[m.verdict]?700:400}">${esc(m.verdict)}</span>
   <br><small style="color:var(--sub)">${m.ctrl==null?"대조 없음":`대조 ${s1(m.ctrl,k)}(${m.ctrl_n}곳)`} · p ${pv(m.p)}</small></td></tr>`).join("")}</table></div>`;
}
function trialCard(t){
  const done = t.beh.length || t.alerts.length;
  return `<div class="box" style="margin-bottom:14px"><div class="row"><div><div class="name">${esc(t.farm)}</div>
   <div style="font-weight:700;color:var(--navy)">${esc(t.product)}${t.kind?` <small style="color:var(--sub)">[${esc(t.kind)}]</small>`:""}</div></div>
   ${t.farm_id?`<button class="back" style="display:block" onclick="go('${t.farm_id}')">목장 ›</button>`:""}</div>
   <div class="meta">${t.end?`<b>투입 기간 ${t.start.slice(5)} ~ ${t.end.slice(5)}</b>`:`시작 ${t.start}`}${t.before?` · 비교: 전 ${t.before[0]}~${t.before[1]} vs ${t.end?"투입 중":"후"} ${t.after[0]}${t.after[1]?"~"+t.after[1]:"부터"} (적응 ${t.adapt}일 제외)`:""}${t.post?` · 종료 후 ${t.post[0]}~${t.post[1]}`:""}</div>
   <div class="meta">대상: ${esc(t.groups.join(", ")||"-")} · 상태: <b>${esc(t.status)}</b>${t.memo?` · ${esc(t.memo)}`:""}</div>
   ${done?`<ul class="hl" style="margin-top:8px">${t.summary.map(x=>`<li>${esc(x)}</li>`).join("")}</ul>
   ${rumChart(t)}
   ${t.beh.length?`<h2>그룹 행동 (일 평균)</h2>${metricTable(t.beh,false)}`:""}
   ${(t.temp||[]).length?`<h2>체온 — 우군 평균 체온 · 체온 상승 알림 당시 체온</h2>${metricTable(t.temp,false)}`:""}
   ${t.alerts.length?`<h2>건강알림 (100두·일당 두수)</h2>${metricTable(t.alerts,true)}`:""}`:""}
   ${(t.full||[]).length?trialDetail(t):""}
  </div>`;
}
const PH_BG = {"투입 전":"","적응":"background:rgba(255,193,7,.12)","투입":"background:rgba(47,117,181,.10)","종료 후":"background:rgba(237,125,49,.12)"};
function dayTable(rows){
  return `<div class="scroll" style="margin-top:6px;max-height:420px;overflow:auto"><table class="tbl"><tr><th>날짜</th><th>구분</th><th>반추(분)</th><th>누운(h)</th><th>우군 체온℃</th><th>체온상승 두수</th><th>평균 체온℃</th><th>반추감소 두수</th><th>건강알림 두수</th><th>고온</th></tr>
   ${rows.map(x=>`<tr style="${PH_BG[x.ph]||""}"><td>${x.d}</td><td>${x.ph}</td><td>${x.rum??"-"}</td><td>${x.lying??"-"}</td><td>${x.gt??""}</td><td>${x.tn||""}</td><td>${x.ta??""}</td><td>${x.rn||""}</td><td>${x.hn}</td><td>${x.hs||""}</td></tr>`).join("")}
   </table></div>`;
}
/* 보고서용 표: 투입 전 7일 · 투입 기간 · 종료 후 7일 — '복사'로 엑셀·한글·워드·PPT 에 그대로 붙여넣기 */
const REP_H = [["rum","우군 반추(분/일)"],["lying","누운 시간(시간/일)"],["gtemp","우군 평균 체온(℃)"],["temp_n","체온상승 두수"],
               ["temp_avg","알림 당시 체온(℃)"],["rum_n","반추감소 두수"],["health_n","건강알림 두수"]];
const REP_BG = {"투입(적응)":PH_BG["적응"]};
const repVal = v => v==null ? "" : v;
function repTsv(t, which){
  const R=t.rep, L=[];
  if(which!="rows"){ L.push(["구간","기간","일수",...REP_H.map(h=>h[1])].join("\t"));
    R.avg.forEach(a=>L.push([a.label,`${a.from}~${a.to}`,a.days,...REP_H.map(h=>repVal(a[h[0]]))].join("\t"))); }
  if(which=="all") L.push("");
  if(which!="avg"){ L.push(["날짜","구분",...REP_H.map(h=>h[1])].join("\t"));
    R.rows.forEach(x=>L.push([x.date,x.phase,...REP_H.map(h=>repVal(x[h[0]]))].join("\t"))); }
  return L.join("\n");
}
function repCopy(b, i, which){
  const t=D.trials[i], txt=repTsv(t, which), done=()=>{const o=b.textContent;b.textContent="복사됨 ✓";setTimeout(()=>b.textContent=o,1500);};
  const fb=()=>{const a=document.createElement("textarea");a.value=txt;a.style.position="fixed";a.style.opacity="0";document.body.appendChild(a);a.select();
    try{document.execCommand("copy");done();}catch(e){alert("복사 실패 — 표를 길게 눌러 직접 선택하세요");} a.remove();};
  if(navigator.clipboard&&window.isSecureContext) navigator.clipboard.writeText(txt).then(done,fb); else fb();
}
function repSection(t){
  const R=t.rep, i=D.trials.indexOf(t); if(!R||!R.rows.length) return "";
  const btn=(w,l)=>`<button type="button" class="ch${w=="all"?" on":""}" style="font-size:13px" onclick="repCopy(this,${i},'${w}')">${l}</button>`;
  return `<details style="margin-top:10px" open><summary style="cursor:pointer;font-weight:700;color:var(--navy)">보고서용 표 — 투입 전 7일 · 투입 기간 · 종료 후 7일 (${R.from.slice(5)} ~ ${R.to.slice(5)})</summary>
   <div class="row" style="justify-content:flex-start;gap:6px;margin:8px 0;flex-wrap:wrap">${btn("all","표 전체 복사")}${btn("avg","구간 평균만 복사")}${btn("rows","일별만 복사")}</div>
   <div class="scroll"><table class="tbl"><tr><th class="l">구간</th><th>기간</th>${REP_H.map(h=>`<th>${h[1]}</th>`).join("")}</tr>
    ${R.avg.map(a=>`<tr style="font-weight:700"><td class="l">${esc(a.label)}</td><td>${a.from.slice(5)}~${a.to.slice(5)}<br><small style="color:var(--sub)">${a.days}일</small></td>${REP_H.map(h=>`<td>${a[h[0]]??"-"}</td>`).join("")}</tr>`).join("")}</table></div>
   <div class="scroll" style="margin-top:6px;max-height:460px;overflow:auto"><table class="tbl"><tr><th>날짜</th><th>구분</th>${REP_H.map(h=>`<th>${h[1]}</th>`).join("")}</tr>
    ${R.rows.map(x=>`<tr style="${REP_BG[x.phase]||PH_BG[x.phase]||""}"><td>${x.date.slice(5)}</td><td>${x.phase}</td>${REP_H.map(h=>`<td>${x[h[0]]??""}</td>`).join("")}</tr>`).join("")}</table></div>
   <div class="note">복사 후 엑셀·한글·워드·PPT 표에 붙여넣기(Ctrl+V)하면 칸이 그대로 나뉩니다 · 반추·누운 시간·우군 체온 = 대상 그룹 평균 · 두수 = 그날 알림 난 개체 수(목장 전체) · 알림 당시 체온 = 그날 체온 상승 알림 체온값 평균 · 빈칸 = 자료 없음${CLOUD?" · 같은 표가 제출용 엑셀의 '보고서표' 시트에도 있습니다":""}</div></details>`;
}
function trialDetail(t){
  const ev=t.temp_events||[];
  const evIn = ev.filter(e=>e.phase=="투입"||e.phase=="적응");
  return `${repSection(t)}
   <details style="margin-top:6px"><summary style="cursor:pointer;font-weight:700;color:var(--navy)">개체별 체온 상승 알림 — 투입 기간 ${evIn.length}건 (전체 ${ev.length}건)</summary>
    <div class="scroll" style="margin-top:6px;max-height:360px;overflow:auto"><table class="tbl"><tr><th>발생 시각</th><th class="l">개체</th><th>알림</th><th>체온℃</th><th>구분</th></tr>
    ${ev.slice().reverse().map(e=>`<tr style="${PH_BG[e.phase]||""}"><td>${e.t.slice(5)}</td><td class="l"><b>${esc(e.label)}</b>${chartBtn(t.farm_id,e.aid,6,e.t)}</td><td>${e.kind}</td><td>${e.value??"-"}</td><td>${e.phase}</td></tr>${chartRow(5)}`).join("")||'<tr><td colspan="5">없음</td></tr>'}
    </table></div></details>
   <details style="margin-top:6px"><summary style="cursor:pointer;font-weight:700;color:var(--navy)">전체 기간 일별 — 투입 전 · 투입 · 종료 후 (${t.full.length}일)</summary>${dayTable(t.full)}</details>
   ${CLOUD?`<div class="row" style="justify-content:flex-start;margin-top:8px"><a class="ch on" href="/files/trialrep" style="text-decoration:none">제출용 보고서(엑셀) 받기</a></div>
   <div class="note">엑셀: 건마다 ① 보고서 본문(결론·우군 행동·체온·건강알림·그래프·방법) ② 보고서표(투입 전후 7일, 구간 평균) ③ 일별 전체 자료 ④ 개체별 체온 상승 알림</div>`:""}`;
}
function trialTab(){
  const ts = D.trials.filter(t=>!st.q || t.farm.includes(st.q) || t.product.includes(st.q));
  return `<input type="search" placeholder="목장·제품 검색" value="${esc(st.q)}" oninput="qIn(event,this)">
  ${ts.length ? ts.map(trialCard).join("") : `<div class="empty">등록된 투입 기록이 없습니다.<br>PC 의 9_TRIALS.bat 으로 투입기록.xlsx 를 열어 입력하세요.</div>`}
  <div class="note">순효과 = 이 목장 변화 − 같은 기간 대조 목장 변화 · p(대조보정) 0.05 미만이면 우연일 가능성 낮음 · 관찰 비교이므로 인과 단정 금지(날씨·사료로트·우군 변동 영향)</div>`;
}

/* ───── 집단신호 ───── */
function cluTab(){
  const fs = D.farms.filter(f=>f.cluster);
  return fs.length ? `<div class="cgrid">`+fs.map(f=>`<div class="card g-${f.grade}" onclick="go('${f.id}')"><div class="row"><div class="name">${esc(f.name)}</div>
   <span class="badge">${f.cluster.n}두</span></div><div class="meta">${f.cluster.from} ~ ${f.cluster.to}</div>
   <div style="margin-top:6px;font-size:14px">${esc(f.cluster.text)}</div><div class="meta">개체: ${f.cluster.animals.map(esc).join(", ")}</div></div>`).join("")+`</div>`
   + `<div class="note">단시간에 여러 개체가 체온·반추 알림 → 사료·급여·환경·전염성 질병 등 공통 원인 '의심' 신호(진단 아님)</div>`
   : `<div class="empty">집단신호 없음</div>`;
}

function anaBar(){
  return `<div class="subnav">${ANA.map(([k,l])=>`<button class="${st.tab==k?'on':''}" onclick="setTab('${k}')">${l}${k=='clu'&&D.clusters?` <b>${D.clusters}</b>`:""}</button>`).join("")}</div>`;
}
function moreTab(){
  const L = [["/heat","발정 모아보기","최근 48시간 발정 개체 · 그래프"],["/trial","비교시험","사료·첨가제 시험 등록·결과·엑셀/PPT"],
             ["/account","계정·파일","리포트 받기 · 엑셀 올리기 · 알림 켜기 · 새로고침"],["/guide","사용법","처음 쓰는 분을 위한 설명"]];
  return `<div class="cgrid">${L.map(([u,t,d])=>`<a class="card mlink" href="${u}"><div class="name">${t} ›</div><div class="meta">${d}</div></a>`).join("")}</div>`;
}
function viewHtml(){
  const m = location.hash.match(/f=([^&]+)/);
  if(st.tab=="farm") return farmTab(m ? decodeURIComponent(m[1]) : null);
  if(st.tab=="more") return moreTab();
  if(ANA.some(a=>a[0]==st.tab)) return anaBar() + qwrap({sum:sumTab, trend:trendTab, hist:histTab, tr:trTab, trial:trialTab, beh:behTab, clu:cluTab}[st.tab]())
    + `<div class="foot">센서 알림·행동지표 기반 선별 자료(진단 아님) · 외부 공유 금지</div>`;
  const view = {today:todayTab, sum:sumTab, trend:trendTab, hist:histTab, tr:trTab, trial:trialTab, beh:behTab, clu:cluTab}[st.tab];
  return qwrap(view()) + `<div class="foot">센서 알림·행동지표 기반 선별 자료(진단 아님) · 외부 공유 금지</div>`;
}
function render(keepFocus){
  const m = location.hash.match(/f=([^&]+)/);
  if(m) st.tab = "farm";
  const cur = navOf(st.tab), go2 = k => k=="ana" ? (ANA.some(a=>a[0]==st.lastAna)?st.lastAna:"sum") : k;
  const badge = k => k=="today" ? D.farms.filter(f=>f.grade=="긴급"||f.grade=="우선").length : 0;
  $("#tabs").innerHTML = NAV.map(([k,l])=>`<button class="${cur==k?'on':''}" onclick="setTab('${go2(k)}')">${l}${badge(k)?` <span class="nb">${badge(k)}</span>`:""}</button>`).join("");
  $("#bnav").innerHTML = NAV.map(([k,l])=>`<button class="${cur==k?'on':''}" onclick="setTab('${go2(k)}')"><svg viewBox="0 0 24 24" aria-hidden="true">${ICON[k]}</svg><span>${l}</span>${badge(k)?`<i>${badge(k)}</i>`:""}</button>`).join("");
  const pos = keepFocus ? document.activeElement?.selectionStart : null;
  $("#app").innerHTML = viewHtml();
  if(keepFocus){ const i=$("input[type=search]"); if(i){ i.focus(); i.setSelectionRange(pos,pos); } }
  else if(m && window.innerWidth<=900) window.scrollTo(0,0);
}
function setTab(k){ st.tab=k; if(ANA.some(a=>a[0]==k)) st.lastAna=k; st.sortK=null; save(); window.scrollTo(0,0); if(location.hash) history.replaceState(null,"",location.pathname); render(); }
window.addEventListener("hashchange", () => render());
loadCT();      // PC 는 바로, 클라우드는 받아온 뒤 다시 그림
loadSent();
render();
// 클라우드: 다른 기기에서 쓴 메모·체크를 받아와 화면 갱신 (입력 중인 메모는 덮어쓰지 않음)
if (CLOUD) {
  fetch("/api/notes", {credentials:"same-origin"}).then(r => r.ok ? r.json() : {}).then(d => {
    let changed = false;
    for (const [k, v] of Object.entries(d || {})) {
      if (!NOTE_KEY.test(k)) continue;
      try { if (localStorage.getItem(k) !== JSON.stringify(v)) { localStorage.setItem(k, JSON.stringify(v)); changed = true; } } catch(e) {}
    }
    // 이 기기에만 있던 예전 메모·체크는 서버로 올림
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (NOTE_KEY.test(k) && !(k in (d || {}))) pushNote(k, JSON.parse(localStorage.getItem(k)));
      }
    } catch(e) {}
    if (changed && document.activeElement?.tagName !== "TEXTAREA") render();
  }).catch(() => {});
}
// 아이폰 홈 화면 앱: HTTPS 로 열렸을 때 마지막 화면을 저장(오프라인에서도 열림)
__NAV_JS__
// 클라우드: 켜 둔 앱으로 돌아오거나 10분마다, 서버에 새 화면이 있으면 자동으로 새로 불러옴(입력 중이면 미룸)
if (CLOUD && CLOUD.v) {
  let busy = false;
  const chk = () => { if(busy || document.hidden) return; busy = true;
    fetch("/api/version", {credentials:"same-origin", cache:"no-store"}).then(r=>r.ok?r.json():null).then(d=>{
      const typing = ["INPUT","TEXTAREA","SELECT"].includes(document.activeElement?.tagName);
      if(d && d.v > CLOUD.v && !typing) location.reload();
    }).catch(()=>{}).finally(()=>{ busy = false; }); };
  document.addEventListener("visibilitychange", chk); window.addEventListener("focus", chk); setInterval(chk, 600000); chk();
}
if ("serviceWorker" in navigator && window.isSecureContext && location.protocol !== "file:") {
  navigator.serviceWorker.register("sw.js").catch(() => {});
}
</script></body></html>
"""
