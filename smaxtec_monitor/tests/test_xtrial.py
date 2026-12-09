"""비교시험 앱: 설계 3가지 계산(가짜 smaXtec), 저장본 재사용, 건강 메시지 비교."""
import random
from datetime import date, datetime, timedelta

import pytest

from smxmon.config import load_toml
from smxmon.normalize import AlertTypeMapper
from smxmon.xtrial.analysis import compute, phases
from smxmon.xtrial.fetch import Fetcher
from smxmon.xtrial.store import XStore

TODAY = date(2026, 12, 1)
START = date(2026, 11, 10)


class FakeAPI:
    """f1 = 시험 목장(투입 후 반추 +30), f2 = 대조 목장(변화 없음). 개체 t1~t8 시험(+30), c1~c8 대조."""
    def __init__(self):
        self.calls = []
        rnd = random.Random(1)
        self.noise = {i: rnd.uniform(-6, 6) for i in range(500)}

    def list_groups(self, fid):
        self.calls.append(("groups", fid))
        if fid == "f1":
            return [{"_id": "g1", "name": "착유우 1군", "animal_ids": [f"t{i}" for i in range(1, 9)]},
                    {"_id": "g9", "name": "건유우", "animal_ids": ["x1", "x2", "x3"]}]
        return [{"_id": "g2", "name": "착유", "animal_ids": [f"c{i}" for i in range(1, 9)]}]

    def data_metrics(self, kind, ref):
        return ["temp_without_drink_cycles", "temp", "act_index", "rum_index", "water_intake"]

    def data_series(self, kind, ref, metrics, start, end, period, tz=None):
        self.calls.append((kind, ref, start.date(), end.date()))
        assert period in ("daily", "hourly")
        if period == "hourly":                       # 우군 체온 시간별: 하루 평균 39.2 근처, 오후 최고 +0.9
            import math
            pts, d = [], start.date()
            while d <= end.date():
                for h in range(24):
                    pts.append([f"{d}T{h:02d}:00:00+09:00", 39.2 + 0.9 * math.sin((h - 9) / 24 * 2 * math.pi)])
                d += timedelta(days=1)
            return [{"metric": metrics[0], "unit": "°C", "data": pts}]
        boost = ref in ("g1",) or ref.startswith("t")
        out = {m: [] for m in metrics}
        d = start.date()
        i = 0
        while d <= end.date():
            n = self.noise[(i * 7 + len(ref) * 13 + ord(ref[-1])) % 500]
            eff = 30 if boost and d >= START + timedelta(days=5) else 0
            out["rum_index"].append([f"{d}T00:00:00+09:00", 500 + eff + n])
            out["act_index"].append([f"{d}T00:00:00+09:00", 20 + n / 3])
            out["temp_without_drink_cycles"].append([f"{d}T00:00:00+09:00", 39.2 + n / 60])
            out["water_intake"].append([f"{d}T00:00:00+09:00", 90 + n])
            d += timedelta(days=1)
            i += 1
        return [{"metric": m, "unit": "°C" if m.startswith("temp") else "", "data": v} for m, v in out.items()]


@pytest.fixture
def db(tmp_path):
    from smxmon.db import Database
    with Database(tmp_path / "s.db") as d:
        d.conn.execute("INSERT INTO farms VALUES ('f1','시험목장',100,'x','x','x')")
        d.conn.execute("INSERT INTO farms VALUES ('f2','대조목장',100,'x','x','x')")
        for i in range(1, 9):
            d.conn.execute("INSERT INTO animals VALUES ('f1',?,?,?,'착유우','',1,'x')", (f"t{i}", f"KR00{i}", f"10{i}"))
            d.conn.execute("INSERT INTO animals VALUES ('f1',?,?,?,'착유우','',1,'x')", (f"c{i}", f"KR90{i}", f"20{i}"))
        # 건강 메시지: 시험 우군은 투입 전 많고 투입 후 적음
        k = 0
        for day in range(0, 20):
            d0 = START - timedelta(days=7) + timedelta(days=day)
            n = 3 if d0 < START else (0 if day % 3 else 1)
            for j in range(n):
                k += 1
                t = f"{d0} 0{j}:00:00"
                d.conn.execute("INSERT INTO alerts(farm_id,animal_id,alert_type,alert_type_raw,occurred_at,first_seen_at,last_seen_at,status)"
                               " VALUES ('f1',?,'TEMP_HIGH','health_104',?,?,?,'event')", (f"t{j + 1}", t, t, t))
        d.conn.commit()
        yield d.conn


def trial(**k):
    base = {"name": "효모 시험", "product": "효모배양물", "design": "prepost", "farm": "f1", "start": str(START),
            "end": "2026-11-24", "adapt": 5, "pre_days": 7, "post_days": 7, "groups": ""}
    return base | k


def test_phases():
    ph = phases(trial(), TODAY)
    assert ph["투입 전"] == (date(2026, 11, 3), date(2026, 11, 9)) and ph["적응"] == (START, date(2026, 11, 14))
    assert ph["투입"] == (date(2026, 11, 15), date(2026, 11, 24)) and ph["종료 후"] == (date(2026, 11, 25), date(2026, 11, 30))
    ph2 = phases(trial(end=""), TODAY)
    assert ph2["투입"][1] == date(2026, 11, 30) and ph2["종료 후"] is None


def test_prepost_detects_rumination_and_messages(db, tmp_path):
    api = FakeAPI()
    xs = XStore(tmp_path / "x.db")
    mapper = AlertTypeMapper(load_toml("alert_types.toml"))
    r = compute(trial(), Fetcher(api, xs, today=TODAY), db, mapper, TODAY, {"f1": "시험목장"})
    assert r["arms"][0]["n"] == 8 and "착유우 1군" in r["arms"][0]["desc"] and "건유우" not in r["arms"][0]["desc"]
    rum = next(m for m in r["metrics"] if m["key"] == "rum")
    assert 25 < rum["delta"] < 35 and rum["verdict"] == "개선(유의)" and rum["test"]["종료 후"] is not None
    temp = next(m for m in r["metrics"] if m["key"] == "temp")
    assert temp["unit"] == "°C" and temp["verdict"] in ("차이 불분명", "증가 경향", "감소 경향", "증가(유의)", "감소(유의)")
    assert abs(temp["test"]["투입"] - 39.2) < 0.05 and 40.0 < temp["peak"]["test"]["투입"]["mean"] < 40.2   # 시간별 → 하루 평균·최고
    assert r["daily"][0]["test"]["temp_max"] > 40 and r["metric_names"]["groups"]["temp"] == "temp_without_drink_cycles"
    assert any(c[0] == "groups" and c[1] == "g1" for c in api.calls)
    h = r["messages"][0]
    assert h["name"] == "건강 메시지 전체" and h["test"]["k"]["투입 전"] == 21 and h["verdict"].startswith("개선")
    assert r["daily"][0]["phase"] == "투입 전" and r["daily"][-1]["phase"] == "종료 후"
    st = rum["test"]["stats"]["투입"]
    assert st["max"] >= rum["test"]["투입"] >= st["min"] and st["max_d"] >= "2026-11-15" and st["n"] == 10
    assert any(e["animal"] == "101" for e in r["events"])
    n1 = len(api.calls)
    compute(trial(), Fetcher(api, xs, today=TODAY), db, mapper, TODAY)        # 두 번째: 저장본 사용
    assert len(api.calls) - n1 <= 1                                            # 최근 2일 재확인 정도만


def test_farms_did(db, tmp_path):
    mapper = AlertTypeMapper(load_toml("alert_types.toml"))
    r = compute(trial(design="farms", test_farms=["f1"], ctrl_farms=["f2"]), Fetcher(FakeAPI(), XStore(tmp_path / "x.db"), today=TODAY),
                db, mapper, TODAY)
    rum = next(m for m in r["metrics"] if m["key"] == "rum")
    assert abs(rum["ctrl_delta"]) < 6 and 22 < rum["net"] < 38 and rum["p"] < 0.05
    assert [a["key"] for a in r["arms"]] == ["test", "ctrl"]


def test_animals_design(db, tmp_path):
    mapper = AlertTypeMapper(load_toml("alert_types.toml"))
    t = trial(design="animals", test_animals="101 102 103 104 105 106 107 108", ctrl_animals="201,202,203,204,205,206,207,208,999")
    r = compute(t, Fetcher(FakeAPI(), XStore(tmp_path / "x.db"), today=TODAY), db, mapper, TODAY)
    assert any("999" in w for w in r["warnings"])
    rum = next(m for m in r["metrics"] if m["key"] == "rum")
    assert rum["n_animals"] == {"test": 8, "ctrl": 8} and 22 < rum["net"] < 38 and rum["verdict"] == "개선(유의)"
    assert len(r["animals"]) == 16 and r["animals"][0]["rum"]["delta"] is not None


def test_reports(db, tmp_path):
    import io
    from openpyxl import load_workbook
    from pptx import Presentation
    from smxmon.xtrial.report import build_pptx, build_xlsx, phase_avg_rows
    mapper = AlertTypeMapper(load_toml("alert_types.toml"))
    for t in (trial(), trial(design="farms", test_farms=["f1"], ctrl_farms=["f2"])):
        r = compute(t, Fetcher(FakeAPI(), XStore(tmp_path / f"x{t['design']}.db"), today=TODAY), db, mapper, TODAY)
        wb = load_workbook(io.BytesIO(build_xlsx(t, r)))
        assert wb.sheetnames[:3] == ["결과 요약", "보고서표", "그래프"] and "건강 메시지" in wb.sheetnames
        vals = [c.value for row in wb["결과 요약"].iter_rows() for c in row]
        assert "개선(유의)" in vals and any(str(v).startswith("• 반추") for v in vals)
        assert "3. 구간별 평균 · 최저 · 최고 (일평균 기준)" in vals and "최고 날짜" in vals
        assert len(wb["그래프"]._charts) == 4
        prs = Presentation(io.BytesIO(build_pptx(t, r)))
        texts = [sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame]
        assert len(prs.slides) == 3 + 4 + 1 + 1 + 1 and any("반추 일평균" in x for x in texts)
        assert any("투입 중 최고" in x for x in texts)
        from lxml import etree
        xml = "".join(etree.tostring(sh.chart._chartSpace, encoding="unicode") for sh in prs.slides[3].shapes if sh.has_chart)
        assert "최고 " in xml and "최저 " in xml
        h, rows = phase_avg_rows(r)
        assert rows[0][0] == "반추" and len(h) == 2 + 3 * len(r["arms"])


def test_web_flow(tmp_path, monkeypatch):
    import dataclasses
    import re
    import shutil
    from cryptography.fernet import Fernet
    import smxmon.cloud.web as web
    import smxmon.xtrial.web as xweb
    from smxmon.cloud.jobs import Runner
    from smxmon.cloud.store import CloudStore
    from smxmon.config import load_settings

    class API(FakeAPI):
        def __init__(self, s):
            super().__init__()
            self.s = s
    monkeypatch.setattr(web, "SmaxtecAPI", API)

    class D(date):
        @classmethod
        def today(cls):
            return TODAY
    monkeypatch.setattr(xweb, "date", D)
    import smxmon.xtrial.fetch as xf
    import smxmon.xtrial.analysis as xa
    monkeypatch.setattr(xf, "date", D)
    monkeypatch.setattr(xa, "date", D)
    store = CloudStore(tmp_path / "c", Fernet.generate_key(), "boss@x.kr")
    me, _ = store.upsert_user("boss@x.kr", "pw")
    store.allow("team@x.kr")
    other, _ = store.upsert_user("team@x.kr", "pw")
    (store.user_dir(me.uid) / "data").mkdir(parents=True)
    gen = _make_db(tmp_path)
    shutil.copy(gen, store.user_dir(me.uid) / "data" / "smaxtec.db")
    base = dataclasses.replace(load_settings(env_file=tmp_path / "none.env"), log_dir=tmp_path / "l")
    app = web.create_app(store, base, secure_cookie=False, runner=Runner(base, store), verify_login=lambda u, p: 0)
    app.testing = True
    c = app.test_client()
    r0 = c.get("/trial")                                         # 홈 화면 앱(비교시험): 로그인 후 다시 /trial 로
    assert r0.status_code == 302 and r0.headers["Location"].endswith("/login?next=%2Ftrial")
    lp = c.get(r0.headers["Location"]).get_data(as_text=True)
    assert "비교시험 로그인" in lp and 'name="next" value="/trial"' in lp and "/trial/manifest.webmanifest" in lp
    r1 = c.post("/login", data={"username": "boss@x.kr", "password": "pw", "next": "/trial"})
    assert r1.headers["Location"].endswith("/trial")
    assert c.post("/login", data={"username": "boss@x.kr", "password": "pw", "next": "//evil.com"}).headers["Location"].endswith("/")
    assert "새 시험 등록" in c.get("/trial").get_data(as_text=True)
    f = c.get("/trial/new").get_data(as_text=True)
    csrf = re.search(r'name="csrf" value="([^"]+)"', f).group(1)
    assert "<option value='시험목장'>" in f
    bad = c.post("/trial/save", data={"csrf": csrf, "name": "x", "design": "farms", "test_farms": "시험", "ctrl_farms": "없는목장",
                                      "start": "2026-11-10"}).get_data(as_text=True)
    assert "없는목장" in bad and "목장을 찾지 못함" in bad
    r = c.post("/trial/save", data={"csrf": csrf, "name": "효모 시험", "product": "효모", "design": "farms", "test_farms": "시험목장",
                                    "ctrl_farms": "대조", "start": "2026-11-10", "end": "2026-11-24", "adapt": "5", "pre_days": "7", "post_days": "7"})
    assert r.status_code == 302 and r.headers["Location"].endswith("?run=1")
    loc = r.headers["Location"]
    assert c.get(loc).status_code == 302
    page = c.get(loc.split("?")[0]).get_data(as_text=True)
    assert "결론 요약" in page and "개선(유의)" in page and "<svg" in page and "구간 평균 복사" in page and "data-tsv=" in page
    assert "class='xc'" in page and "투입 중 최고" in page and "최고·최저 표 복사" in page and "smxTipShow" in page
    tid = loc.split("/")[2].split("?")[0]
    x = c.get(f"/trial/{tid}/report.xlsx")
    assert x.status_code == 200 and x.data[:2] == b"PK"
    p = c.get(f"/trial/{tid}/report.pptx")
    assert p.status_code == 200 and p.data[:2] == b"PK"
    mf = c.get("/trial/manifest.webmanifest").get_json()
    assert mf["start_url"] == "/trial" and mf["short_name"] == "비교시험" and mf["icons"][0]["src"] == "/trial/icon-192.png"
    ic = c.get("/trial/icon-192.png")
    assert ic.status_code == 200 and ic.data[:4] == b"\x89PNG" and ic.data != c.get("/icon-192.png").data
    c2 = app.test_client()
    c2.post("/login", data={"username": "team@x.kr", "password": "pw"})
    assert c2.get(f"/trial/{tid}").status_code == 404          # 남의 시험은 안 보임(관리자는 보임)
    assert c.get("/").status_code in (200, 302)                 # 기존 앱 그대로
    hj = c.get("/api/herd?f=f1&d=30").get_json()               # 목장 상세 우군 그래프
    assert "html" in hj and hj["html"].count("<svg class='xc'") >= 4 and "착유우 1군" in hj["html"] and "data-hd='60'" in hj["html"]
    assert c.get("/api/herd?f=nope").status_code == 404


def _make_db(tmp_path):
    """웹 시험용 수집 DB 파일 생성(픽스처와 같은 내용)."""
    from smxmon.db import Database
    p = tmp_path / "web.db"
    with Database(p) as d:
        d.conn.execute("INSERT INTO farms VALUES ('f1','시험목장',100,'x','x','x')")
        d.conn.execute("INSERT INTO farms VALUES ('f2','대조목장',100,'x','x','x')")
        for i in range(1, 9):
            d.conn.execute("INSERT INTO animals VALUES ('f1',?,?,?,'착유우','',1,'x')", (f"t{i}", f"KR00{i}", f"10{i}"))
        for day in range(0, 20):
            d0 = START - timedelta(days=7) + timedelta(days=day)
            for j in range(3 if d0 < START else 0):
                t = f"{d0} 0{j}:00:00"
                d.conn.execute("INSERT INTO alerts(farm_id,animal_id,alert_type,alert_type_raw,occurred_at,first_seen_at,last_seen_at,status)"
                               " VALUES ('f1',?,'TEMP_HIGH','health_104',?,?,?,'event')", (f"t{j + 1}", t, t, t))
        d.conn.commit()
    return p


def test_rum_minutes():
    from smxmon.charts import rum_minutes
    assert rum_minutes("s", [100.0]) == (60.0, "분")
    assert rum_minutes("seconds", [100.0]) == (60.0, "분")
    assert rum_minutes("", [28000.0]) == (60.0, "분")      # 단위 없이 하루 1440 넘으면 초로 봄
    assert rum_minutes("", [480.0]) == (1.0, "")
    assert rum_minutes("min", [480.0]) == (1.0, "분")


def test_rum_bands(db, tmp_path):
    import io
    from openpyxl import load_workbook
    from pptx import Presentation
    from smxmon.xtrial.analysis import rum_band_label
    from smxmon.xtrial.report import build_pptx, build_xlsx, rum_band_rows
    assert [rum_band_label(v) for v in (399.9, 400, 449, 450, 520, 550, 600)] == [
        "400분 미만 위험", "400~450분 부족", "400~450분 부족", "450~500분 보통", "500~550분 양호", "550분 이상 우수", "550분 이상 우수"]
    mapper = AlertTypeMapper(load_toml("alert_types.toml"))
    r = compute(trial(), Fetcher(FakeAPI(), XStore(tmp_path / "x.db"), today=TODAY), db, mapper, TODAY)
    rb = r["rum_bands"]
    assert rb["basis"] == "일수" and len(rb["bands"]) == 5
    pre = next(x for x in rb["rows"] if x["phase"] == "투입 전")
    assert sum(pre["counts"]) == pre["n"] and pre["band"]
    assert any(s.startswith("반추(착유우 기준)") for s in r["summary"])
    rum = next(m for m in r["metrics"] if m["key"] == "rum")
    assert rum["band"]["test"]["투입"]
    h, rows = rum_band_rows(r)
    assert h[0] == "구간" and "500~550분(양호)" in h and len(rows) == len(rb["rows"])
    vals = [c.value for row in load_workbook(io.BytesIO(build_xlsx(trial(), r)))["결과 요약"].iter_rows() for c in row]
    assert "4. 착유 반추 구간 판정 (400·450·500·550분)" in vals
    prs = Presentation(io.BytesIO(build_pptx(trial(), r)))
    assert any("착유 반추 구간 판정" in sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    ra = compute(trial(design="animals", test_animals="101 102 103 104", ctrl_animals="201 202 203 204"),
                 Fetcher(FakeAPI(), XStore(tmp_path / "y.db"), today=TODAY), db, mapper, TODAY)
    assert ra["rum_bands"]["basis"] == "두수" and rum_band_rows(ra)[0][0] == "군"


def test_herd_chart(tmp_path):
    import json as _j
    import re as _re
    from smxmon.xtrial.herd import herd_data, herd_html
    fx = Fetcher(FakeAPI(), XStore(tmp_path / "x.db"), today=TODAY)
    h = herd_data(fx, "f1", 30, TODAY)
    assert [g["name"] for g in h["groups"]] == ["착유우 1군", "건유우"] and len(h["dates"]) == 30
    out = herd_html(h, 30)
    tips = [_j.loads(__import__("html").unescape(m)) for m in _re.findall(r"data-tip='([^']+)'", out)]
    assert len(tips) == 5 and tips[0]["lab"] == ["착유우 1군", "건유우"] and len(tips[0]["s"][0]) == 30
    assert any(v and v > 40 for v in tips[2]["s"][0])          # 하루 중 최고 체온


def test_phenomenon_signals_and_override(tmp_path, monkeypatch):
    from datetime import datetime
    from types import SimpleNamespace as NS
    from smxmon import actions
    g = NS(flags=[], rum_flag=False, lactating=True, rum=430.0)
    dhi = {"tests": [{"date": "2026-11-20", "scc200": 25.0, "fp_high_early": 30.0, "fp_low": 5.0, "mun": 19.0}]}
    s = NS(counts_72h={}, counts_d0={}, cluster=None, behaviour=[g], surge=True, transition=NS(flags=["x"]),
           dhi=dhi, last_ok_at=datetime(2026, 12, 1))
    sig = actions.signals(s)
    assert {"RUM_LOW", "SURGE", "TRANSITION", "SCC_HIGH", "FP_HIGH", "MUN_HIGH"} <= sig and "FP_LOW" not in sig
    ids = actions.farm_guides(s)
    assert {"rum_low", "surge", "transition", "scc_high", "fp_high", "mun"} <= set(ids)
    s.last_ok_at = datetime(2027, 3, 1)                       # 검정성적이 오래되면 제외
    assert "SCC_HIGH" not in actions.signals(s)
    # 관리자가 올린 뒤 새 기본 가이드는 붙고, 엑셀에서 지운 기본 가이드는 빠짐
    monkeypatch.setenv("SMX_ACTIONS_OVERRIDE", str(tmp_path / "ov.json"))
    actions._cache.clear()
    items = [g for g in actions.default_guides() if g["id"] not in ("surge", "mun")]
    actions.save_override(items)
    ids2 = [g["id"] for g in actions.guides()]
    assert "surge" not in ids2 and "rum_low" in ids2
    (tmp_path / "ov.json").write_text(__import__("json").dumps(items[:3]), encoding="utf-8")    # 예전 형식(목록)
    actions._cache.clear()
    assert len(actions.guides()) == len(actions.default_guides())
    actions._cache.clear()


def test_pick_temp_without_drink_variant():
    from smxmon.xtrial.fetch import pick
    assert pick(["temp", "temp_without_drink_cycles_mean", "rum_index"])["temp"] == "temp_without_drink_cycles_mean"
    assert pick(["temp", "rum_index"])["temp"] == "temp"


def test_rum_nofever_signal():
    from datetime import datetime, timedelta
    from types import SimpleNamespace as NS
    from smxmon.analysis import rum_nofever
    from smxmon import actions
    now = datetime(2026, 12, 8, 12)
    ev = []
    def a(aid, typ, h):
        ev.append((now - timedelta(hours=h), {"animal_id": aid, "animal_label": aid, "alert_type": typ}))
    for i in range(4):
        a(f"n{i}", "RUMINATION_DROP", 10 + i)            # 체온 정상 반추 감소 4두
    a("f1", "RUMINATION_DROP", 5); a("f1", "TEMP_HIGH", 20)   # 발열 동반 → 제외
    a("c1", "RUMINATION_DROP", 5); a("c1", "CALVING", 40)     # 분만 직후 → 제외
    a("h1", "RUMINATION_DROP", 5); a("h1", "HEAT", 8)         # 발정 → 제외
    r = rum_nofever(ev, [], now, 100, {})
    assert r and r["n"] == 4 and set(r["animals"]) == {"n0", "n1", "n2", "n3"}
    assert rum_nofever(ev[:2], [], now, 100, {}) is None
    g = NS(group_name="착유1군", rum_flag=True, lactating=True, flags=["반추 -40분"])
    assert rum_nofever([], [g], now, 100, {})["groups"] == ["착유1군"]
    s = NS(counts_72h={}, counts_d0={}, cluster=None, behaviour=[], rum_nofever=r, dhi=None, last_ok_at=now)
    assert "rum_nofever" in actions.farm_guides(s)
    ids = {x["id"] for x in actions.visible_guides(False, False)}
    assert "rum_nofever" in ids and "sara" not in ids and not any("PH_LOW" in x["when"] for x in actions.visible_guides(False, False))


def test_retired_sara_hidden_even_in_override(tmp_path, monkeypatch):
    import json as _j
    from smxmon import actions
    monkeypatch.setenv("SMX_ACTIONS_OVERRIDE", str(tmp_path / "ov.json"))
    old = {"id": "sara", "title": "반추위 산증", "when": ["GROUP_RUM"], "check": ["x"], "act": [], "vet": [], "ref": []}
    (tmp_path / "ov.json").write_text(_j.dumps([old]), encoding="utf-8")
    actions._cache.clear()
    assert "sara" not in {g["id"] for g in actions.guides()}
    actions._cache.clear()
