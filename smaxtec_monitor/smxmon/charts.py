"""개체 그래프 — smaXtec 센서 시계열(체온·활동·반추)을 필요할 때만 받아 그리기.

- 핵심 지표만: 체온(음수 영향 제외 값 우선), 활동, 반추. 기간 기본 7일, 1시간 평균.
- 화면에서 '그래프'를 누를 때만 조회(자동 대량 조회 없음) · 같은 소는 1시간 동안 저장본 사용 · 서버 전체 시간당 조회 한도.
- 알림(발정·체온·반추 등) 시각을 그래프에 세로선으로 표시.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .api_client import to_local_naive

# 표시 이름 · 후보 지표(앞쪽 우선) · 그럴듯한 값 범위
METRICS = {
    "temp": ("체온", ("temp_without_drink_cycles", "temp"), (30.0, 45.0)),
    "act": ("활동", ("act_index", "act"), (-1e9, 1e9)),
    "rum": ("반추", ("rum_index", "rum"), (-1e9, 1e9)),
}
MARK = {"HEAT": "발정", "TEMP_HIGH": "체온상승", "TEMP_LOW": "체온저하", "RUMINATION_DROP": "반추감소",
        "CALVING": "분만", "ACTIVITY_DROP": "활동저하", "KETOSIS": "케토시스", "MASTITIS": "유방염"}
CACHE_TTL = 3600
HOURLY_LIMIT = 150          # 서버 전체 시간당 smaXtec 조회(그래프) 한도
_lock = threading.Lock()
_calls: list[float] = []
SECONDS = {"s", "sec", "secs", "second", "seconds", "초"}


def rum_minutes(unit: str | None, values: list[float]) -> tuple[float, str]:
    """반추를 '분'으로 — smaXtec 단위가 초이면(또는 단위 없이 값이 하루 1440 넘으면) 60으로 나눔. (나눌 값, 표시 단위)"""
    u = (unit or "").strip().lower()
    if u in SECONDS or (not u and values and max(values) > 1440):
        return 60.0, "분"
    if u in {"min", "mins", "minute", "minutes", "분"}:
        return 1.0, "분"
    return 1.0, unit or ""
_metric_names: dict[str, list[str]] = {}


class ChartLimit(Exception):
    pass


def pick(available: list[str]) -> dict[str, str]:
    """사용 가능 지표 → {temp: 'temp_without_drink_cycles', ...}."""
    out = {}
    for key, (_, cands, _) in METRICS.items():
        name = next((c for c in cands if c in available), None)
        if name is None:
            name = next((a for a in available if a.startswith(cands[-1])), None)
        if name:
            out[key] = name
    return out


def _ts(v: Any, tz: str) -> str | None:
    try:
        if isinstance(v, (int, float)):
            v = datetime.fromtimestamp(v / 1000 if v > 1e11 else v, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
        return to_local_naive(str(v), tz).strftime("%Y-%m-%d %H:%M")
    except (ValueError, OSError, OverflowError):
        return None


def parse_points(data: Any, tz: str) -> list[list[Any]]:
    """API data → [[ 'YYYY-MM-DD HH:MM', 값 ], ...] (여러 모양 허용)."""
    if isinstance(data, dict):
        for k in ("data", "values", "points"):
            if isinstance(data.get(k), list):
                data = data[k]
                break
        else:
            data = [[k, v] for k, v in data.items()]
    pts = []
    for it in data or []:
        if isinstance(it, (list, tuple)) and len(it) >= 2:
            t, v = it[0], it[1]
        elif isinstance(it, dict):
            t = next((it[k] for k in ("ts", "timestamp", "time", "date", "x") if k in it), None)
            v = next((it[k] for k in ("value", "mean", "avg", "y", "v") if k in it), None)
        else:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        s = _ts(t, tz)
        if s:
            pts.append([s, round(float(v), 2)])
    pts.sort(key=lambda p: p[0])
    return pts


def build(raw: list[dict[str, Any]], names: dict[str, str], tz: str) -> dict[str, Any]:
    rev = {v: k for k, v in names.items()}
    series = {}
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        key = rev.get(str(item.get("metric")))
        if not key:
            continue
        lo, hi = METRICS[key][2]
        pts = [p for p in parse_points(item.get("data"), tz) if lo <= p[1] <= hi]
        if pts:
            unit = item.get("unit") or ""
            if key == "rum":
                div, unit = rum_minutes(unit, [v for _, v in pts])
                pts = [(t, round(v / div, 1)) for t, v in pts]
            series[key] = {"name": METRICS[key][0], "unit": unit, "pts": pts}
    return series


def marks(conn: sqlite3.Connection, farm_id: str, animal_id: str, start: datetime, end: datetime) -> list[dict[str, str]]:
    q = ("SELECT alert_type, occurred_at FROM alerts WHERE farm_id=? AND animal_id=? AND occurred_at BETWEEN ? AND ? "
         "ORDER BY occurred_at")
    out, seen = [], set()
    for t, at in conn.execute(q, (farm_id, animal_id, start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S"))):
        lab = MARK.get(t)
        if lab and (lab, at[:13]) not in seen:
            seen.add((lab, at[:13]))
            out.append({"t": at[:16], "label": lab})
    return out


def _take_call() -> None:
    with _lock:
        now = time.time()
        _calls[:] = [c for c in _calls if now - c < 3600]
        if len(_calls) >= HOURLY_LIMIT:
            raise ChartLimit("그래프 조회가 많아 잠시 쉬는 중입니다(서버 보호). 잠시 뒤 다시 눌러 주세요.")
        _calls.append(now)


def animal_chart(api, conn: sqlite3.Connection, farm_id: str, animal_id: str, cache_dir: Path, *,
                 days: int = 7, center: datetime | None = None, tz: str = "Asia/Seoul",
                 now: datetime | None = None) -> dict[str, Any]:
    """그래프 자료(JSON). center 를 주면 그 시각 앞뒤로(투입비교 체온 알림 확인용)."""
    days = max(2, min(int(days), 21))
    now = (now or datetime.now()).replace(second=0, microsecond=0)
    if center:
        end = min(now, center + timedelta(days=days / 2))
        start = end - timedelta(days=days)
    else:
        end, start = now, now - timedelta(days=days)
    key = f"{farm_id}_{animal_id}_{days}_{start:%Y%m%d%H}"
    path = Path(cache_dir) / (''.join(c for c in key if c.isalnum() or c in "_-") + ".json")
    if path.exists() and time.time() - path.stat().st_mtime < CACHE_TTL:
        out = json.loads(path.read_text(encoding="utf-8"))
        out["cached"] = True
        return out
    _take_call()
    names = _metric_names.get("animals")
    if names is None:
        try:
            names = api.data_metrics("animals", animal_id)
        except Exception:   # noqa: BLE001 — 목록 조회가 안 되면 기본 이름으로
            names = []
        if names:
            _metric_names["animals"] = names
    chosen = pick(names) if names else {k: v[1][0] for k, v in METRICS.items()}
    raw = api.data_series("animals", animal_id, list(chosen.values()), start, end, "hourly")
    series = build(raw, chosen, tz)
    if not series and names == []:     # 기본 이름이 틀렸을 수 있음 → 다른 후보로 한 번 더
        chosen = {k: v[1][-1] for k, v in METRICS.items()}
        series = build(api.data_series("animals", animal_id, list(chosen.values()), start, end, "hourly"), chosen, tz)
    out = {"from": start.strftime("%Y-%m-%d %H:%M"), "to": end.strftime("%Y-%m-%d %H:%M"), "series": series,
           "marks": marks(conn, farm_id, animal_id, start, end), "center": center.strftime("%Y-%m-%d %H:%M") if center else None}
    if not series:
        out["note"] = "smaXtec 에서 받은 그래프 자료가 없습니다(센서 미장착·통신 공백일 수 있음)."
        out["raw_metrics"] = [str(i.get("metric")) for i in raw if isinstance(i, dict)][:6]
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        for old in sorted(path.parent.glob("*.json"), key=lambda p: p.stat().st_mtime)[:-400]:
            old.unlink(missing_ok=True)
    return out


# ───────── 화면용 그리기 (발정 화면·앱 공용) ─────────
CHART_JS = r"""
function smxDraw(d){
  const S=d.series||{}, keys=["temp","act","rum"].filter(k=>S[k]&&S[k].pts.length>1);
  if(!keys.length) return `<div class="sub" style="padding:6px 0">${d.note||"그래프 자료 없음"}</div>`;
  const t0=new Date(d.from.replace(" ","T")).getTime(), t1=new Date(d.to.replace(" ","T")).getTime();
  const W=340,H=78,L=34,R=6, X=s=>L+(new Date(s.replace(" ","T")).getTime()-t0)/(t1-t0)*(W-L-R);
  const COL={temp:"#c0392b",act:"#2f75b5",rum:"#1e7b34"}, MC={"발정":"#d63384","체온상승":"#c0392b","체온저하":"#6c757d","반추감소":"#1e7b34","분만":"#7b4fb5"};
  let days=""; for(let t=new Date(d.from.slice(0,10)+"T00:00").getTime()+864e5;t<t1;t+=864e5){const x=L+(t-t0)/(t1-t0)*(W-L-R);
    days+=`<line x1="${x}" x2="${x}" y1="2" y2="${H}" stroke="currentColor" opacity=".08"/>`;}
  const marks=(d.marks||[]).map(m=>`<line x1="${X(m.t)}" x2="${X(m.t)}" y1="2" y2="${H}" stroke="${MC[m.label]||"#999"}" stroke-width="1.5" stroke-dasharray="3 2"/>`).join("");
  const cen=d.center?`<line x1="${X(d.center)}" x2="${X(d.center)}" y1="2" y2="${H}" stroke="#ed7d31" stroke-width="2"/>`:"";
  const panels=keys.map(k=>{const p=S[k].pts, v=p.map(x=>x[1]); let mn=Math.min(...v), mx=Math.max(...v);
    if(k=="temp"){mn=Math.min(mn,38.5);mx=Math.max(mx,40.0);} const pad=(mx-mn)*.08||1; mn-=pad; mx+=pad;
    const Y=y=>H-4-(y-mn)/(mx-mn)*(H-10);
    let path="",prev=null; for(const [t,y] of p){const x=X(t), tt=new Date(t.replace(" ","T")).getTime();
      path+=(prev&&tt-prev<3*36e5?"L":"M")+x.toFixed(1)+","+Y(y).toFixed(1); prev=tt;}
    const ref=k=="temp"?`<line x1="${L}" x2="${W-R}" y1="${Y(39.5)}" y2="${Y(39.5)}" stroke="#c0392b" opacity=".25" stroke-dasharray="2 3"/><text x="${W-R}" y="${Y(39.5)-2}" font-size="8" text-anchor="end" fill="#c0392b" opacity=".6">39.5</text>`:"";
    const f=k=="temp"?(x=>x.toFixed(1)):(x=>Math.round(x));
    return `<div style="font-size:13.5px;font-weight:800;color:${COL[k]};margin-top:4px">${S[k].name}${S[k].unit?` <span class="sub" style="font-weight:400">(${S[k].unit})</span>`:""}</div>
     <svg viewBox="0 0 ${W} ${H+2}" width="100%" style="max-width:560px;display:block">${days}${ref}${marks}${cen}
     <path d="${path}" fill="none" stroke="${COL[k]}" stroke-width="1.6"/>
     <text x="2" y="10" font-size="9" fill="currentColor" opacity=".6">${f(mx-pad)}</text><text x="2" y="${H-2}" font-size="9" fill="currentColor" opacity=".6">${f(mn+pad)}</text></svg>`;}).join("");
  const lg=[...new Set((d.marks||[]).map(m=>m.label))].map(l=>`<span style="color:${MC[l]||"#999"}">┆${l}</span>`).join(" ");
  return panels+`<div class="sub" style="font-size:12.5px;display:flex;justify-content:space-between"><span>${d.from.slice(5,16)}</span><span>${d.to.slice(5,16)}</span></div>
   <div class="sub" style="font-size:12.5px">1시간 평균 · 세로 점선 = 알림 ${lg}${d.center?' · <span style="color:#ed7d31">│알림 시각</span>':""}${d.cached?" · 1시간 내 저장본":""}</div>`;
}
function smxTipShow(svg,ev){
  const D=JSON.parse(svg.dataset.tip), n=D.d.length, tip=svg.parentNode.querySelector('.xt'), ln=svg.querySelector('.xl');
  if(!tip||n<2) return;
  tip.style.cssText='position:absolute;top:4px;min-width:130px;max-width:230px;padding:6px 8px;border-radius:8px;background:rgba(27,36,48,.92);color:#fff;font-size:12px;line-height:1.45;pointer-events:none;z-index:2';
  const pt=ev.touches?ev.touches[0]:ev, b=svg.getBoundingClientRect(), x=(pt.clientX-b.left)/b.width*D.W;
  const i=Math.max(0,Math.min(n-1,Math.round((x-D.L)/((D.W-D.L-D.R)/(n-1))))), xi=D.L+i*(D.W-D.L-D.R)/(n-1);
  ln.setAttribute('x1',xi);ln.setAttribute('x2',xi);ln.setAttribute('opacity','.35');
  tip.innerHTML=`<b>${D.d[i]}</b> <span style="opacity:.7">${D.ph[i]||""}</span>`+D.lab.map((l,j)=>`<br>${D.c?`<i style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${D.c[j]};margin-right:4px"></i>`:""}${l}: <b>${D.s[j][i]??'-'}</b>`).join('');
  const tw=tip.offsetWidth||150, left=xi/D.W*b.width;tip.style.left=Math.min(Math.max(0,left-tw/2),b.width-tw)+'px';
}
function smxTipHide(svg){const t=svg.parentNode.querySelector('.xt'),l=svg.querySelector('.xl');if(t)t.style.display='none';if(l)l.setAttribute('opacity','0');}
if(!window.smxTipOn){window.smxTipOn=1;let cur=null;           // 그래프 수치 표시 — 문서 전체 위임(다시 그려도 동작)
  const mv=ev=>{const s=ev.target&&ev.target.closest?ev.target.closest('svg.xc'):null;
    if(cur&&cur!==s){smxTipHide(cur);cur=null;} if(s){cur=s;smxTipShow(s,ev);}};
  document.addEventListener('mousemove',mv);document.addEventListener('touchstart',mv,{passive:true});document.addEventListener('touchmove',mv,{passive:true});}
const SMX_HERD={};
function smxHerdBox(fid){const h=SMX_HERD[fid];return `<div id="herd-${fid}" style="${h&&h.open?"":"display:none"}">${h&&h.open?h.html:""}</div>`;}
function smxHerd(btn,fid,d){
  const box=document.getElementById("herd-"+fid); if(!box) return;
  const h=SMX_HERD[fid]||(SMX_HERD[fid]={});
  if(h.open&&!d){h.open=false;box.style.display="none";return;}
  h.open=true;box.style.display="";
  box.innerHTML='<span class="sub">smaXtec 에서 우군 자료를 불러오는 중… (처음엔 수십 초)</span>';
  fetch(`/api/herd?f=${encodeURIComponent(fid)}&d=${d||h.d||30}`,{credentials:"same-origin"}).then(r=>r.json().then(j=>({ok:r.ok,j}))).then(({ok,j})=>{
    h.d=d||h.d||30; h.html=ok?j.html:`<span class="sub">${j.error||"불러오기 실패"}</span>`; box.innerHTML=h.html;
  }).catch(()=>{box.innerHTML='<span class="sub">연결 실패</span>';});
}
document.addEventListener('click',ev=>{const b=ev.target.closest&&ev.target.closest('[data-hd]');if(!b)return;
  const box=b.closest('[id^="herd-"]');if(box)smxHerd(null,box.id.slice(5),+b.dataset.hd);});
function smxChart(btn,url){
  let box=btn.closest("tr")?btn.closest("tr").nextElementSibling:btn.nextElementSibling;
  if(!box||!box.classList.contains("smxc")) return;
  if(box.dataset.open=="1"){box.dataset.open="0";box.style.display="none";return;}
  box.dataset.open="1";box.style.display="";
  const cell=box.querySelector(".smxcb")||box; cell.innerHTML='<span class="sub">smaXtec 에서 불러오는 중…</span>';
  fetch(url,{credentials:"same-origin"}).then(r=>r.json().then(j=>({ok:r.ok,j}))).then(({ok,j})=>{
    cell.innerHTML=ok?smxDraw(j):`<span class="sub">${j.error||"불러오기 실패"}</span>`;}).catch(()=>{cell.innerHTML='<span class="sub">연결 실패</span>';});
}
"""
