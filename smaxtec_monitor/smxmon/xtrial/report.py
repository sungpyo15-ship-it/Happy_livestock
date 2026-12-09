"""비교시험 결과물 — 제출용 엑셀 · 제안·영업용 PPT · 앱 표 복사용 표."""
from __future__ import annotations

import io
from typing import Any

from .fetch import METRICS

F = "맑은 고딕"
NAVY, GRAY, ORANGE, RED = "1F4E78", "A6A6A6", "ED7D31", "C00000"
VCOL = {"개선(유의)": "1E7B34", "개선 경향": "4F8A2F", "악화(유의)": "C00000", "악화 경향": "C65911"}
PH_FILL = {"투입 전": "F2F2F2", "적응": "FFF2CC", "투입": "DDEBF7", "종료 후": "FCE4D6"}
CAUTION = [
    "smaXtec 볼루스 센서의 일평균 값(반추·활동·체온·음수)과 건강 메시지(알림)를 그대로 사용했습니다. 반추·활동 지수는 smaXtec 고유 단위입니다.",
    "적응 기간은 비교에서 제외합니다. 비교 = 투입 전 구간 vs 투입 구간(적응 제외). 종료 후 구간은 원래대로 돌아가는지 확인용입니다.",
    "p값: 차이가 우연일 확률(0.05 미만 = 우연일 가능성 낮음 '유의', 0.2 미만 = '경향'). 일별 값은 서로 연관돼 실제보다 작게 나올 수 있어 참고용입니다.",
    "무작위 배정 시험이 아니면 날씨·사료 원료·우군 구성(분만·이동) 변화가 함께 영향을 줍니다. 대조 목장·대조군이 있으면 같은 기간 변화를 빼서(순효과) 일부 보정합니다.",
    "건강 메시지 = (개체·날짜·종류) 중복 제외 발생 두수, 100두·일당. 우군 구성은 계산 시점 기준입니다.",
]


def f(v, k=2):
    return "" if v is None else round(v, k)


def p_txt(p):
    return "-" if p is None else "<0.001" if p < 0.001 else f"{p:.3f}"


def info_rows(t: dict[str, Any], r: dict[str, Any]) -> list[tuple[str, str]]:
    ph = r["phases"]
    per = lambda k: "-" if not ph.get(k) else f"{ph[k][0]} ~ {ph[k][1]}"  # noqa: E731
    rows = [("시험명", t.get("name") or ""), ("제품·처리", t.get("product") or ""), ("시험 방식", r["design_name"])]
    rows += [(a["label"], f"{a['n']}두 · {a['desc']}") for a in r["arms"]]
    rows += [("투입 전", per("투입 전")), ("적응(비교 제외)", per("적응")), ("투입", per("투입")), ("종료 후", per("종료 후"))]
    if t.get("memo"):
        rows.append(("메모", t["memo"]))
    rows.append(("계산", f"{r['computed']} · smaXtec 자료"))
    return rows


def metric_rows(r: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    ctrl = len(r["arms"]) > 1
    h = ["지표", "단위", "군", "투입 전", "투입", "종료 후", "변화"] + (["대조 변화", "순효과"] if ctrl else []) + ["p값", "판정"]
    rows = []
    for m in r["metrics"]:
        for a in r["arms"]:
            v = m[a["key"]]
            first = a["key"] == "test"
            d = m.get("delta") if first else m.get("ctrl_delta")
            row = [m["name"] if first else "", m["unit"] if first else "", a["label"], f(v["투입 전"]), f(v["투입"]), f(v["종료 후"]), f(d)]
            if ctrl:
                row += [f(m.get("ctrl_delta")) if first else "", f(m.get("net")) if first else ""]
            row += [p_txt(m.get("p")) if first else "", m["verdict"] if first else ""]
            rows.append(row)
    for m in r["messages"]:
        for a in r["arms"]:
            v = m[a["key"]]
            first = a["key"] == "test"
            row = [m["name"] if first else "", "두/100두·일" if first else "", a["label"], f(v["투입 전"]), f(v["투입"]), f(v["종료 후"]),
                   f(m.get("delta")) if first else ""]
            if ctrl:
                row += ["", f(m.get("net")) if first else ""]
            row += [p_txt(m.get("p")) if first else "", m["verdict"] if first else ""]
            rows.append(row)
    return h, rows


def range_rows(r: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    """구간별 평균·최저·최고(날짜)·표준편차 — 보고서에 쓰는 대표 수치."""
    h = ["지표", "단위", "군", "구간", "평균", "최저", "최저 날짜", "최고", "최고 날짜", "표준편차", "일수"]
    rows = []
    for m in r["metrics"]:
        k = 2 if m["key"] == "temp" else 1
        for a in r["arms"]:
            for p in ("투입 전", "투입", "종료 후"):
                st = (m[a["key"]].get("stats") or {}).get(p)
                if not st:
                    continue
                rows.append([m["name"], m["unit"], a["label"], p, f(m[a["key"]][p], k), f(st["min"], k), st["min_d"][5:].replace("-", "/"),
                             f(st["max"], k), st["max_d"][5:].replace("-", "/"), f(st["sd"], k), st["n"]])
    return h, rows


def daily_rows(r: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    arms = r["arms"]
    keys = [k for k in METRICS if any(m["key"] == k for m in r["metrics"])]
    h = ["날짜", "구분"]
    for a in arms:
        h += [f"{a['label']} {METRICS[k][0]}" for k in keys] + [f"{a['label']} 건강메시지(두)"]
    rows = []
    for d in r["daily"]:
        row = [d["date"], d["phase"]]
        for a in arms:
            row += [f(d[a["key"]].get(k)) for k in keys] + [d[a["key"]].get("msg")]
        rows.append(row)
    tm = [a for a in arms if any(d[a["key"]].get("temp_max") is not None for d in r["daily"])]
    if tm:                                     # 맨 뒤에 붙임(엑셀 그래프 열 위치 유지)
        h += [f"{a['label']} 체온 하루 최고" for a in tm]
        for row, d in zip(rows, r["daily"]):
            row += [f(d[a["key"]].get("temp_max")) for a in tm]
    return h, rows


def phase_avg_rows(r: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    """구간 평균(보고서에 바로 붙여넣는 표)."""
    arms = r["arms"]
    h = ["항목", "단위"] + [f"{a['label']} {p}" for a in arms for p in ("투입 전", "투입", "종료 후")]
    rows = [[m["name"], m["unit"]] + [f(m[a["key"]][p]) for a in arms for p in ("투입 전", "투입", "종료 후")] for m in r["metrics"]]
    rows += [[m["name"], "두/100두·일"] + [f(m[a["key"]][p]) for a in arms for p in ("투입 전", "투입", "종료 후")] for m in r["messages"]]
    return h, rows


# ───────────────────────── 엑셀 ─────────────────────────
def rum_band_rows(r: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    """착유 반추 구간표 — 군·구간별 평균과 판정, 5개 구간에 든 일수(개체 시험은 두수)·비율."""
    rb = r.get("rum_bands")
    if not rb or not rb.get("rows"):
        return [], []
    one = len(r["arms"]) == 1
    h = ([] if one else ["군"]) + ["구간", "평균(분)", "판정"] + rb["bands"] + [f"500분 이상 비율", f"기준({rb['basis']})"]
    rows = []
    for x in rb["rows"]:
        cells = [f"{c} ({round(c / x['n'] * 100)}%)" if c else "0" for c in x["counts"]]
        rows.append(([] if one else [x["arm"]]) + [x["phase"], None if x["mean"] is None else round(x["mean"]), x["band"]]
                    + cells + [f"{round(x['ok'] / x['n'] * 100)}%", x["n"]])
    return h, rows


def build_xlsx(t: dict[str, Any], r: dict[str, Any]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.chart import LineChart, Reference
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    thin = Side(style="thin", color="BFBFBF")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wb = Workbook()
    ws = wb.active
    ws.title = "결과 요약"
    ws.sheet_view.showGridLines = False

    def table(sh, row, h, rows, fills=None, col_w=None):
        for j, v in enumerate(h, 1):
            c = sh.cell(row=row, column=j, value=v)
            c.font, c.fill, c.border = Font(name=F, size=9, bold=True, color="FFFFFF"), PatternFill("solid", fgColor=NAVY), box
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        sh.row_dimensions[row].height = 30
        for i, vals in enumerate(rows, 1):
            for j, v in enumerate(vals, 1):
                c = sh.cell(row=row + i, column=j, value=v)
                c.border, c.alignment = box, Alignment(horizontal="center", vertical="center", wrap_text=j == 1)
                c.font = Font(name=F, size=9, bold=str(v) in VCOL, color=VCOL.get(str(v), "000000"))
                if fills and fills[i - 1]:
                    c.fill = PatternFill("solid", fgColor=fills[i - 1])
        return row + len(rows) + 2

    def head(sh, row, text, size=11):
        c = sh.cell(row=row, column=1, value=text)
        c.font = Font(name=F, size=size, bold=True, color=NAVY)
        return row + 1

    ws["A1"] = f"사료·첨가제 비교시험 결과 | {t.get('name') or ''}"
    ws["A1"].font = Font(name=F, size=14, bold=True)
    row = 3
    for k, v in info_rows(t, r):
        ws.cell(row=row, column=1, value=k).font = Font(name=F, size=9, bold=True)
        c = ws.cell(row=row, column=2, value=v)
        c.font = Font(name=F, size=9)
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=10)
        row += 1
    row = head(ws, row + 1, "1. 결론 요약")
    for s in r["summary"] + [f"⚠ {w}" for w in r["warnings"]]:
        c = ws.cell(row=row, column=1, value="• " + s)
        c.font = Font(name=F, size=9.5, color="C65911" if s.startswith("⚠") else "000000")
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=11)
        row += 1
    row = head(ws, row + 1, "2. 지표 비교 (smaXtec 일평균 · 건강 메시지)")
    h, rows = metric_rows(r)
    row = table(ws, row, h, rows)
    row = head(ws, row, "3. 구간별 평균 · 최저 · 최고 (일평균 기준)")
    hr, rr = range_rows(r)
    row = table(ws, row, hr, rr, [PH_FILL.get(x[3]) for x in rr])
    hb, rb_ = rum_band_rows(r)
    if rb_:
        row = head(ws, row, "4. 착유 반추 구간 판정 (400·450·500·550분)")
        row = table(ws, row, hb, rb_)
    row = head(ws, row, "5. 방법·주의" if rb_ else "4. 방법·주의")
    for s in CAUTION:
        c = ws.cell(row=row, column=1, value="• " + s)
        c.font, c.alignment = Font(name=F, size=8, color="595959"), Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=11)
        ws.row_dimensions[row].height = 24
        row += 1
    for j, w in enumerate([20, 11, 10, 10, 10, 10, 10, 10, 10, 9, 13], 1):
        ws.column_dimensions[get_column_letter(j)].width = w

    # 보고서표(구간 평균 + 일별)
    wr = wb.create_sheet("보고서표")
    wr["A1"] = "구간 평균 — 복사해 보고서에 붙여넣기"
    wr["A1"].font = Font(name=F, size=12, bold=True)
    h, rows = phase_avg_rows(r)
    nxt = table(wr, 3, h, rows)
    wr.cell(row=nxt, column=1, value="구간별 최저·최고").font = Font(name=F, size=11, bold=True, color=NAVY)
    hr, rr = range_rows(r)
    nxt = table(wr, nxt + 1, hr, rr, [PH_FILL.get(x[3]) for x in rr])
    wr.cell(row=nxt, column=1, value="일별").font = Font(name=F, size=11, bold=True, color=NAVY)
    h2, rows2 = daily_rows(r)
    d0 = nxt + 1
    table(wr, d0, h2, rows2, [PH_FILL.get(x[1]) for x in rows2])
    for j in range(1, len(h2) + 1):
        wr.column_dimensions[get_column_letter(j)].width = 12 if j > 2 else 11
    wr.freeze_panes = wr.cell(row=d0 + 1, column=3)

    # 그래프 (일별 표 참조)
    wg = wb.create_sheet("그래프")
    keys = [k for k in METRICS if any(m["key"] == k for m in r["metrics"])]
    n = len(rows2)
    gr = 1
    for i, k in enumerate(keys):
        ch = LineChart()
        m = next(x for x in r["metrics"] if x["key"] == k)
        ch.title = f"{METRICS[k][0]} 일평균{(' (' + m['unit'] + ')') if m['unit'] else ''}"
        ch.height, ch.width = 7, 22
        for ai, a in enumerate(r["arms"]):
            col = 3 + ai * (len(keys) + 1) + i
            ch.add_data(Reference(wr, min_col=col, min_row=d0, max_row=d0 + n), titles_from_data=True)
        ch.set_categories(Reference(wr, min_col=1, min_row=d0 + 1, max_row=d0 + n))
        for ser, color in zip(ch.series, (NAVY, GRAY)):
            ser.smooth = False
            ser.graphicalProperties.line.solidFill = color
            ser.graphicalProperties.line.width = 22000
        ch.y_axis.majorGridlines = None
        ch.legend.position = "b"
        wg.add_chart(ch, f"A{gr}")
        gr += 15
    wg["M1"] = "구간: " + " · ".join(f"{k} {v[0][5:]}~{v[1][5:]}" for k, v in r["phases"].items() if v)
    wg["M1"].font = Font(name=F, size=9)

    if r["animals"]:
        wa = wb.create_sheet("개체별")
        ks = [k for k in METRICS if any(m["key"] == k for m in r["metrics"])]
        h = ["군", "개체"] + [f"{METRICS[k][0]} {x}" for k in ks for x in ("투입 전", "투입", "변화")] + ["투입 기간 건강메시지"]
        rows = [[a["arm"], a["animal"]] + [f(a[k][x]) for k in ks for x in ("pre", "trial", "delta")] + [a["msg"]] for a in r["animals"]]
        table(wa, 1, h, rows)
        for j in range(1, len(h) + 1):
            wa.column_dimensions[get_column_letter(j)].width = 11
    we = wb.create_sheet("건강 메시지")
    table(we, 1, ["시각", "군", "개체", "메시지", "구간"], [[e["t"], e["arm"], e["animal"], e["type"], e["phase"]] for e in r["events"]],
          [PH_FILL.get(e["phase"]) for e in r["events"]])
    for j, w in enumerate([17, 11, 10, 16, 10], 1):
        we.column_dimensions[get_column_letter(j)].width = w
    for sh in wb.worksheets:
        sh.page_setup.orientation = "landscape"
        sh.page_setup.paperSize = sh.PAPERSIZE_A4
        sh.sheet_properties.pageSetUpPr.fitToPage = True
        sh.page_setup.fitToWidth, sh.page_setup.fitToHeight = 1, 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ───────────────────────── PPT ─────────────────────────
def build_pptx(t: dict[str, Any], r: dict[str, Any]) -> bytes:
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.util import Emu, Pt
    rgb = RGBColor.from_string
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    W, H = prs.slide_width, prs.slide_height
    blank = prs.slide_layouts[6]
    IN = 914400

    def text(s, x, y, w, h, size=14, bold=False, color="1B2430", lines=None):
        tb = s.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
        tf = tb.text_frame
        tf.word_wrap = True
        for i, ln in enumerate(lines or [""]):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = ln
            p.font.size, p.font.bold, p.font.name = Pt(size), bold, F
            p.font.color.rgb = rgb(color)
            p.space_after = Pt(6)
        return tb

    def slide(title, sub=None):
        s = prs.slides.add_slide(blank)
        bar = s.shapes.add_shape(1, 0, 0, W, Emu(int(0.9 * IN)))
        bar.fill.solid()
        bar.fill.fore_color.rgb = rgb(NAVY)
        bar.line.fill.background()
        text(s, int(0.4 * IN), int(0.15 * IN), W - int(0.8 * IN), int(0.6 * IN), 24, True, "FFFFFF", [title])
        if sub:
            text(s, int(0.4 * IN), int(0.95 * IN), W - int(0.8 * IN), int(0.4 * IN), 12, False, "5D6B7A", [sub])
        return s

    ph = r["phases"]
    per = lambda k: "-" if not ph.get(k) else f"{ph[k][0][5:].replace('-', '/')}~{ph[k][1][5:].replace('-', '/')}"  # noqa: E731
    # 1. 표지
    s = prs.slides.add_slide(blank)
    bg = s.shapes.add_shape(1, 0, 0, W, H)
    bg.fill.solid()
    bg.fill.fore_color.rgb = rgb(NAVY)
    bg.line.fill.background()
    text(s, int(0.8 * IN), int(2.2 * IN), W - int(1.6 * IN), int(1.0 * IN), 36, True, "FFFFFF", [t.get("product") or t.get("name") or "비교시험"])
    text(s, int(0.8 * IN), int(3.3 * IN), W - int(1.6 * IN), int(1.4 * IN), 18, False, "DDEBF7",
         [f"{t.get('name') or ''} · {r['design_name']}", f"투입 {per('투입')} · smaXtec 센서 자료 기반 결과"])
    # 2. 개요
    s = slide("시험 개요")
    rows = info_rows(t, r)
    tbl = s.shapes.add_table(len(rows), 2, Emu(int(0.5 * IN)), Emu(int(1.2 * IN)), W - Emu(int(1.0 * IN)), Emu(int(0.4 * IN) * len(rows))).table
    tbl.columns[0].width = Emu(int(2.2 * IN))
    tbl.columns[1].width = W - Emu(int(3.2 * IN))
    for i, (k, v) in enumerate(rows):
        for j, val in enumerate((k, v)):
            c = tbl.cell(i, j)
            c.text = str(val)[:300]
            for p in c.text_frame.paragraphs:
                p.font.size, p.font.name, p.font.bold = Pt(12), F, j == 0
    # 3. 결론
    s = slide("결론 요약", "smaXtec 일평균·건강 메시지 · 적응 기간 제외 · 투입 전 vs 투입")
    tops = [m for m in r["metrics"]][:4]
    tw = (W - Emu(int(1.0 * IN))) // max(1, len(tops))
    for i, m in enumerate(tops):
        x = int(0.5 * IN) + i * tw
        eff = m.get("net") if m.get("net") is not None else m.get("delta")
        box = s.shapes.add_shape(1, Emu(x + int(0.05 * IN)), Emu(int(1.5 * IN)), Emu(tw - int(0.1 * IN)), Emu(int(1.5 * IN)))
        box.fill.solid()
        box.fill.fore_color.rgb = rgb("F2F6FA")
        box.line.color.rgb = rgb("D0DAE6")
        vc = VCOL.get(m["verdict"], "5D6B7A")
        text(s, x + int(0.15 * IN), int(1.55 * IN), tw - int(0.3 * IN), int(0.4 * IN), 13, True, "1F4E78", [m["name"]])
        text(s, x + int(0.15 * IN), int(1.9 * IN), tw - int(0.3 * IN), int(0.6 * IN), 26, True, vc,
             ["-" if eff is None else f"{eff:+.2f} {m['unit']}".strip()])
        text(s, x + int(0.15 * IN), int(2.5 * IN), tw - int(0.3 * IN), int(0.4 * IN), 12, True, vc,
             [m["verdict"] + ("" if m.get("p") is None else f"  p {p_txt(m['p'])}")])
    text(s, int(0.5 * IN), int(3.3 * IN), W - int(1.0 * IN), int(3.2 * IN), 15, False, "1B2430",
         ["• " + x for x in r["summary"][:6]] + ["⚠ " + w for w in r["warnings"][:2]])
    # 4. 지표별 그래프
    for m in r["metrics"]:
        k = m["key"]
        s = slide(f"{m['name']} 일평균", f"투입 전 {per('투입 전')} · 적응 {per('적응')} · 투입 {per('투입')} · 종료 후 {per('종료 후')}")
        cd = CategoryChartData()
        cd.categories = [d["date"][5:].replace("-", "/") for d in r["daily"]]
        for a in r["arms"]:
            cd.add_series(a["label"], [d[a["key"]].get(k) for d in r["daily"]])
        gf = s.shapes.add_chart(XL_CHART_TYPE.LINE, Emu(int(0.4 * IN)), Emu(int(1.4 * IN)), Emu(int(8.6 * IN)), Emu(int(5.2 * IN)), cd)
        ch = gf.chart
        ch.has_legend = len(r["arms"]) > 1
        if ch.has_legend:
            ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
        ch.value_axis.has_major_gridlines = False
        ch.value_axis.tick_labels.font.size = Pt(10)
        ch.category_axis.tick_labels.font.size = Pt(9)
        for ser, color in zip(ch.plots[0].series, (NAVY, GRAY)):
            ser.format.line.color.rgb = rgb(color)
            ser.format.line.width = Pt(2.25)
            ser.smooth = False
        vals = [d["test"].get(k) for d in r["daily"]]          # 시험군 전체 기간 최고·최저 점에 값 표시
        idx = [i for i, v in enumerate(vals) if v is not None]
        if idx:
            for i, lab in ((max(idx, key=lambda i: vals[i]), "최고"), (min(idx, key=lambda i: vals[i]), "최저")):
                dl = ch.plots[0].series[0].points[i].data_label
                dl.has_text_frame = True
                dl.text_frame.text = f"{lab} {_n(vals[i])}"
                dl.text_frame.paragraphs[0].font.size = Pt(10)
                dl.text_frame.paragraphs[0].font.bold = True
                dl.text_frame.paragraphs[0].font.color.rgb = rgb(RED if lab == "최고" else NAVY)
                from pptx.enum.chart import XL_LABEL_POSITION
                dl.position = XL_LABEL_POSITION.ABOVE if lab == "최고" else XL_LABEL_POSITION.BELOW
        lines = []
        for a in r["arms"]:
            v = m[a["key"]]
            lines += [a["label"], f"  투입 전 {_n(v['투입 전'])} → 투입 {_n(v['투입'])}" + (f" → 종료 후 {_n(v['종료 후'])}" if v["종료 후"] is not None else "")]
            st = (v.get("stats") or {}).get("투입")
            if st:
                lines.append(f"  투입 중 최고 {_n(st['max'])}({st['max_d'][5:].replace('-', '/')}) · 최저 {_n(st['min'])}({st['min_d'][5:].replace('-', '/')})")
            pk = (m.get("peak") or {}).get(a["key"])
            if pk and pk["투입"].get("mean") is not None:
                lines.append(f"  하루 중 최고(우군 시간 평균) 투입 전 {_n(pk['투입 전']['mean'])} → 투입 {_n(pk['투입']['mean'])}")
        eff = m.get("net") if m.get("net") is not None else m.get("delta")
        lines += ["", ("순효과 " if m.get("net") is not None else "변화 ") + ("-" if eff is None else f"{eff:+.2f}"),
                  f"p = {p_txt(m.get('p'))}", m["verdict"]]
        text(s, int(9.2 * IN), int(1.6 * IN), int(3.8 * IN), int(5.0 * IN), 13, False, "1B2430", lines)
    # 4-1. 착유 반추 구간
    hb, rb_ = rum_band_rows(r)
    if rb_:
        s = slide("착유 반추 구간 판정", "하루 반추 400 / 450 / 500 / 550분 기준 · " + ("개체별 구간 평균" if r["rum_bands"]["basis"] == "두수" else "일평균 일수"))
        tb = s.shapes.add_table(len(rb_) + 1, len(hb), Emu(int(0.4 * IN)), Emu(int(1.5 * IN)), W - Emu(int(0.8 * IN)),
                                Emu(int(0.45 * IN) * (len(rb_) + 1))).table
        for j, v in enumerate(hb):
            tb.cell(0, j).text = str(v)
        for i, rr in enumerate(rb_, 1):
            for j, v in enumerate(rr):
                tb.cell(i, j).text = "" if v is None else str(v)
        for c in tb.iter_cells():
            for p in c.text_frame.paragraphs:
                p.font.size, p.font.name = Pt(11), F
        text(s, int(0.5 * IN), int(1.7 * IN) + int(0.45 * IN) * (len(rb_) + 1), W - int(1.0 * IN), int(1.2 * IN), 12, False, "5D6B7A",
             ["판정: 400분 미만 위험 · 400~450 부족 · 450~500 보통 · 500~550 양호 · 550 이상 우수",
              "비율 = 구간 안 " + r["rum_bands"]["basis"] + " 중 해당 반추 구간에 든 비율"])
    # 5. 건강 메시지
    if r["messages"]:
        s = slide("건강 메시지 (100두·일당 발생 두수)", "smaXtec 건강 알림 · 같은 소·같은 날·같은 종류는 1건")
        ms = r["messages"][:6]
        cd = CategoryChartData()
        cd.categories = [m["name"] for m in ms]
        for a in r["arms"]:
            for p in ("투입 전", "투입"):
                cd.add_series(f"{a['label']} {p}" if len(r["arms"]) > 1 else p, [m[a["key"]][p] or 0 for m in ms])
        gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Emu(int(0.4 * IN)), Emu(int(1.4 * IN)), Emu(int(8.6 * IN)), Emu(int(5.2 * IN)), cd)
        ch = gf.chart
        ch.has_legend = True
        ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
        ch.value_axis.has_major_gridlines = False
        for ser, color in zip(ch.plots[0].series, ("A6A6A6", NAVY, "D9D9D9", "8EA9C8")):
            ser.format.fill.solid()
            ser.format.fill.fore_color.rgb = rgb(color)
        text(s, int(9.2 * IN), int(1.6 * IN), int(3.8 * IN), int(5.0 * IN), 13, False, "1B2430",
             [f"{m['name']}: {m['verdict']} (p={p_txt(m.get('p'))})" for m in ms])
    # 6. 방법·주의
    s = slide("방법 · 해석 시 주의")
    text(s, int(0.5 * IN), int(1.3 * IN), W - int(1.0 * IN), int(5.3 * IN), 13, False, "1B2430", ["• " + c for c in CAUTION])
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _n(v):
    return "-" if v is None else f"{v:.2f}" if abs(v) < 100 else f"{v:.0f}"
