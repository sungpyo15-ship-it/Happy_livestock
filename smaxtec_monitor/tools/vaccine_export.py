"""구제역 백신 전후 자료 추출 (앱 기능 아님 — 서버에서 한 번 실행하는 도구).

사용 (서버):
  sudo smxmon-vaccine 가나=2026-12-01 가나=2025-10-15 다라=2026-12-02 ...
  옵션: --before 7 --after 14   (접종일 기준 앞뒤 일수)

출력:
  1) 화면: 목장·회차별 요약 (착유 우군 기준 반추 낙폭·회복 일수, 하루 최고 체온, 건강알림 두수)
  2) 파일: /var/lib/smxmon/exports/백신추출_YYYYMMDD_HHMM.tsv — 우군·날짜별 전체 값(엑셀에서 열기)

자료: smaXtec 우군 일평균(앱 '우군 그래프'와 같은 값·같은 저장본), 건강알림 = 수집 DB(개체 기준 두수).
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

COLS = ["목장", "접종일", "상대일", "날짜", "우군", "두수", "착유", "반추(분)", "체온 평균", "체온 하루최고", "음수", "활동",
        "건강알림 두수", "체온상승 두수", "반추감소 두수"]
RECOVER = 0.97   # 회복 = 반추가 접종 전 평균의 97% 이상으로 돌아온 첫날


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def alert_counts(conn: sqlite3.Connection, farm_id: str, d0: date, d1: date, health_codes: set[str]) -> dict[str, dict[str, int]]:
    """{날짜: {'all': 두수, 'TEMP_HIGH': 두수, 'RUMINATION_DROP': 두수}} — 같은 소 여러 번은 1두."""
    rows = conn.execute("SELECT substr(occurred_at,1,10) d, animal_id, alert_type FROM alerts WHERE farm_id=? "
                        "AND occurred_at >= ? AND occurred_at < ?", (farm_id, str(d0), str(d1 + timedelta(days=1)))).fetchall()
    sets: dict[str, dict[str, set]] = {}
    for d, a, t in rows:
        s = sets.setdefault(d, {"all": set(), "TEMP_HIGH": set(), "RUMINATION_DROP": set()})
        if t in health_codes:
            s["all"].add(a)
        if t in ("TEMP_HIGH", "RUMINATION_DROP"):
            s[t].add(a)
    return {d: {k: len(v) for k, v in s.items()} for d, s in sets.items()}


def export(pairs: list[tuple[str, date]], resolve: Callable[[str], tuple[Any, sqlite3.Connection, str, str]],
           health_codes: set[str], before: int = 7, after: int = 14) -> tuple[list[list[Any]], list[dict[str, Any]]]:
    """pairs = [(목장 이름 일부, 접종일)], resolve(이름) → (Fetcher, 수집DB, farm_id, 목장 이름). 반환 (표 행, 요약)."""
    rows: list[list[Any]] = []
    summ: list[dict[str, Any]] = []
    for key, vd in pairs:
        fx, conn, fid, fname = resolve(key)
        d0, d1 = vd - timedelta(days=before), vd + timedelta(days=after)
        try:
            fx.groups(fid)
        except Exception as e:  # noqa: BLE001 — 로그인 실패 등: 이 목장만 건너뜀
            who = getattr(fx, "account", "")
            print(f"[건너뜀] {fname}: smaXtec 연결 실패{f'(계정 {who})' if who else ''} — {type(e).__name__}. "
                  "비밀번호를 바꿨다면 목장 모니터 앱에서 로그아웃 후 새 비밀번호로 다시 로그인하세요.")
            summ.append({"목장": fname, "접종일": str(vd), "오류": "smaXtec 로그인 실패"})
            continue
        gs = sorted([g for g in fx.groups(fid) if len(g["animal_ids"]) >= 3], key=lambda g: -len(g["animal_ids"]))
        lact = [g for g in gs if "착유" in (g["name"] or "")] or gs[:1]
        al = alert_counts(conn, fid, d0, d1, health_codes)
        per_day: dict[str, list[tuple[int, dict]]] = {}
        for g in gs:
            data = fx.daily("groups", g["id"], d0, d1)
            n, is_l = len(g["animal_ids"]), g in lact
            for i in range((d1 - d0).days + 1):
                d = str(d0 + timedelta(days=i))
                v = {k: data.get(k, {}).get(d) for k in ("rum", "temp", "temp_max", "water", "act")}
                a = al.get(d, {})
                rows.append([fname, str(vd), i - before, d, g["name"] or g["id"], n, "Y" if is_l else "",
                             *(None if v[k] is None else round(v[k], 2 if k.startswith("temp") else 1)
                               for k in ("rum", "temp", "temp_max", "water", "act")),
                             a.get("all", 0), a.get("TEMP_HIGH", 0), a.get("RUMINATION_DROP", 0)])
                if is_l:
                    per_day.setdefault(d, []).append((n, v))
        summ.append(_summary(fname, vd, before, after, per_day, al, sum(len(g["animal_ids"]) for g in lact),
                             ", ".join(g["name"] or g["id"] for g in lact)))
    return rows, summ


def _summary(fname, vd, before, after, per_day, al, herd, gnames) -> dict[str, Any]:
    def w(d, k):   # 착유 우군 두수 가중 평균
        xs = [(n, v[k]) for n, v in per_day.get(d, []) if v[k] is not None]
        return sum(n * x for n, x in xs) / sum(n for n, _ in xs) if xs else None
    dd = lambda i: str(vd + timedelta(days=i))  # noqa: E731
    pre = [i for i in range(-before, 0)]
    post = [i for i in range(0, after + 1)]
    base = _avg([w(dd(i), "rum") for i in pre])
    rum_post = [(i, w(dd(i), "rum")) for i in post if w(dd(i), "rum") is not None]
    out: dict[str, Any] = {"목장": fname, "접종일": str(vd), "착유 우군": gnames, "두수": herd,
                           "반추 접종 전 평균": None if base is None else round(base), "반추 최저": None, "최저일(+일)": None,
                           "낙폭(분)": None, "낙폭(%)": None, "회복 일수": None,
                           "체온최고 접종 전": None, "체온최고 접종 후 최고": None, "체온최고 최고일(+일)": None,
                           "건강알림 두수/일 전": None, "건강알림 두수/일 후7일": None, "자료 빠진 날": 0}
    if base and rum_post:
        i_min, v_min = min(rum_post[:8] or rum_post, key=lambda x: x[1])
        rec = next((i for i, v in rum_post if i > i_min and v >= base * RECOVER), None)
        out.update({"반추 최저": round(v_min), "최저일(+일)": i_min, "낙폭(분)": round(v_min - base),
                    "낙폭(%)": round((v_min - base) / base * 100, 1),
                    "회복 일수": rec if rec is not None else f">{after}(미회복)" if v_min < base * RECOVER else 0})
    tpre = _avg([w(dd(i), "temp_max") for i in pre])
    tpost = [(i, w(dd(i), "temp_max")) for i in post if w(dd(i), "temp_max") is not None]
    if tpre is not None:
        out["체온최고 접종 전"] = round(tpre, 2)
    if tpost:
        i_t, v_t = max(tpost[:8] or tpost, key=lambda x: x[1])
        out.update({"체온최고 접종 후 최고": round(v_t, 2), "체온최고 최고일(+일)": i_t})
    out["건강알림 두수/일 전"] = round(sum(al.get(dd(i), {}).get("all", 0) for i in pre) / before, 1)
    out["건강알림 두수/일 후7일"] = round(sum(al.get(dd(i), {}).get("all", 0) for i in range(0, 7)) / 7, 1)
    out["자료 빠진 날"] = sum(1 for i in pre + post if w(dd(i), "rum") is None)
    return out


def parse_pairs(items: list[str]) -> list[tuple[str, date]]:
    out = []
    for it in items:
        if "=" not in it:
            sys.exit(f"'{it}' → 목장=접종일 형식으로 (예: 가나=2026-12-01)")
        k, v = it.split("=", 1)
        try:
            out.append((k.strip(), datetime.strptime(v.strip(), "%Y-%m-%d").date()))
        except ValueError:
            sys.exit(f"'{v}' → 날짜는 2026-12-01 형식으로")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="구제역 백신 전후 자료 추출")
    ap.add_argument("pairs", nargs="+", help="목장=접종일 (예: 가나=2026-12-01)")
    ap.add_argument("--before", type=int, default=7)
    ap.add_argument("--after", type=int, default=14)
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    pairs = parse_pairs(a.pairs)

    from smxmon.api_client import SmaxtecAPI
    from smxmon.cloud.__main__ import _base, _store
    from smxmon.cloud.jobs import user_settings
    from smxmon.config import load_toml
    from smxmon.normalize import AlertTypeMapper
    from smxmon.xtrial.fetch import Fetcher
    from smxmon.xtrial.store import XStore

    store, base = _store(), _base()
    mapper = AlertTypeMapper(load_toml("alert_types.toml"))
    health = set(mapper.codes("health"))
    xs = XStore(store.root / "xtrial.db")
    users = sorted(store.users(), key=lambda u: u.username != store.admin)     # 관리자 계정 먼저
    cache: dict[str, Any] = {}

    def resolve(key: str):
        for u in users:
            p = store.user_dir(u.uid) / "data" / "smaxtec.db"
            if not p.exists():
                continue
            conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            hit = [r for r in conn.execute("SELECT farm_id, name FROM farms").fetchall() if key in r[1]]
            if len(hit) > 1:
                exact = [r for r in hit if r[1].split(".")[-1].strip().startswith(key)]
                hit = exact if len(exact) == 1 else hit
            if len(hit) == 1:
                if u.uid not in cache:
                    s = user_settings(base, store, u.uid)
                    if s is None:
                        conn.close()
                        continue
                    cache[u.uid] = Fetcher(SmaxtecAPI(s), xs, s.timezone)
                    cache[u.uid].account = u.username
                return cache[u.uid], conn, hit[0][0], hit[0][1]
            if len(hit) > 1:
                sys.exit(f"'{key}' 이(가) 여러 목장에 해당: {', '.join(r[1] for r in hit[:5])} → 더 길게 적어 주세요")
            conn.close()
        sys.exit(f"'{key}' 목장을 찾지 못함 (앱 목장 이름 일부로 적어 주세요)")

    rows, summ = export(pairs, resolve, health, a.before, a.after)
    out = Path(a.out) if a.out else store.root / "exports" / f"백신추출_{datetime.now():%Y%m%d_%H%M}.tsv"
    out.parent.mkdir(parents=True, exist_ok=True)
    fmt = lambda v: "" if v is None else str(v)  # noqa: E731
    with open(out, "w", encoding="utf-8-sig") as f:
        f.write("\t".join(COLS) + "\n")
        f.writelines("\t".join(fmt(v) for v in r) + "\n" for r in rows)
        f.write("\n[요약 — 착유 우군 두수 가중, 회복 = 접종 전 평균의 97% 이상 회복한 첫날]\n")
        ok = [s for s in summ if "오류" not in s]
        if ok:
            f.write("\t".join(ok[0]) + "\n")
            f.writelines("\t".join(fmt(v) for v in s.values()) + "\n" for s in ok)
    print("=== 구제역 백신 전후 요약 (착유 우군 두수 가중) ===")
    for s in summ:
        print("\t".join(f"{k}={fmt(v)}" for k, v in s.items()))
    print(f"\n우군·날짜별 전체 값: {out}  ({len(rows)}줄)")
    print(f"화면에 전체 표 보기: sudo cat '{out}'")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("SMX_QUIET", "1")
    raise SystemExit(main())
