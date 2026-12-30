"""구제역 백신 전후 추출 도구(tools/vaccine_export.py): 우군 일별 값, 착유 우군 요약, 건강알림 두수."""
import importlib.util
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from smxmon.xtrial.fetch import Fetcher
from smxmon.xtrial.store import XStore

spec = importlib.util.spec_from_file_location("vx", Path(__file__).resolve().parents[1] / "tools" / "vaccine_export.py")
vx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vx)
VD = date(2026, 11, 10)


class API:
    """착유우: 접종 다음날 반추 −60분, 이틀째 −30, 사흘째 회복. 체온 하루최고 접종일 +0.8."""
    def list_groups(self, fid):
        return [{"_id": "g1", "name": "착유우", "animal_ids": [f"a{i}" for i in range(10)]},
                {"_id": "g2", "name": "건유", "animal_ids": ["b1", "b2", "b3"]}, {"_id": "g3", "name": "병우", "animal_ids": ["c"]}]

    def data_metrics(self, kind, ref):
        return ["temp", "act_index", "rum_index", "water_intake"]

    def data_series(self, kind, ref, metrics, start, end, period, tz=None):
        d, pts = start.date(), {m: [] for m in metrics}
        while d <= end.date():
            k = (d - VD).days
            if period == "hourly":
                for h in range(24):
                    pts[metrics[0]].append([f"{d}T{h:02d}:00:00+09:00", 39.0 + (0.8 if k == 0 and h == 15 else 0)])
            else:
                drop = {1: 60, 2: 30}.get(k, 0) if ref == "g1" else 0
                pts["rum_index"].append([f"{d}T00:00:00+09:00", 500 - drop])
                pts["act_index"].append([f"{d}T00:00:00+09:00", 20])
                pts["temp"].append([f"{d}T00:00:00+09:00", 39.0])
                pts["water_intake"].append([f"{d}T00:00:00+09:00", 90])
            d += timedelta(days=1)
        return [{"metric": m, "unit": "°C" if m == "temp" else "", "data": v} for m, v in pts.items() if v]


def test_vaccine_export(tmp_path):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE alerts (farm_id, animal_id, alert_type, occurred_at)")
    for a, t, d in [("a1", "TEMP_HIGH", VD), ("a2", "TEMP_HIGH", VD), ("a1", "RUMINATION_DROP", VD + timedelta(days=1)),
                    ("a3", "HEAT", VD - timedelta(days=2))]:
        conn.execute("INSERT INTO alerts VALUES ('f1',?,?,?)", (a, t, f"{d} 10:00:00"))
    fx = Fetcher(API(), XStore(tmp_path / "x.db"), today=date(2026, 12, 1))
    rows, summ = vx.export([("가나", VD)], lambda k: (fx, conn, "f1", "가나목장"), {"TEMP_HIGH", "RUMINATION_DROP"})
    assert len(rows) == 22 * 2 and {r[4] for r in rows} == {"착유우", "건유"}          # 3두 미만 우군 제외
    r1 = next(r for r in rows if r[4] == "착유우" and r[2] == 1)
    assert r1[6] == "Y" and r1[7] == 440 and r1[12] == 1 and r1[14] == 1
    r0 = next(r for r in rows if r[4] == "착유우" and r[2] == 0)
    assert r0[9] == 39.8 and r0[12] == 2 and r0[13] == 2
    s = summ[0]
    assert s["반추 접종 전 평균"] == 500 and s["반추 최저"] == 440 and s["최저일(+일)"] == 1 and s["낙폭(%)"] == -12.0
    assert s["회복 일수"] == 3 and s["체온최고 접종 후 최고"] == 39.8 and s["체온최고 최고일(+일)"] == 0
    assert s["건강알림 두수/일 전"] == 0.0 and s["건강알림 두수/일 후7일"] == round(3 / 7, 1) and s["자료 빠진 날"] == 0
    assert vx.parse_pairs(["가나=2026-12-01"]) == [("가나", date(2026, 12, 1))]


def test_vaccine_export_skips_login_failure(tmp_path):
    class Bad(API):
        def list_groups(self, fid):
            raise RuntimeError("401")
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE alerts (farm_id, animal_id, alert_type, occurred_at)")
    good = Fetcher(API(), XStore(tmp_path / "x.db"), today=date(2026, 12, 1))
    bad = Fetcher(Bad(), XStore(tmp_path / "y.db"), today=date(2026, 12, 1))
    res = {"가나": (bad, conn, "f9", "가나목장"), "다라": (good, conn, "f1", "다라목장")}
    rows, summ = vx.export([("가나", VD), ("다라", VD)], lambda k: res[k], {"TEMP_HIGH"})
    assert summ[0]["오류"] and summ[1]["목장"] == "다라목장" and rows
