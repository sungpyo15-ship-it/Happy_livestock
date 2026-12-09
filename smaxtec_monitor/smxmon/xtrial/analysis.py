"""비교시험 결과 계산.

구간: 투입 전(pre_days) · 적응(adapt, 비교 제외) · 투입(시작+적응 ~ 종료일/어제) · 종료 후(post_days)
설계:
  prepost  한 목장(대상 우군) 투입 전 vs 투입 — 일별 값 Welch t
  farms    시험 목장 vs 대조 목장 — 차이의 차이(DiD): 일별 (시험−대조) 값을 투입 전 vs 투입 Welch t
  animals  개체 시험군 vs 대조군 — 개체별 (투입 − 투입 전) 변화량을 두 군 Welch t (대조군 없으면 변화량 0 검정)
건강 메시지: (개체·날짜·종류) 중복 제외 발생 두수 → 100두·일당. 투입 전 vs 투입 포아송 정확검정(대조 있으면 대조 변화율로 보정).
"""
from __future__ import annotations

import math
import re
import sqlite3
import statistics
from datetime import date, datetime, timedelta
from typing import Any

from ..trials import _betai, rate_p, welch_p
from .fetch import METRICS, Fetcher
from .store import days

DESIGNS = {"prepost": "한 목장 투입 전후", "farms": "시험 목장 vs 대조 목장", "animals": "개체 시험군 vs 대조군"}
GOOD = {"rum": 1, "act": 0, "temp": 0, "water": 1}          # 1 = 늘면 개선, 0 = 방향 판정 없이 증가·감소만
LACT_KW = ("착유", "lact", "milk", "비유")
PH = ("투입 전", "적응", "투입", "종료 후")
# 착유우 하루 반추 시간(분) 구간 — (하한, 상한, 구간, 판정)
RUM_BANDS = [(None, 400, "400분 미만", "위험"), (400, 450, "400~450분", "부족"), (450, 500, "450~500분", "보통"),
             (500, 550, "500~550분", "양호"), (550, None, "550분 이상", "우수")]


def rum_band(v: float | None) -> int | None:
    if v is None:
        return None
    for i, (lo, hi, _, _) in enumerate(RUM_BANDS):
        if (lo is None or v >= lo) and (hi is None or v < hi):
            return i
    return None


def rum_band_label(v: float | None) -> str:
    i = rum_band(v)
    return "" if i is None else f"{RUM_BANDS[i][2]} {RUM_BANDS[i][3]}"


def one_sample_p(xs: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    sd = statistics.stdev(xs)
    m = statistics.mean(xs)
    if sd == 0:
        return 1.0 if m == 0 else 0.0
    t = m / (sd / math.sqrt(len(xs)))
    df = len(xs) - 1
    return _betai(df / 2, 0.5, df / (df + t * t))


def verdict(eff: float | None, p: float | None, good: int) -> str:
    if eff is None:
        return "자료 부족"
    if eff == 0 or p is None:
        return "차이 불분명" if eff == 0 or good else ("증가" if eff > 0 else "감소") + " (검정 불가)"
    if good == 0:
        d = "증가" if eff > 0 else "감소"
        return f"{d}(유의)" if p < 0.05 else f"{d} 경향" if p < 0.2 else "차이 불분명"
    better = eff * good > 0
    if p < 0.05:
        return "개선(유의)" if better else "악화(유의)"
    if p < 0.2:
        return "개선 경향" if better else "악화 경향"
    return "차이 불분명"


def _d(s: str | None) -> date | None:
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date() if s else None
    except ValueError:
        return None


def phases(t: dict[str, Any], today: date) -> dict[str, tuple[date, date] | None]:
    y = today - timedelta(days=1)
    start, end = _d(t["start"]), _d(t.get("end"))
    adapt, pre_n, post_n = int(t.get("adapt") or 0), int(t.get("pre_days") or 7), int(t.get("post_days") or 7)
    pre = (start - timedelta(days=pre_n), start - timedelta(days=1))
    ad = (start, start + timedelta(days=adapt - 1)) if adapt > 0 else None
    tr0 = start + timedelta(days=adapt)
    tr = (tr0, min(end or y, y))
    post = (end + timedelta(days=1), min(end + timedelta(days=post_n), y)) if end and end < y else None
    return {"투입 전": pre, "적응": ad, "투입": tr if tr[1] >= tr[0] else None,
            "종료 후": post if post and post[1] >= post[0] else None}


def phase_of(d: date, ph: dict[str, tuple[date, date] | None]) -> str | None:
    for k in PH:
        r = ph.get(k)
        if r and r[0] <= d <= r[1]:
            return k
    return None


def split_labels(s: str | None) -> list[str]:
    return [x for x in re.split(r"[\s,，;/]+", s or "") if x]


def resolve_animals(conn: sqlite3.Connection, farm_id: str, labels: list[str]) -> tuple[list[tuple[str, str]], list[str]]:
    """소 번호(관리번호·이표 끝자리) → [(animal_id, 표시번호)], 못 찾은 번호."""
    rows = conn.execute("SELECT animal_id, COALESCE(label, official_id, animal_id) lab, official_id FROM animals WHERE farm_id=?",
                        (farm_id,)).fetchall()
    found, miss = [], []
    for lab in labels:
        hit = [r for r in rows if str(r[1]) == lab] or [r for r in rows if r[2] and str(r[2]).endswith(lab) and len(lab) >= 4]
        if len(hit) == 1:
            found.append((str(hit[0][0]), str(hit[0][1])))
        else:
            miss.append(lab + ("(여러 마리)" if hit else ""))
    seen, out = set(), []
    for a in found:
        if a[0] not in seen:
            seen.add(a[0])
            out.append(a)
    return out, miss


def pick_groups(groups: list[dict[str, Any]], kw: list[str]) -> list[dict[str, Any]]:
    gs = [g for g in groups if len(g["animal_ids"]) >= 3]
    if kw:
        return [g for g in gs if any(k.lower() in g["name"].lower() for k in kw)]
    return [g for g in gs if any(k in g["name"].lower() for k in LACT_KW)] or gs


def phase_stats(r: tuple[date, date] | None, series: dict[str, float]) -> dict[str, Any] | None:
    """구간 최저·최고(날짜)·표준편차."""
    if not r:
        return None
    pts = [(str(d), series[str(d)]) for d in days(*r) if str(d) in series]
    if not pts:
        return None
    lo, hi = min(pts, key=lambda x: x[1]), max(pts, key=lambda x: x[1])
    return {"min": lo[1], "min_d": lo[0], "max": hi[1], "max_d": hi[0],
            "sd": statistics.stdev([v for _, v in pts]) if len(pts) >= 2 else None, "n": len(pts)}


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def compute(t: dict[str, Any], fx: Fetcher, conn: sqlite3.Connection, mapper, today: date | None = None,
            farm_names: dict[str, str] | None = None) -> dict[str, Any]:
    today = today or date.today()
    farm_names = farm_names or {}
    ph = phases(t, today)
    warn: list[str] = []
    w0 = ph["투입 전"][0]
    w1 = max(r[1] for r in ph.values() if r)
    design = t.get("design", "prepost")
    kw = split_labels((t.get("groups") or "").replace(" ", ","))
    lab_of: dict[str, str] = {r[0]: str(r[1]) for r in conn.execute(
        "SELECT animal_id, COALESCE(label, official_id, animal_id) FROM animals")}

    # ── 군 구성 ──
    def group_arm(key, label, farms):
        units, animals, desc = [], set(), []
        for fid in farms:
            gs = pick_groups(fx.groups(fid), kw)
            if not gs:
                warn.append(f"{farm_names.get(fid, fid)}: 조건에 맞는 우군 없음(우군 이름 확인)")
            for g in gs:
                units.append(("groups", g["id"], len(g["animal_ids"])))
                animals |= set(g["animal_ids"])
            desc.append(f"{farm_names.get(fid, fid)}({', '.join(g['name'] for g in gs) or '-'})")
        return {"key": key, "label": label, "farms": list(farms), "units": units, "animals": animals,
                "n": len(animals), "desc": " · ".join(desc)}

    if design == "farms":
        arms = [group_arm("test", "시험 목장", t.get("test_farms") or []),
                group_arm("ctrl", "대조 목장", t.get("ctrl_farms") or [])]
    elif design == "animals":
        fid = t["farm"]
        arms = []
        for key, label, txt in (("test", "시험군", t.get("test_animals")), ("ctrl", "대조군", t.get("ctrl_animals"))):
            labels = split_labels(txt)
            if not labels:
                continue
            found, miss = resolve_animals(conn, fid, labels)
            if miss:
                warn.append(f"{label} 못 찾은 소 번호: {', '.join(miss[:15])}")
            arms.append({"key": key, "label": label, "farms": [fid], "units": [("animals", a, 1) for a, _ in found],
                         "animals": {a for a, _ in found}, "n": len(found),
                         "desc": f"{farm_names.get(fid, fid)} {len(found)}두: " + ", ".join(lab for _, lab in found[:40])})
    else:
        arms = [group_arm("test", "투입 우군", [t["farm"]])]
    arms = [a for a in arms if a["units"]]
    if not arms or arms[0]["key"] != "test":
        return {"error": "시험 대상(우군·개체)을 찾지 못했습니다. " + " / ".join(warn), "warnings": warn}

    # ── 일평균 ──
    per_unit: dict[str, dict[str, dict[str, dict[str, float]]]] = {}    # arm → ref → metric → date → v
    for a in arms:
        per_unit[a["key"]] = {ref: fx.daily(kind, ref, w0, w1) for kind, ref, _ in a["units"]}
    daily_arm: dict[str, dict[str, dict[str, float]]] = {}             # arm → metric → date → 가중평균
    for a in arms:
        wts = {ref: n for _, ref, n in a["units"]}
        out: dict[str, dict[str, float]] = {}
        for k in list(METRICS) + ["temp_max"]:
            for d in days(w0, w1):
                ds = str(d)
                vs = [(per_unit[a["key"]][ref].get(k, {}).get(ds), wts[ref]) for ref in wts]
                vs = [(v, w) for v, w in vs if v is not None]
                if vs:
                    out.setdefault(k, {})[ds] = sum(v * w for v, w in vs) / sum(w for _, w in vs)
        daily_arm[a["key"]] = out
    has_ctrl = len(arms) > 1
    units = {k: fx.unit(k) for k in METRICS}

    def in_ph(name: str, series: dict[str, float]) -> list[float]:
        r = ph.get(name)
        return [series[str(d)] for d in days(*r) if str(d) in series] if r else []

    # ── 지표 비교 ──
    metrics = []
    for k, (name, _, _) in METRICS.items():
        row: dict[str, Any] = {"key": k, "name": name, "unit": units[k], "good": GOOD[k]}
        for a in arms:
            s = daily_arm[a["key"]].get(k, {})
            row[a["key"]] = {p: _mean(in_ph(p, s)) for p in ("투입 전", "투입", "종료 후")}
            row[a["key"]]["n"] = {p: len(in_ph(p, s)) for p in ("투입 전", "투입", "종료 후")}
            row[a["key"]]["stats"] = {p: phase_stats(ph.get(p), s) for p in ("투입 전", "투입", "종료 후")}
        tt = row["test"]
        if tt["투입 전"] is None and tt["투입"] is None:
            continue
        dt = None if None in (tt["투입 전"], tt["투입"]) else tt["투입"] - tt["투입 전"]
        row["delta"] = dt
        p = None
        if design == "animals":
            deltas = {}
            for a in arms:
                ds = []
                for ref in per_unit[a["key"]]:
                    s = per_unit[a["key"]][ref].get(k, {})
                    b, af = in_ph("투입 전", s), in_ph("투입", s)
                    if len(b) >= 3 and len(af) >= 3:
                        ds.append(statistics.mean(af) - statistics.mean(b))
                deltas[a["key"]] = ds
            row["n_animals"] = {a: len(v) for a, v in deltas.items()}
            if has_ctrl and deltas.get("ctrl"):
                row["delta"] = _mean(deltas["test"])
                row["ctrl_delta"] = _mean(deltas["ctrl"])
                row["net"] = None if None in (row["delta"], row["ctrl_delta"]) else row["delta"] - row["ctrl_delta"]
                p = welch_p(deltas["ctrl"], deltas["test"])
            else:
                row["delta"] = _mean(deltas["test"])
                p = one_sample_p(deltas["test"])
        elif has_ctrl:
            cs, ts = daily_arm["ctrl"].get(k, {}), daily_arm["test"].get(k, {})
            cc = row["ctrl"]
            row["ctrl_delta"] = None if None in (cc["투입 전"], cc["투입"]) else cc["투입"] - cc["투입 전"]
            row["net"] = None if None in (dt, row["ctrl_delta"]) else dt - row["ctrl_delta"]
            diff = {d: ts[d] - cs[d] for d in ts if d in cs}
            p = welch_p(in_ph("투입 전", diff), in_ph("투입", diff))
        else:
            s = daily_arm["test"].get(k, {})
            p = welch_p(in_ph("투입 전", s), in_ph("투입", s))
        if k == "temp" and any(daily_arm[a["key"]].get("temp_max") for a in arms):    # 하루 중 최고(시간별 우군 평균)
            row["peak"] = {}
            for a in arms:
                sm = daily_arm[a["key"]].get("temp_max", {})
                row["peak"][a["key"]] = {p_: {"mean": _mean(in_ph(p_, sm)), **(phase_stats(ph.get(p_), sm) or {})}
                                         for p_ in ("투입 전", "투입", "종료 후")}
        row["p"] = p
        eff = row.get("net") if row.get("net") is not None else row["delta"]
        row["verdict"] = verdict(eff, p, GOOD[k])
        metrics.append(row)

    # ── 건강 메시지 ──
    health = set(mapper.codes("health")) - {"PH_LOW"}
    farms_all = sorted({f for a in arms for f in a["farms"]})
    q = (f"SELECT farm_id, animal_id, alert_type, occurred_at FROM alerts WHERE farm_id IN ({','.join('?' * len(farms_all))}) "
         "AND occurred_at >= ? AND occurred_at < ?")
    rows = conn.execute(q, (*farms_all, f"{w0} 00:00:00", f"{w1 + timedelta(days=1)} 00:00:00")).fetchall()
    cnt: dict[str, dict[str, dict[str, set]]] = {a["key"]: {} for a in arms}
    events = []
    for fid, aid, typ, at in rows:
        arm = next((a for a in arms if aid in a["animals"] and fid in a["farms"]), None)
        if not arm or typ not in health:
            continue
        d = _d(at)
        p_ = phase_of(d, ph)
        if not p_:
            continue
        c = cnt[arm["key"]]
        c.setdefault(typ, {}).setdefault(p_, set()).add((aid, str(d)))
        c.setdefault("_H", {}).setdefault(p_, set()).add((aid, str(d)))
        events.append({"t": at[:16], "arm": arm["label"], "animal": lab_of.get(aid, aid), "aid": aid, "farm": fid,
                       "type": mapper.label(typ), "phase": p_})
    events.sort(key=lambda e: e["t"], reverse=True)

    def pdays(name):
        r = ph.get(name)
        return (r[1] - r[0]).days + 1 if r else 0
    messages = []
    for typ in ["_H"] + sorted(health, key=lambda x: mapper.label(x)):
        if not any(typ in cnt[a["key"]] for a in arms):
            continue
        row = {"key": typ, "name": "건강 메시지 전체" if typ == "_H" else mapper.label(typ)}
        for a in arms:
            c = cnt[a["key"]].get(typ, {})
            row[a["key"]] = {p: (len(c.get(p, ())) / (pdays(p) * a["n"]) * 100 if pdays(p) and a["n"] else None)
                             for p in ("투입 전", "투입", "종료 후")}
            row[a["key"]]["k"] = {p: len(c.get(p, ())) for p in ("투입 전", "투입", "종료 후")}
        tk = row["test"]["k"]
        t1, t2 = pdays("투입 전") * arms[0]["n"], pdays("투입") * arms[0]["n"]
        ratio0 = 1.0
        if has_ctrl:
            ck = row["ctrl"]["k"]
            c1, c2 = pdays("투입 전") * arms[1]["n"], pdays("투입") * arms[1]["n"]
            if ck["투입 전"] and ck["투입"] and c1 and c2:
                ratio0 = (ck["투입"] / c2) / (ck["투입 전"] / c1)
        row["p"] = rate_p(tk["투입 전"], t1, tk["투입"], t2, ratio0) if t1 and t2 else None
        b, af = row["test"]["투입 전"], row["test"]["투입"]
        row["delta"] = None if None in (b, af) else af - b
        if has_ctrl and None not in (row["ctrl"]["투입 전"], row["ctrl"]["투입"]) and row["delta"] is not None:
            row["net"] = row["delta"] - (row["ctrl"]["투입"] - row["ctrl"]["투입 전"])
        eff = row.get("net") if row.get("net") is not None else row["delta"]
        row["verdict"] = verdict(eff, row["p"], -1)
        messages.append(row)

    # ── 일별 표 ──
    daily = []
    for d in days(w0, w1):
        ds, p_ = str(d), phase_of(d, ph)
        if not p_:
            continue
        r = {"date": ds, "phase": p_}
        for a in arms:
            r[a["key"]] = {k: daily_arm[a["key"]].get(k, {}).get(ds) for k in list(METRICS) + ["temp_max"]}
            r[a["key"]]["msg"] = len({x for typ, pp in cnt[a["key"]].items() if typ == "_H"
                                      for s in pp.values() for x in s if x[1] == ds})
        daily.append(r)

    # ── 개체별(개체 시험) ──
    animals = []
    if design == "animals":
        for a in arms:
            for _, ref, _ in a["units"]:
                s = per_unit[a["key"]][ref]
                r = {"arm": a["label"], "animal": lab_of.get(ref, ref)}
                for k in METRICS:
                    b, af = _mean(in_ph("투입 전", s.get(k, {}))), _mean(in_ph("투입", s.get(k, {})))
                    r[k] = {"pre": b, "trial": af, "delta": None if None in (b, af) else af - b}
                r["msg"] = sum(1 for e in events if e["aid"] == ref and e["phase"] == "투입")
                animals.append(r)

    # ── 착유 반추 구간(분) ──
    rum_bands = None
    rum_vals = [v for a in arms for v in daily_arm[a["key"]].get("rum", {}).values()]
    if rum_vals and (units.get("rum") == "분" or (not units.get("rum") and 150 <= statistics.median(rum_vals) <= 900)):
        basis = "두수" if design == "animals" else "일수"
        brows = []
        for a in arms:
            for p in ("투입 전", "투입", "종료 후"):
                if design == "animals":
                    vs = [_mean(in_ph(p, per_unit[a["key"]][ref].get("rum", {}))) for ref in per_unit[a["key"]]]
                else:
                    vs = in_ph(p, daily_arm[a["key"]].get("rum", {}))
                vs = [v for v in vs if v is not None]
                if not vs:
                    continue
                cnts = [0] * len(RUM_BANDS)
                for v in vs:
                    cnts[rum_band(v)] += 1
                m_ = _mean(in_ph(p, daily_arm[a["key"]].get("rum", {})))
                brows.append({"arm": a["label"], "key": a["key"], "phase": p, "mean": m_, "band": rum_band_label(m_),
                              "counts": cnts, "n": len(vs), "ok": sum(cnts[3:])})
        rum_bands = {"basis": basis, "bands": [f"{b[2]}({b[3]})" for b in RUM_BANDS], "rows": brows}
        for m in metrics:
            if m["key"] == "rum":
                m["band"] = {a["key"]: {p: rum_band_label(m[a["key"]][p]) for p in ("투입 전", "투입", "종료 후")} for a in arms}
                for x in brows:
                    x["share"] = round(x["ok"] / x["n"] * 100) if x["n"] else None

    # ── 요약 ──
    summary = []
    rum_line = None
    if rum_bands:
        tb = {x["phase"]: x for x in rum_bands["rows"] if x["key"] == "test"}
        if "투입 전" in tb and "투입" in tb:
            b, af = tb["투입 전"], tb["투입"]
            rum_line = (f"반추(착유우 기준): 투입 전 {b['mean']:.0f}분 [{b['band']}] → 투입 {af['mean']:.0f}분 [{af['band']}] · "
                           f"500분 이상 {rum_bands['basis']} 비율 {round(b['ok'] / b['n'] * 100)}% → {round(af['ok'] / af['n'] * 100)}%")
    for m in metrics:
        if m["verdict"].endswith(("(유의)", "경향")):
            eff = m.get("net") if m.get("net") is not None else m.get("delta")
            tail = ", 대조 보정" if m.get("net") is not None else ""
            pv = "" if m["p"] is None else (" p<0.001" if m["p"] < 0.001 else f" p={m['p']:.3f}")
            summary.append(f"{m['name']}: 투입 전 {_f(m['test']['투입 전'])} → 투입 {_f(m['test']['투입'])}"
                           f" (변화 {eff:+.2f}{tail},{pv}) — {m['verdict']}")
    for m in messages:
        if m["verdict"].endswith(("(유의)", "경향")):
            summary.append(f"{m['name']}: 100두·일당 {_f(m['test']['투입 전'])} → {_f(m['test']['투입'])}두 — {m['verdict']}"
                           + ("" if m["p"] is None else f" (p={m['p']:.3f})"))
    if not summary:
        summary.append("투입 전후로 통계적으로 뚜렷한 차이는 아직 확인되지 않음(기간 연장·두수 확대 검토)")
    if rum_line:
        summary.append(rum_line)
    trial_days = pdays("투입")
    if trial_days < 7:
        warn.append(f"투입 기간 자료가 {trial_days}일뿐 — 7일 이상 쌓인 뒤 판단")
    for kd, n in fx.used.items():
        if n.get("temp") == "temp":
            av = [a for a in (fx.xs.meta_get(f"avail:{kd}") or []) if "temp" in a]
            warn.append(f"smaXtec {'우군' if kd == 'groups' else '개체'} 자료에 '음수 영향 제외 체온'이 없어 일반 체온 사용 — "
                        f"물 마신 뒤 하락이 섞여 카우톡보다 낮게 나올 수 있음 (하루 중 최고 값을 함께 보세요)"
                        + (f" · smaXtec 체온 지표: {', '.join(av)}" if av else ""))
    if fx.errors:
        warn.append(f"smaXtec 조회 일부 실패 {len(fx.errors)}건(다시 계산하면 재시도)")
    return {
        "design": design, "design_name": DESIGNS.get(design, design),
        "phases": {k: [str(v[0]), str(v[1])] if v else None for k, v in ph.items()},
        "arms": [{k: a[k] for k in ("key", "label", "n", "desc")} for a in arms],
        "metrics": metrics, "messages": messages, "daily": daily, "events": events[:400], "animals": animals,
        "summary": summary, "warnings": warn, "units": units, "calls": fx.calls, "rum_bands": rum_bands,
        "metric_names": fx.used,
        "computed": datetime.now().strftime("%Y-%m-%d %H:%M"), "today": str(today),
    }


def _f(v, k=2):
    return "-" if v is None else f"{v:.{k}f}"
