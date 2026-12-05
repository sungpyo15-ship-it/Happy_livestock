"""투입 전후 비교 결과 → 엑셀(목록 + 건별 A4 1장) / 앱용 데이터."""
from __future__ import annotations

import statistics
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.utils import get_column_letter
from openpyxl.styles import Alignment, Font, PatternFill

from .trials import MetricRow, TrialResult
from .visit import BOX, NAVY, _merge_text, _section

F = "맑은 고딕"
VERDICT_COLOR = {"개선(유의)": "1E7B34", "개선 경향": "4F8A2F", "악화(유의)": "C00000", "악화 경향": "C65911"}
CAUTION = [
    "무작위 대조시험이 아닌 '관찰 비교'입니다. 같은 기간의 날씨, 사료 원료 로트, 우군 구성(분만·건유·이동) 변화가 함께 영향을 줍니다.",
    "대조 목장 변화 = 같은 날짜 다른 담당 목장(착유 그룹) 값의 중앙값 변화(알림은 대조 목장 합산 발생률 변화). 순효과 = 이 목장 변화 − 대조 변화 (계절·날씨 영향 일부 보정).",
    "p값(대조보정): 순효과가 우연일 확률. 0.05 미만이면 '우연일 가능성이 낮음'. 일별 값은 서로 연관돼 있어 실제보다 작게 나올 수 있으므로 참고용.",
    "알림 지표는 목장 전체 기준(그룹 구분 없음). 100두·일당 두수 = 기간 중 하루 평균 알림 개체 수 ÷ 센서 두수 × 100.",
]


def _fmt(v, k=1):
    return "-" if v is None else f"{v:.{k}f}"


def _sgn(v, k=1):
    return "-" if v is None else f"{v:+.{k}f}"


def _p(v):
    return "-" if v is None else ("<0.001" if v < 0.001 else f"{v:.3f}")


def _metric_rows(ms: list[MetricRow], counts: bool = False) -> list[list[Any]]:
    out = []
    for m in ms:
        out.append([m.name, m.unit, _fmt(m.before, 2 if counts else 1) + (f" ({m.n_before})" if counts else ""),
                    _fmt(m.after, 2 if counts else 1) + (f" ({m.n_after})" if counts else ""),
                    _sgn(m.delta, 2 if counts else 1), _sgn(m.pct, 0) + ("%" if m.pct is not None else ""),
                    (_sgn(m.ctrl, 2 if counts else 1) + f" ({m.ctrl_n})") if m.ctrl is not None else "-",
                    _sgn(m.net, 2 if counts else 1), _p(m.p), m.verdict])
    return out


def _table(ws, row, headers, rows):
    from openpyxl.styles import Border  # noqa: F401
    for r_i, vals in enumerate([headers] + rows):
        for c_i, v in enumerate(vals, 1):
            c = ws.cell(row=row, column=c_i, value=v)
            c.border = BOX
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            if r_i == 0:
                c.font = Font(name=F, size=8, bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor=NAVY)
            else:
                c.font = Font(name=F, size=8.5, bold=(c_i == len(vals)),
                              color=VERDICT_COLOR.get(str(v), "000000") if c_i == len(vals) else "000000")
        ws.row_dimensions[row].height = 26 if r_i == 0 else 16
        row += 1
    return row


HDR = ["지표", "단위", "투입 전", "투입 후", "변화", "변화%", "대조목장\n변화(곳)", "순효과", "p값\n(대조보정)", "판정"]


PHASE_FILL = {"투입 전": "F2F2F2", "적응": "FFF2CC", "투입": "DDEBF7", "종료 후": "FCE4D6"}


def _line_chart(ws, anchor: str, cats_col: int, data_cols: tuple[int, int], r0: int, n: int, title: str, colors, y_title=""):
    ch = LineChart()
    ch.title, ch.height, ch.width = title, 6.5, 17.5
    ch.visible_cells_only = False
    ch.add_data(Reference(ws, min_col=data_cols[0], max_col=data_cols[1], min_row=r0, max_row=r0 + n), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=cats_col, min_row=r0 + 1, max_row=r0 + n))
    for ser, color in zip(ch.series, colors):
        ser.smooth = False
        ser.graphicalProperties.line.solidFill = color
        ser.graphicalProperties.line.width = 20000
    ch.y_axis.title = y_title
    ch.y_axis.majorGridlines = None
    ch.legend.position = "b"
    ws.add_chart(ch, anchor)


# ───────── 보고서용 표: 투입 전 7일 · 투입 기간 · 종료 후 7일 (복사해 보고서에 붙여넣기) ─────────
REP_COLS = [("날짜", "date", None), ("구분", "phase", None), ("우군 반추(분/일)", "rum", 0), ("누운 시간(시간/일)", "lying", 1),
            ("우군 평균 체온(℃)", "gtemp", 2), ("체온상승 두수", "temp_n", None), ("알림 당시 체온(℃)", "temp_avg", 2),
            ("반추감소 두수", "rum_n", None), ("건강알림 두수", "health_n", None)]
REP_NUM = [c for c in REP_COLS if c[1] not in ("date", "phase")]


def report_window(r: TrialResult, pad: int = 7) -> dict[str, Any]:
    """투입 시작 7일 전 ~ 종료 7일 후(종료일 없으면 오늘까지) 일별 값 + 구간 평균."""
    t = r.trial
    if t.start == date.min or t.error or not r.daily_full:      # 시작일 오류·계산 실패 시험은 표 없음
        return {"from": None, "to": None, "rows": [], "avg": []}
    try:
        d0 = t.start - timedelta(days=pad)
    except OverflowError:
        d0 = date.min
    try:
        d1 = (t.end + timedelta(days=pad)) if t.end else date.max
    except OverflowError:
        d1 = date.max
    rows = []
    for x in r.daily_full:
        d = datetime.strptime(x["date"], "%Y-%m-%d").date()
        if d0 <= d <= d1:
            row = {"date": x["date"], "phase": "투입(적응)" if x["phase"] == "적응" else x["phase"]}
            for _, k, dec in REP_NUM:
                v = x.get(k)
                row[k] = (round(v, dec) if dec else round(v)) if isinstance(v, float) and dec is not None else v
            rows.append(row)

    def avg(label: str, phases: tuple[str, ...]) -> dict[str, Any] | None:
        sel = [x for x in rows if x["phase"] in phases]
        if not sel:
            return None
        out = {"label": label, "days": len(sel), "from": sel[0]["date"], "to": sel[-1]["date"]}
        for _, k, dec in REP_NUM:
            vs = [x[k] for x in sel if x[k] is not None]
            out[k] = None if not vs else round(statistics.mean(vs), 2 if dec == 2 else 1)
        return out
    avgs = [a for a in (avg("투입 전 7일", ("투입 전",)), avg("투입 기간 전체", ("투입(적응)", "투입")),
                        avg(f"투입 기간(적응 {t.adapt}일 제외)", ("투입",)), avg("종료 후 7일", ("종료 후",))) if a]
    return {"from": rows[0]["date"] if rows else None, "to": rows[-1]["date"] if rows else None, "rows": rows, "avg": avgs}


def add_report_table_sheet(wb: Workbook, r: TrialResult, idx: int, after: str):
    """보고서용 표 시트 — 구간 평균 + 일별 (그대로 복사해 한글·워드·PPT 에 붙여넣기)."""
    w = report_window(r)
    if not w["rows"]:
        return
    t = r.trial
    ws = wb.create_sheet(f"{idx}_보고서표", wb.sheetnames.index(after) + 1)
    ws.sheet_view.showGridLines = False
    ws["A1"] = f"{t.farm_name or t.farm_key} · {t.product} — 투입 전 7일 · 투입 기간 · 종료 후 7일"
    ws["A1"].font = Font(name=F, bold=True, size=12)
    ws["A2"] = (f"투입 {t.start:%Y-%m-%d} ~ {t.end:%Y-%m-%d}" if t.end else f"투입 {t.start:%Y-%m-%d} ~ (진행 중)") + \
        f" · 표 범위 {w['from']} ~ {w['to']} · 반추·누운 시간·우군 체온 = 대상 그룹 평균, 두수 = 그날 알림 난 개체 수(목장 전체)"
    ws["A2"].font = Font(name=F, size=8, color="595959")
    hdr_font, hdr_fill = Font(name=F, size=9, bold=True, color="FFFFFF"), PatternFill("solid", fgColor=NAVY)

    def put(row, vals, font=None, fill=None, fmt=None):
        for j, v in enumerate(vals, 1):
            c = ws.cell(row=row, column=j, value=v)
            c.border = BOX
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            c.font = font or Font(name=F, size=9)
            if fill:
                c.fill = fill
            if fmt and j > 2 and isinstance(v, float):
                c.number_format = fmt[j - 1]
    fmts = ["", ""] + [("0.00" if dec == 2 else "0.0") for _, _, dec in REP_NUM]
    row = 4
    ws.cell(row=row, column=1, value="1. 구간 평균").font = Font(name=F, bold=True, size=10, color=NAVY)
    row += 1
    put(row, ["구간", "기간(일수)"] + [h for h, _, _ in REP_NUM], hdr_font, hdr_fill)
    ws.row_dimensions[row].height = 30
    for a in w["avg"]:
        row += 1
        put(row, [a["label"], f"{a['from'][5:]}~{a['to'][5:]} ({a['days']}일)"] + [a[k] for _, k, _ in REP_NUM],
            Font(name=F, size=9, bold=True), PatternFill("solid", fgColor="F7F9FC"), fmts)
    row += 2
    ws.cell(row=row, column=1, value="2. 일별").font = Font(name=F, bold=True, size=10, color=NAVY)
    row += 1
    put(row, [h for h, _, _ in REP_COLS], hdr_font, hdr_fill)
    ws.row_dimensions[row].height = 30
    for x in w["rows"]:
        row += 1
        put(row, [x["date"], x["phase"]] + [x[k] for _, k, _ in REP_NUM], None,
            PatternFill("solid", fgColor=PHASE_FILL.get("적응" if x["phase"] == "투입(적응)" else x["phase"], "FFFFFF")),
            ["", ""] + [("0.00" if dec == 2 else "0" if dec == 0 else "0.0" if dec else "0") for _, _, dec in REP_NUM])
    for j, wd in enumerate([22, 16, 11, 11, 11, 10, 11, 10, 10], 1):
        ws.column_dimensions[get_column_letter(j)].width = wd
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0


def add_trial_sheet(wb: Workbook, r: TrialResult, idx: int):
    """제출용 보고서: ① 본문(요약·행동·체온·건강알림·그래프·방법) ② 일별 전체 자료 ③ 개체별 체온 상승 알림."""
    t = r.trial
    name = (t.farm_name or t.farm_key)[:10].replace("/", "_")
    ws = wb.create_sheet(f"{idx}_{name}")
    ws.sheet_view.showGridLines = False
    for col, w in zip("ABCDEFGHIJ", [16, 9, 10, 10, 10, 8, 7, 10, 8, 11]):
        ws.column_dimensions[col].width = w
    _merge_text(ws, 1, f"사료·첨가제 투입 효과 보고서 | {t.farm_name or t.farm_key}", bold=True, size=14, height=22)
    _merge_text(ws, 2, f"{t.product}" + (f"  [{t.kind}]" if t.kind else ""), bold=True, size=11, color=NAVY, height=18)
    per = f"{t.start:%Y-%m-%d} ~ {t.end:%Y-%m-%d}" if t.end else f"{t.start:%Y-%m-%d} ~ (진행 중)"
    info = [("투입 기간", per + f" · 적응 {t.adapt}일은 비교에서 제외"),
            ("비교 구간", (f"투입 전 {r.before[0]:%Y-%m-%d}~{r.before[1]:%m-%d} · 투입 중 {r.after[0]:%Y-%m-%d}~{r.after[1]:%m-%d}"
                       if r.before and r.after and r.after[1] >= r.after[0] else "-")
             + (f" · 종료 후 {r.post[0]:%Y-%m-%d}~{r.post[1]:%m-%d}" if r.post else "")),
            ("대상", f"그룹 {', '.join(r.groups) or '-'} · 센서 장착 {r.herd or '-'}두 (그룹 행동 = 대상 그룹 두수 가중 평균, 알림 = 목장 전체)"),
            ("자료", "smaXtec 볼루스 센서(그룹 행동 KPI·건강 알림) · 대조 = 같은 기간 담당 다른 목장"),
            ("상태", r.status + (f" · 메모: {t.memo}" if t.memo else ""))]
    row = 3
    for k, v in info:
        ws.cell(row=row, column=1, value=k).font = Font(name=F, size=8.5, bold=True, color="595959")
        _merge_text(ws, row, v, size=8.5, col1=2, height=15)
        row += 1
    row += 1
    row = _section(ws, row, "1. 결론 요약")
    for s_ in r.summary:
        _merge_text(ws, row, "• " + s_, size=9, height=16 if len(s_) < 70 else 28)
        row += 1
    row += 1
    hdr3 = ["지표", "단위", "투입 전", "투입 중", "종료 후", "변화", "변화%", "대조 변화", "p값", "판정"]

    def rows3(ms, k=1):
        return [[m.name, m.unit, _fmt(m.before, k), _fmt(m.after, k), _fmt(m.post, k), _sgn(m.delta, k),
                 _fmt(m.pct, 0) if m.pct is not None else "-", _sgn(m.ctrl, k), _p(m.p), m.verdict] for m in ms]
    if r.beh:
        row = _section(ws, row, "2. 우군(대상 그룹) 행동 — 일 평균")
        row = _table(ws, row, hdr3, rows3(r.beh)) + 1
    temp_alert = [m for m in r.alerts if m.key == "TEMP_HIGH"]
    if temp_alert or r.temp:
        row = _section(ws, row, "3. 체온 — 우군 평균 체온 · 체온 상승 알림 개체 수 · 알림 당시 체온")
        row = _table(ws, row, hdr3, rows3(temp_alert, 2) + rows3(r.temp, 2)) + 1
        _merge_text(ws, row, "우군 평균 체온 = smaXtec 대상 그룹 일평균 체온(음수 영향 제외값, 투입 목장만 수집 — 대조 보정 없음, '참고'). 체온 상승 알림 = smaXtec 체온 상승·고체온 알림(100두·일당 두수). 알림 당시 체온 = 알림에 함께 기록된 체온값(볼루스·제2위)의 평균. "
                    "개체별 목록은 '체온알림' 시트.", size=7.5, color="595959", height=24)
        row += 2
    if r.alerts:
        row = _section(ws, row, "4. 건강 알림 — 100두·일당 알림 개체 수")
        row = _table(ws, row, hdr3, rows3([m for m in r.alerts if m.key != "TEMP_HIGH"], 2)) + 1
    # 일별 원자료 시트 + 그래프용 데이터
    wd = wb.create_sheet(f"{idx}_일별")
    cols = [("날짜", "date", None), ("구분", "phase", None), ("반추(분)", "rum", 0), ("누운 시간(h)", "lying", 1),
            ("누워반추%", "share", 0), ("함께 눕기%", "sync", 0), ("서 있기(h)", "standing", 1), ("이동(h)", "moving", 1),
            ("우군 평균체온℃", "gtemp", 2), ("체온상승 두수", "temp_n", None), ("체온상승 평균체온℃", "temp_avg", 2), ("반추감소 두수", "rum_n", None),
            ("케토시스 두수", "ket_n", None), ("건강알림 두수", "health_n", None), ("그룹 경보", "group_alarm", None),
            ("고온스트레스", "heat_stress", None)]
    wd["A1"] = f"일별 자료 — {t.farm_name or t.farm_key} · {t.product}"
    wd["A1"].font = Font(name=F, bold=True, size=12)
    wd["A2"] = "구분: 투입 전 / 적응(비교 제외) / 투입 / 종료 후 · 행동 = 대상 그룹 평균(하루 자료가 불완전한 날은 빈칸) · 알림 = 목장 전체 그날 알림 개체 수"
    wd["A2"].font = Font(name=F, size=8, color="595959")
    for j, (h, _, _) in enumerate(cols, 1):
        c = wd.cell(row=4, column=j, value=h)
        c.font, c.fill = Font(name=F, size=9, bold=True, color="FFFFFF"), PatternFill("solid", fgColor=NAVY)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        wd.column_dimensions[chr(64 + j)].width = 11 if j > 1 else 12
    wd.row_dimensions[4].height = 30
    for i, x in enumerate(r.daily_full, 5):
        for j, (_, k, dec) in enumerate(cols, 1):
            v = x.get(k)
            c = wd.cell(row=i, column=j, value=(round(v, dec) if dec is not None and v is not None else v))
            c.font = Font(name=F, size=9)
            c.fill = PatternFill("solid", fgColor=PHASE_FILL.get(x["phase"], "FFFFFF"))
            c.alignment = Alignment(horizontal="center")
    wd.freeze_panes = "C5"
    # 그래프 데이터(숨김 열): 날짜 / 투입 전 / 투입 중 / 종료 후 — 반추, 체온상승 두수
    n = len(r.daily_full)
    if n:
        g0 = 4
        for j, h in enumerate(["날짜", "투입 전", "투입 중", "종료 후", "날짜", "체온상승 두수"], 18):
            wd.cell(row=g0, column=j, value=h)
        for i, x in enumerate(r.daily_full, g0 + 1):
            wd.cell(row=i, column=18, value=x["date"][5:])
            col = {"투입 전": 19, "투입": 20, "종료 후": 21}.get(x["phase"])
            if col and x["rum"] is not None:
                wd.cell(row=i, column=col, value=round(x["rum"]))
            wd.cell(row=i, column=22, value=x["date"][5:])
            wd.cell(row=i, column=23, value=x["temp_n"])
        row = _section(ws, row, "5. 일별 그래프 — 우군 반추 시간 · 체온 상승 개체 수 · 우군 평균 체온")
        ch = LineChart()
        ch.title, ch.height, ch.width = "우군 반추 시간 (분/일)", 6.5, 17.5
        ch.add_data(Reference(wd, min_col=19, max_col=21, min_row=g0, max_row=g0 + n), titles_from_data=True)
        ch.set_categories(Reference(wd, min_col=18, min_row=g0 + 1, max_row=g0 + n))
        for ser, color in zip(ch.series, ("A6A6A6", NAVY, "ED7D31")):
            ser.smooth = False
            ser.graphicalProperties.line.solidFill = color
            ser.graphicalProperties.line.width = 20000
        ch.y_axis.majorGridlines = None
        ch.legend.position = "b"
        ws.add_chart(ch, f"A{row}")
        row += 14
        from openpyxl.chart import BarChart
        bc = BarChart()
        bc.title, bc.height, bc.width = "체온 상승 알림 개체 수 (두/일)", 5.5, 17.5
        bc.add_data(Reference(wd, min_col=23, min_row=g0, max_row=g0 + n), titles_from_data=True)
        bc.set_categories(Reference(wd, min_col=22, min_row=g0 + 1, max_row=g0 + n))
        bc.series[0].graphicalProperties.solidFill = "C00000"
        bc.legend = None
        bc.y_axis.majorGridlines = None
        ws.add_chart(bc, f"A{row}")
        row += 12
        if any(x.get("gtemp") is not None for x in r.daily_full):     # 우군 평균 체온(smaXtec 그룹 일평균)
            for j, h in enumerate(["날짜", "투입 전", "투입 중", "종료 후"], 24):
                wd.cell(row=g0, column=j, value=h)
            for i, x in enumerate(r.daily_full, g0 + 1):
                wd.cell(row=i, column=24, value=x["date"][5:])
                col = {"투입 전": 25, "투입": 26, "종료 후": 27}.get(x["phase"])
                if col and x.get("gtemp") is not None:
                    wd.cell(row=i, column=col, value=round(x["gtemp"], 2))
            tc = LineChart()
            tc.title, tc.height, tc.width = "우군 평균 체온 (℃, 그룹 일평균)", 6.0, 17.5
            tc.add_data(Reference(wd, min_col=25, max_col=27, min_row=g0, max_row=g0 + n), titles_from_data=True)
            tc.set_categories(Reference(wd, min_col=24, min_row=g0 + 1, max_row=g0 + n))
            for ser, color in zip(tc.series, ("A6A6A6", "C00000", "ED7D31")):
                ser.smooth = False
                ser.graphicalProperties.line.solidFill = color
                ser.graphicalProperties.line.width = 20000
            tc.y_axis.majorGridlines = None
            tc.legend.position = "b"
            ws.add_chart(tc, f"A{row}")
            row += 13
        for c in range(18, 28):
            wd.column_dimensions[get_column_letter(c)].hidden = True
    # 개체별 체온 상승 알림 시트
    wt = wb.create_sheet(f"{idx}_체온알림")
    wt["A1"] = f"개체별 체온 상승 알림 — {t.farm_name or t.farm_key} ({r.daily_full[0]['date'] if r.daily_full else ''} ~ {r.daily_full[-1]['date'] if r.daily_full else ''})"
    wt["A1"].font = Font(name=F, bold=True, size=12)
    for j, h in enumerate(["발생 시각", "개체", "알림", "체온(℃)", "구분"], 1):
        c = wt.cell(row=3, column=j, value=h)
        c.font, c.fill = Font(name=F, size=9, bold=True, color="FFFFFF"), PatternFill("solid", fgColor=NAVY)
        wt.column_dimensions[chr(64 + j)].width = [17, 12, 10, 9, 10][j - 1]
    for i, e in enumerate(r.temp_events, 4):
        for j, v in enumerate([e["t"], e["label"], e["kind"], e["value"], e["phase"]], 1):
            c = wt.cell(row=i, column=j, value=v)
            c.font = Font(name=F, size=9)
            c.fill = PatternFill("solid", fgColor=PHASE_FILL.get(e["phase"], "FFFFFF"))
    if not r.temp_events:
        wt["A4"] = "기간 중 체온 상승 알림 없음"
    wt.freeze_panes = "A4"
    row = _section(ws, row, "6. 방법 · 해석 주의")
    for c in ["비교 방법: 투입 기간(시작일+적응기간 ~ 종료일)과 같은 길이의 투입 전 기간을 비교하고, 종료 후 기간으로 되돌아오는지 확인.",
              *CAUTION]:
        _merge_text(ws, row, "· " + c, size=7.5, color="595959", height=24)
        row += 1
    _merge_text(ws, row + 1, "※ smaXtec 센서 데이터 기반 관찰 비교 자료(무작위 대조시험 아님). 목장 데이터 — 농장주 동의 없이 외부 공유 금지.",
                size=7, color="7F7F7F")
    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.print_area = f"A1:J{row + 1}"


def add_index_sheet(wb: Workbook, results: list[TrialResult], title: str = "투입비교"):
    ws = wb.create_sheet(title)
    ws["A1"] = "사료·첨가제 투입 전후 비교 목록"
    ws["A1"].font = Font(name=F, bold=True, size=14)
    ws["A2"] = "입력: 프로그램 폴더의 '투입기록.xlsx' (9_TRIALS.bat). 건별 상세는 reports\\투입비교_날짜.xlsx"
    ws["A2"].font = Font(name=F, size=9, color="595959")
    hdr = ["목장", "제품·변경 내용", "구분", "시작일", "상태", "반추 변화(분)", "순효과", "판정", "건강알림 변화", "판정", "요약"]
    for i, h in enumerate(hdr, 1):
        c = ws.cell(row=4, column=i, value=h)
        c.font = Font(name=F, bold=True, color="FFFFFF", size=10)
        c.fill = PatternFill("solid", fgColor=NAVY)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for col, w in zip("ABCDEFGHIJK", [18, 28, 9, 11, 26, 10, 8, 11, 11, 11, 70]):
        ws.column_dimensions[col].width = w
    for i, r in enumerate(results, 5):
        rum = next((m for m in r.beh if m.key == "rum"), None)
        hl = next((m for m in r.alerts if m.key == "_HEALTH"), None)
        vals = [r.trial.farm_name or r.trial.farm_key, r.trial.product, r.trial.kind, f"{r.trial.start:%Y-%m-%d}"
                if r.trial.start.year > 1 else "-", r.status, _sgn(rum.delta) if rum else "-",
                _sgn(rum.net) if rum else "-", rum.verdict if rum else "-",
                _sgn(hl.delta, 2) if hl else "-", hl.verdict if hl else "-", " / ".join(r.summary[:2])]
        for c_i, v in enumerate(vals, 1):
            c = ws.cell(row=i, column=c_i, value=v)
            c.font = Font(name=F, size=10, color=VERDICT_COLOR.get(str(v), "000000"), bold=str(v) in VERDICT_COLOR)
            c.border = BOX
            c.alignment = Alignment(vertical="center", wrap_text=c_i in (2, 5, 11))
    if not results:
        ws["A5"] = "등록된 투입 기록이 없습니다. 9_TRIALS.bat 으로 투입기록.xlsx 를 열어 입력하세요."
    ws.freeze_panes = "B5"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0


def build_trials_workbook(results: list[TrialResult], out: Path) -> Path:
    wb = Workbook()
    wb.remove(wb.active)
    add_index_sheet(wb, results, "목록")
    for i, r in enumerate(results, 1):
        if r.before:
            add_trial_sheet(wb, r, i)
            main = next(n for n in wb.sheetnames if n.startswith(f"{i}_") and not n.endswith(("_일별", "_체온알림")))
            add_report_table_sheet(wb, r, i, main)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


def trial_payload(r: TrialResult) -> dict[str, Any]:
    def m(x: MetricRow):
        return {"name": x.name, "unit": x.unit, "before": x.before, "after": x.after, "delta": x.delta, "pct": x.pct,
                "p": x.p, "ctrl": x.ctrl, "ctrl_n": x.ctrl_n, "net": x.net, "verdict": x.verdict,
                "nb": x.n_before, "na": x.n_after, "post": x.post, "np": x.n_post}
    t = r.trial
    return {"farm": t.farm_name or t.farm_key, "farm_id": t.farm_id, "product": t.product, "kind": t.kind,
            "start": f"{t.start:%Y-%m-%d}" if t.start.year > 1 else "-", "adapt": t.adapt, "days": t.days,
            "end": f"{t.end:%Y-%m-%d}" if t.end else None,
            "post": [f"{d:%m/%d}" for d in r.post] if r.post else None,
            "temp": [m(x) for x in r.temp],
            "temp_events": r.temp_events[-80:],
            "rep": report_window(r),
            "full": [{"d": x["date"][5:].replace("-", "/"), "ph": x["phase"], "rum": None if x["rum"] is None else round(x["rum"]),
                      "lying": None if x["lying"] is None else round(x["lying"], 1), "tn": x["temp_n"],
                      "gt": None if x.get("gtemp") is None else round(x["gtemp"], 2),
                      "ta": None if x["temp_avg"] is None else round(x["temp_avg"], 2), "rn": x["rum_n"], "hn": x["health_n"],
                      "hs": x["heat_stress"]} for x in r.daily_full],
            "period": [{**x, "rum": None if x["rum"] is None else round(x["rum"]),
                        "lying": None if x["lying"] is None else round(x["lying"], 1),
                        "share": None if x["share"] is None else round(x["share"])} for x in r.period],
            "status": r.status, "groups": r.groups, "herd": r.herd, "memo": t.memo,
            "before": [f"{d:%m/%d}" for d in r.before] if r.before else None,
            "after": ([f"{r.after[0]:%m/%d}", f"{r.after[1]:%m/%d}" if r.after[1] >= r.after[0] else None]
                      if r.after else None),
            "summary": r.summary, "beh": [m(x) for x in r.beh], "alerts": [m(x) for x in r.alerts],
            "rum": [[d, None if v is None else round(v)] for d, v in r.daily_rum]}
