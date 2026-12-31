"""계절 분석 추출 도구(tools/weather_export.py): 착유 우군 두수 가중 일별 값, 건강알림, 실패 목장 건너뛰기."""
import importlib.util
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from smxmon.xtrial.fetch import Fetcher
from smxmon.xtrial.store import XStore

spec = importlib.util.spec_from_file_location("wx", Path(__file__).resolve().parents[1] / "tools" / "weather_export.py")
wx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wx)
D0 = date(2026, 7, 1)


class API:
    """착유1(6두) 반추 500, 착유2(3두) 반추 440 → 가중 480. 건유는 제외."""
    def list_groups(self, fid):
        return [{"_id": "g1", "name": "착유1", "animal_ids": [f"a{i}" for i in range(6)]},
                {"_id": "g2", "name": "착유2", "animal_ids": ["b1", "b2", "b3"]},
                {"_id": "g3", "name": "건유", "animal_ids": ["c1", "c2", "c3", "c4"]}]

    def data_metrics(self, kind, ref):
        return ["temp", "act_index", "rum_index", "water_intake"]

    def data_series(self, kind, ref, metrics, start, end, period, tz=None):
        if (end - start).days > 31:
            raise RuntimeError("API HTTP 422")                         # 실제 smaXtec 처럼 긴 기간 거절
        d, pts = start.date(), {m: [] for m in metrics}
        while d <= end.date():
            if period == "hourly":
                for h in range(24):
                    pts[metrics[0]].append([f"{d}T{h:02d}:00:00+09:00", 39.0 + (0.6 if h == 15 else 0)])
            else:
                pts["rum_index"].append([f"{d}T00:00:00+09:00", 500 if ref == "g1" else 440])
                pts["act_index"].append([f"{d}T00:00:00+09:00", 20])
                pts["temp"].append([f"{d}T00:00:00+09:00", 39.0])
                pts["water_intake"].append([f"{d}T00:00:00+09:00", 90])
            d += timedelta(days=1)
        return [{"metric": m, "unit": "°C" if m == "temp" else "", "data": v} for m, v in pts.items() if v]


    def group_behaviour(self, org_id, group_ids, start, end):
        out = {}
        for g in group_ids:
            vals, d = [], date.fromisoformat(start)
            while d <= date.fromisoformat(end):
                vals.append({"date": str(d), "standing_mean": {"current": 600 if g == "g1" else 720},
                             "lying_mean": {"current": 700}, "moving_mean": {"current": 60}, "peak_lying_sync_mean": {"current": 0.5}})
                d += timedelta(days=1)
            out[g] = vals
        return out


class Broken:
    def list_groups(self, fid):
        raise RuntimeError("401")


def test_weather_export(tmp_path):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE alerts (farm_id, animal_id, alert_type, occurred_at)")
    for a, t in [("a1", "TEMP_HIGH"), ("a1", "TEMP_HIGH"), ("a2", "RUMINATION_DROP")]:
        conn.execute("INSERT INTO alerts VALUES ('f1',?,?,?)", (a, t, f"{D0} 10:00:00"))
    xs = XStore(tmp_path / "x.db")
    fx = Fetcher(API(), xs, today=date(2026, 8, 1))
    bad = Fetcher(Broken(), xs, today=date(2026, 8, 1))
    rows, summ = wx.export([(bad, conn, "f0", "다라목장"), (fx, conn, "f1", "가나목장")],
                           {"TEMP_HIGH", "RUMINATION_DROP"}, D0, D0 + timedelta(days=9), sleep=lambda s: None)
    long_rows, _ = wx.export([(fx, conn, "f1", "가나목장")], set(), D0 - timedelta(days=60), D0 + timedelta(days=9), sleep=lambda s: None)
    assert len(long_rows) == 70                                        # 30일씩 나눠 조회해도 빠짐없이
    assert len(rows) == 10 and summ[0] == {"목장": "다라목장", "오류": "RuntimeError"}
    r = rows[0]
    assert r[:4] == ["가나목장", str(D0), 9, 480.0] and r[5] == 39.6 and r[-3:] == [2, 1, 1]
    assert r[8:12] == [60.0, 640.0, 700.0, 0.5]                        # 서있기 6두 600 + 3두 720 → 640
    assert rows[1][-3:] == [0, 0, 0] and summ[1]["착유 두수"] == 9 and summ[1]["자료 있는 날"] == 10


def test_location():
    meta = {"name": "가나", "address": {"city": "논산시", "zip": "33000"}, "timezone": "Asia/Seoul", "geo": [127.1, 36.2]}
    assert wx.location(meta) == {"address.city": "논산시", "address.zip": "33000", "geo.0": "127.1", "geo.1": "36.2"}


def test_merge_tsv_dedupes_and_keeps_newer(tmp_path):
    cols = wx.COLS
    def write(p, rows):
        with open(p, "w", encoding="utf-8-sig") as f:
            f.write("\t".join(cols) + "\n")
            for r in rows:
                f.write("\t".join(r + [""] * (len(cols) - len(r))) + "\n")
    cum, new = tmp_path / "cum.tsv", tmp_path / "new.tsv"
    write(cum, [["가목장", "2026-10-01", "40", "500"], ["가목장", "2026-10-02", "40", "501"]])
    write(new, [["가목장", "2026-10-02", "40", "510"], ["가목장", "2026-10-03", "40", "520"]])
    assert wx.merge_tsv(cum, new) == 3
    lines = cum.read_text(encoding="utf-8-sig").splitlines()
    assert lines[0].split("\t") == cols
    assert [l.split("\t")[1:4:2] for l in lines[1:]] == [["2026-10-01", "500"], ["2026-10-02", "510"], ["2026-10-03", "520"]]
    assert wx.merge_tsv(cum, new) == 3          # 다시 합쳐도 중복 없음
