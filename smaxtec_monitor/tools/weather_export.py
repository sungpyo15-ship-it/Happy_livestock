"""계절(고온·한파·환절기) 분석용 자료 추출 (앱 기능 아님 — 서버에서 한 번 실행하는 도구).

사용 (서버):
  sudo smxmon-weather                         # 모든 목장, 기본 기간(2025-12-01 ~ 어제)
  sudo smxmon-weather --start 2026-06-01 --end 2026-09-30
  sudo smxmon-weather 가나 다라               # 이름 일부로 목장 골라서
  sudo smxmon-weather --monthly               # 매월 자동 추출(타이머용): 최근 60일 → 월별 파일 + 누적 파일에 합치기

출력:
  1) 화면: 목장별 착유두수·자료 있는 날 수
  2) 파일: /var/lib/smxmon/exports/계절추출_YYYYMMDD_HHMM.tsv — 목장·날짜별 착유 우군(두수 가중) 값

자료: smaXtec 우군 일평균(앱 '우군 그래프'와 같은 값, 받은 값은 xtrial.db 에 저장되어 다시 실행하면 빠름),
건강알림 = 수집 DB(개체 기준 두수). 과도한 접속을 막으려고 우군마다 쉬었다가 조회한다.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

COLS = ["목장", "날짜", "착유 두수", "반추(분)", "체온 평균", "체온 하루최고", "음수", "활동",
        "움직임(분)", "서있기(분)", "누워있기(분)", "동시누움(0~1)",
        "건강알림 두수", "체온상승 두수", "반추감소 두수"]
KEYS = ("rum", "temp", "temp_max", "water", "act", "moving", "standing", "lying", "lying_sync")
BEH = {"moving_mean": "moving", "standing_mean": "standing", "lying_mean": "lying", "peak_lying_sync_mean": "lying_sync"}
PAUSE = 2.0   # 조회 묶음 사이 쉬는 초
CHUNK = 30    # smaXtec 은 긴 기간을 한 번에 주지 않음(HTTP 422) → 30일씩 나눠 조회
LOC_KEYS = ("address", "street", "city", "town", "zip", "postal", "region", "state", "province", "district",
            "country", "location", "geo", "lat", "lon", "lng", "coordinates")


def location(meta: Any, prefix: str = "") -> dict[str, str]:
    """smaXtec 목장 정보에서 위치로 보이는 값만 골라 {키: 값} (중첩은 a.b 로)."""
    out: dict[str, str] = {}
    if isinstance(meta, dict):
        for k, v in meta.items():
            key = f"{prefix}{k}"
            if isinstance(v, (dict, list)):
                out.update(location(v, key + "."))
            elif v not in (None, "") and any(t in key.lower() for t in LOC_KEYS):
                out[key] = str(v)
    elif isinstance(meta, list):
        for i, v in enumerate(meta[:3]):
            if isinstance(v, (dict, list)):
                out.update(location(v, f"{prefix}{i}."))
            elif v not in (None, "") and any(t in prefix.lower() for t in LOC_KEYS):
                out[f"{prefix}{i}"] = str(v)
    return out


def lactating(groups: list[dict]) -> list[dict]:
    gs = sorted([g for g in groups if len(g["animal_ids"]) >= 3], key=lambda g: -len(g["animal_ids"]))
    return [g for g in gs if "착유" in (g["name"] or "")] or gs[:1]


def alert_counts(conn: sqlite3.Connection, farm_id: str, d0: date, d1: date, health_codes: set[str]) -> dict[str, list[int]]:
    """{날짜: [건강알림, 체온상승, 반추감소]} 두수 — 같은 소 여러 번은 1두."""
    try:
        rows = conn.execute("SELECT substr(occurred_at,1,10), animal_id, alert_type FROM alerts WHERE farm_id=? "
                            "AND occurred_at >= ? AND occurred_at < ?", (farm_id, str(d0), str(d1 + timedelta(days=1)))).fetchall()
    except sqlite3.Error:
        return {}
    sets: dict[str, list[set]] = {}
    for d, a, t in rows:
        s = sets.setdefault(d, [set(), set(), set()])
        if t in health_codes:
            s[0].add(a)
        if t == "TEMP_HIGH":
            s[1].add(a)
        if t == "RUMINATION_DROP":
            s[2].add(a)
    return {d: [len(x) for x in s] for d, s in sets.items()}


def behaviour(fx: Any, fid: str, lact: list[dict], per: list[tuple[int, dict]], d0: date, d1: date,
              pause: float, sleep: Callable[[float], None]) -> None:
    """우군 행동 KPI(움직임·서있기·누워있기 분/일, 동시누움 비율) — 30일씩, 목장당 한 번에 여러 우군. 실패해도 계속."""
    api = getattr(fx, "api", None)
    if api is None or not hasattr(api, "group_behaviour"):
        return
    idx = {g["id"]: i for i, g in enumerate(lact)}
    c0 = d0
    while c0 <= d1:
        c1 = min(d1, c0 + timedelta(days=CHUNK - 1))
        try:
            res = fx._call(api.group_behaviour, fid, list(idx), str(c0), str(c1)) or {}
        except Exception as e:  # noqa: BLE001
            print(f"  행동 KPI 조회 실패 {c0}~{c1}: {type(e).__name__}")
            res = {}
        for gid, values in res.items():
            if gid not in idx:
                continue
            data = per[idx[gid]][1]
            for day in values or []:
                for api_key, key in BEH.items():
                    v = day.get(api_key)
                    cur = v.get("current") if isinstance(v, dict) else None
                    if cur is not None and day.get("date"):
                        data.setdefault(key, {})[str(day["date"])[:10]] = float(cur)
        sleep(pause)
        c0 = c1 + timedelta(days=1)


def export(farms: Iterable[tuple[Any, sqlite3.Connection, str, str]], health_codes: set[str], d0: date, d1: date,
           pause: float = PAUSE, sleep: Callable[[float], None] = time.sleep) -> tuple[list[list[Any]], list[dict[str, Any]]]:
    """farms = [(Fetcher, 수집DB, farm_id, 목장 이름)]. 반환 (목장·날짜별 행, 목장별 요약)."""
    rows: list[list[Any]] = []
    summ: list[dict[str, Any]] = []
    for fx, conn, fid, fname in farms:
        fx.calls = 0                                   # 조회 한도는 목장마다
        try:
            lact = lactating(fx.groups(fid))
            per: list[tuple[int, dict]] = []
            for g in lact:
                data: dict[str, dict] = {}
                c0 = d0
                while c0 <= d1:
                    c1 = min(d1, c0 + timedelta(days=CHUNK - 1))
                    before = fx.calls
                    for k, dv in fx.daily("groups", g["id"], c0, c1).items():
                        data.setdefault(k, {}).update(dv)
                    if fx.calls > before:          # 저장본에서 읽은 구간은 쉬지 않음
                        sleep(pause)
                    c0 = c1 + timedelta(days=1)
                per.append((len(g["animal_ids"]), data))
            behaviour(fx, fid, lact, per, d0, d1, pause, sleep)
        except Exception as e:  # noqa: BLE001 — 로그인 실패·조회 한도 등: 이 목장만 건너뜀
            print(f"[건너뜀] {fname}: {type(e).__name__} {str(e)[:80]}")
            summ.append({"목장": fname, "오류": type(e).__name__})
            continue
        al = alert_counts(conn, fid, d0, d1, health_codes)
        herd, ok = sum(n for n, _ in per), 0
        for i in range((d1 - d0).days + 1):
            d = str(d0 + timedelta(days=i))
            vals = []
            for k in KEYS:
                xs = [(n, data.get(k, {}).get(d)) for n, data in per]
                xs = [(n, x) for n, x in xs if x is not None]
                v = sum(n * x for n, x in xs) / sum(n for n, _ in xs) if xs else None
                vals.append(None if v is None else round(v, 3 if k == "lying_sync" else 2 if k.startswith("temp") else 1))
            if all(v is None for v in vals):
                continue
            ok += 1
            rows.append([fname, d, herd, *vals, *al.get(d, [0, 0, 0])])
        summ.append({"목장": fname, "착유 우군": ", ".join(g["name"] or g["id"] for g in lact), "착유 두수": herd, "자료 있는 날": ok,
                     "조회 실패": len(getattr(fx, "errors", []))})
        if hasattr(fx, "errors"):
            fx.errors.clear()
    return rows, summ


MONTHLY_DAYS = 60   # smaXtec 행동 KPI 는 최근 약 90일만 제공 → 매월 60일씩 받아 겹치게 쌓는다


def merge_tsv(cum: Path, new: Path) -> int:
    """누적 파일에 새 추출을 합친다. (목장, 날짜)가 같으면 새 값으로 바꾼다. 합친 뒤 줄 수 반환."""
    def read(p: Path) -> dict[tuple[str, str], list[str]]:
        if not p.exists():
            return {}
        with open(p, encoding="utf-8-sig") as f:
            head = f.readline().rstrip("\n").split("\t")
            out = {}
            for line in f:
                v = line.rstrip("\n").split("\t")
                if len(v) < 2:
                    continue
                r = dict(zip(head, v))
                out[(r.get("목장", ""), r.get("날짜", ""))] = [r.get(c, "") for c in COLS]
            return out
    rows = read(cum)
    rows.update(read(new))
    tmp = cum.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8-sig") as f:
        f.write("\t".join(COLS) + "\n")
        f.writelines("\t".join(rows[k]) + "\n" for k in sorted(rows))
    tmp.replace(cum)
    return len(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="계절 분석용 착유 우군 자료 추출")
    ap.add_argument("names", nargs="*", help="목장 이름 일부 (비우면 전체)")
    ap.add_argument("--start", default="2025-12-01")
    ap.add_argument("--end", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--monthly", action="store_true", help=f"최근 {MONTHLY_DAYS}일 추출 → 월별행동/ 폴더에 저장하고 누적 파일에 합침")
    a = ap.parse_args(argv)
    if a.monthly:
        a.start = str(date.today() - timedelta(days=MONTHLY_DAYS))
        a.end = ""
    d0 = datetime.strptime(a.start, "%Y-%m-%d").date()
    d1 = datetime.strptime(a.end, "%Y-%m-%d").date() if a.end else date.today() - timedelta(days=1)

    from smxmon.api_client import SmaxtecAPI
    from smxmon.cloud.__main__ import _base, _store
    from smxmon.cloud.jobs import user_settings
    from smxmon.config import load_toml
    from smxmon.normalize import AlertTypeMapper
    from smxmon.xtrial.fetch import Fetcher
    from smxmon.xtrial.store import XStore

    store, base = _store(), _base()
    health = set(AlertTypeMapper(load_toml("alert_types.toml")).codes("health"))
    xs = XStore(store.root / "xtrial.db")
    users = sorted(store.users(), key=lambda u: u.username != store.admin)     # 관리자 계정 먼저
    locs: dict[str, dict[str, str]] = {}
    keys_shown: list[int] = []

    def farms():
        seen: set[str] = set()
        for u in users:
            p = store.user_dir(u.uid) / "data" / "smaxtec.db"
            if not p.exists():
                continue
            conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            hit = [r for r in conn.execute("SELECT farm_id, name FROM farms ORDER BY name").fetchall()
                   if r[0] not in seen and (not a.names or any(k in r[1] for k in a.names))]
            if not hit:
                continue
            s = user_settings(base, store, u.uid)
            if s is None:
                continue
            api = SmaxtecAPI(s)
            fx = Fetcher(api, xs, s.timezone)
            try:
                api.list_farms()
                meta = getattr(api, "org_meta", {}) or {}
            except Exception as e:  # noqa: BLE001
                print(f"[위치 못 읽음] 계정 {u.username}: {type(e).__name__}")
                meta = {}
            for fid, name in hit:
                seen.add(fid)
                locs[name] = location(meta.get(fid, {}))
                if not keys_shown and meta.get(fid):
                    print("  (smaXtec 목장 정보 항목: " + ", ".join(sorted(meta[fid]))[:300] + ")")
                    keys_shown.append(1)
                print(f"… {name}", flush=True)
                yield fx, conn, fid, name

    rows, summ = export(farms(), health, d0, d1)
    mdir = store.root / "exports" / "월별행동"
    if a.out:
        out = Path(a.out)
    elif a.monthly:
        out = mdir / f"행동_{d1:%Y%m}.tsv"
    else:
        out = store.root / "exports" / f"계절추출_{datetime.now():%Y%m%d_%H%M}.tsv"
    out.parent.mkdir(parents=True, exist_ok=True)
    fmt = lambda v: "" if v is None else str(v)  # noqa: E731
    with open(out, "w", encoding="utf-8-sig") as f:
        f.write("\t".join(COLS) + "\n")
        f.writelines("\t".join(fmt(v) for v in r) + "\n" for r in rows)
    loc_out = out.with_name(out.stem + "_위치.tsv")
    with open(loc_out, "w", encoding="utf-8-sig") as f:
        f.write("목장\t위치 정보\n")
        f.writelines(f"{n}\t{' | '.join(f'{k}={v}' for k, v in l.items())}\n" for n, l in locs.items())
    print(f"\n=== 목장별 ({d0} ~ {d1}) ===")
    for s in summ:
        l = locs.get(s["목장"], {})
        print("\t".join(f"{k}={fmt(v)}" for k, v in s.items()) + "\t위치=" + (" | ".join(l.values()) or "(없음)"))
    print(f"\n목장·날짜별 값: {out}  ({len(rows)}줄)")
    if a.monthly:
        n = merge_tsv(mdir / "행동누적.tsv", out)
        print(f"누적 파일: {mdir / '행동누적.tsv'}  ({n}줄)")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("SMX_QUIET", "1")
    raise SystemExit(main())
