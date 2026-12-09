"""smaXtec 일평균 받아오기 — 우군(그룹)·개체. 받은 날짜는 저장본 사용(어제까지만 저장, 오늘은 미완성이라 제외)."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from ..charts import parse_points, rum_minutes
from .store import XStore, days

log = logging.getLogger("smxmon")

# 지표 키 → (표시 이름, smaXtec 지표 후보(앞쪽 우선), 그럴듯한 값 범위)
METRICS: dict[str, tuple[str, tuple[str, ...], tuple[float, float]]] = {
    "rum": ("반추", ("rum_index", "rum"), (-1e6, 1e6)),
    "act": ("활동", ("act_index", "act"), (-1e6, 1e6)),
    "temp": ("체온", ("temp_without_drink_cycles", "temp"), (35.0, 43.0)),
    "water": ("음수", ("water_intake", "drink_cycles"), (0.0, 1e6)),
}
MAX_CALLS = 150          # 한 번 계산에서 smaXtec 조회 최대 횟수(과도한 접속 방지)
HOURLY_CHUNK = 31        # 우군 체온 시간별 조회 1회 최대 일수
MIN_HOURS = 18           # 시간별 값이 이만큼 있는 날만 시간별로 평균·최고 계산


class FetchLimit(Exception):
    pass


def pick(available: list[str]) -> dict[str, str]:
    out = {}
    for key, (_, cands, _) in METRICS.items():
        name = next((c for c in cands if c in available), None)
        if key == "temp" and name != cands[0]:          # 음수 영향 제외 체온이 다른 이름(…_mean 등)으로 있으면 그것 우선
            name = next((a for a in available if a.startswith("temp_without_drink")), None) or \
                next((a for a in available if "without_drink" in a and "temp" in a), None) or name
        name = name or next((a for a in available if a.startswith(cands[-1])), None)
        if name:
            out[key] = name
    return out


class Fetcher:
    def __init__(self, api, xs: XStore, tz: str = "Asia/Seoul", today: date | None = None):
        self.api, self.xs, self.tz = api, xs, tz
        self.yesterday = (today or date.today()) - timedelta(days=1)
        self.calls = 0
        self.errors: list[str] = []
        self.used: dict[str, dict[str, str]] = {}           # 종류별 실제 사용한 smaXtec 지표 이름

    def _call(self, fn, *a, **k):
        if self.calls >= MAX_CALLS:
            raise FetchLimit(f"smaXtec 조회 {MAX_CALLS}회 한도 — 개체 수를 줄이거나 잠시 뒤 다시 계산")
        self.calls += 1
        return fn(*a, **k)

    def names(self, kind: str, ref: str) -> dict[str, str]:
        """smaXtec 지표 이름(종류별 1주일 저장)."""
        key = f"metrics2:{kind}"
        got = self.xs.meta_get(key, 7 * 86400)
        if got:
            self.used[kind] = got
            return got
        try:
            avail = self._call(self.api.data_metrics, kind, ref)
        except FetchLimit:
            raise
        except Exception as e:  # noqa: BLE001
            log.warning("smaXtec 지표 목록 조회 실패(%s): %s", kind, e)
            avail = []
        names = pick(avail) if avail else {k: v[1][0] for k, v in METRICS.items()}
        if avail:
            self.xs.meta_put(key, names)
            self.xs.meta_put(f"avail:{kind}", sorted(avail))      # 진단용: smaXtec 가 준 지표 전체
        self.used[kind] = names
        return names

    def daily(self, kind: str, ref: str, d0: date, d1: date) -> dict[str, dict[str, float | None]]:
        """{지표키: {'YYYY-MM-DD': 일평균}} — d1 은 어제까지로 자름."""
        d1 = min(d1, self.yesterday)
        if d1 < d0:
            return {}
        have = self.xs.series(kind, ref, d0, d1)
        want = [str(d) for d in days(d0, d1)]
        fresh = str(self.yesterday - timedelta(days=1))      # 최근 2일 빈 값은 늦게 들어올 수 있어 다시 받음
        keys = list(METRICS) + (["temp_max"] if kind == "groups" else [])
        missing = [d for d in want if any(d not in have.get(k, {}) or (have[k][d] is None and d >= fresh)
                                          for k in keys)]
        if missing:
            names = self.names(kind, ref)
            m0 = datetime.strptime(missing[0], "%Y-%m-%d")
            try:
                raw = self._call(self.api.data_series, kind, ref, list(names.values()), m0,
                                 datetime.combine(d1, datetime.max.time()).replace(microsecond=0), "daily", self.tz)
            except FetchLimit:
                raise
            except Exception as e:  # noqa: BLE001
                self.errors.append(f"{kind}/{ref}: {type(e).__name__}")
                log.warning("smaXtec 일평균 조회 실패 %s %s: %s", kind, ref, e)
                raw = None
            if raw is not None:
                rev = {v: k for k, v in names.items()}
                got: dict[str, dict[str, float | None]] = {k: {d: None for d in want if d >= missing[0]} for k in METRICS}
                for item in raw or []:
                    if not isinstance(item, dict):
                        continue
                    key = rev.get(str(item.get("metric")))
                    if not key:
                        continue
                    lo, hi = METRICS[key][2]
                    if item.get("unit"):
                        self.xs.meta_put(f"unit:{key}", item["unit"])
                    for t, v in parse_points(item.get("data"), self.tz):
                        if t[:10] in got[key] and lo <= v <= hi:
                            got[key][t[:10]] = v
                if kind == "groups":                       # 우군 체온: 시간별 → 한국 날짜로 하루 평균·최고
                    hm = self._hourly_temp(kind, ref, names.get("temp"), datetime.strptime(missing[0], "%Y-%m-%d").date(), d1)
                    got["temp_max"] = {d: None for d in got["temp"]}
                    for d, vs in hm.items():
                        if d in got["temp"] and len(vs) >= MIN_HOURS:
                            got["temp"][d] = round(sum(vs) / len(vs), 3)
                            got["temp_max"][d] = max(vs)
                self.xs.put_series(kind, ref, got)
                for k, dv in got.items():
                    have.setdefault(k, {}).update(dv)
        out = {k: {d: v for d, v in have.get(k, {}).items() if v is not None} for k in keys}
        div, _ = rum_minutes(self.xs.meta_get("unit:rum"), list(out["rum"].values()))   # 반추: 초 → 분
        if div != 1:
            out["rum"] = {d: v / div for d, v in out["rum"].items()}
            self._rum_div = div
        return out

    def _hourly_temp(self, kind: str, ref: str, metric: str | None, d0: date, d1: date) -> dict[str, list[float]]:
        """우군 시간별 체온 {'YYYY-MM-DD'(현지): [값...]} — 31일씩 나눠 조회."""
        out: dict[str, list[float]] = {}
        if not metric:
            return out
        lo, hi = METRICS["temp"][2]
        c0 = d0
        while c0 <= d1:
            c1 = min(d1, c0 + timedelta(days=HOURLY_CHUNK - 1))
            try:
                raw = self._call(self.api.data_series, kind, ref, [metric], datetime.combine(c0, datetime.min.time()),
                                 datetime.combine(c1, datetime.max.time()).replace(microsecond=0), "hourly", self.tz)
            except FetchLimit:
                raise
            except Exception as e:  # noqa: BLE001
                self.errors.append(f"{kind}/{ref} 시간별: {type(e).__name__}")
                log.warning("smaXtec 시간별 체온 조회 실패 %s %s: %s", kind, ref, e)
                raw = None
            for item in raw or []:
                if isinstance(item, dict) and str(item.get("metric")) == metric:
                    for t, v in parse_points(item.get("data"), self.tz):
                        if lo <= v <= hi:
                            out.setdefault(t[:10], []).append(v)
            c0 = c1 + timedelta(days=1)
        return out

    def groups(self, farm_id: str) -> list[dict[str, Any]]:
        """우군 목록(이름·소 ID) — 6시간 저장."""
        key = f"groups:{farm_id}"
        got = self.xs.meta_get(key, 6 * 3600)
        if got is not None:
            return got
        res = self._call(self.api.list_groups, farm_id) or []
        out = [{"id": str(g.get("_id")), "name": g.get("name") or "", "animal_ids": [str(a) for a in g.get("animal_ids") or []]}
               for g in res if g.get("_id")]
        self.xs.meta_put(key, out)
        return out

    def unit(self, key: str) -> str:
        u = self.xs.meta_get(f"unit:{key}") or ""
        if key == "rum" and (getattr(self, "_rum_div", 1) != 1 or u.strip().lower() in {"min", "mins", "minute", "minutes", "분"}):
            return "분"
        return u
