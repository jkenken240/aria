"""House estimate Excel workbook (BOQ). An engineer must be able to check every number.

Sheets: Summary, Assumptions, Quantities, Materials, BOQ, Markups, Labor & Schedule, Ratio Checks, Code Checks,
Notes & Disclaimer. BOQ and Markups use live Excel formulas; the engine result is shown next to each formula.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .calcs.common import DISCLAIMER
from .excel import BOX, HEAD, HFONT, WARN, safe_name
from .paths import reports_dir

SHEETS = ["Summary", "Assumptions", "Quantities", "Materials", "BOQ", "Markups", "Labor & Schedule",
          "Ratio Checks", "Code Checks", "Notes & Disclaimer"]
RED = PatternFill("solid", fgColor="F8D7DA")
GREEN = PatternFill("solid", fgColor="D4EDDA")
MONEY = "#,##0.00"
QTY = "#,##0.000"


def _hdr(ws, row, cols):
    for i, c in enumerate(cols, 1):
        cell = ws.cell(row=row, column=i, value=c)
        cell.fill, cell.font, cell.border = HEAD, HFONT, BOX


def _w(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _disc(ws, span):
    c = ws.cell(row=1, column=1, value="⚠ " + DISCLAIMER)
    c.font, c.fill = Font(bold=True, color="9C5700"), WARN
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=span)


def _wrap(ws, col, start=3):
    for row in ws.iter_rows(min_row=start):
        if len(row) >= col:
            row[col - 1].alignment = Alignment(wrap_text=True, vertical="top")


def export_house(res: dict, name: str = "", path: Path | None = None) -> Path:
    stamp = dt.datetime.now()
    name = name or f"House estimate {res['country']}"
    path = Path(path) if path else reports_dir() / f"{safe_name(name)}_{stamp:%Y%m%d_%H%M%S}.xlsx"
    path.parent.mkdir(parents=True, exist_ok=True)
    v, cur = res["values"], res["currency"]
    wb = Workbook()

    # ---------------------------------------------------------------- Summary
    ws = wb.active
    ws.title = "Summary"
    _disc(ws, 4)
    ws["A3"] = res["title"]
    ws["A3"].font = Font(bold=True, size=14)
    r = 5
    if res["experience"].get("warning"):
        c = ws.cell(row=r, column=1, value="⚠ " + res["experience"]["warning"])
        c.font, c.fill = Font(bold=True, color="9C0006"), RED
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
        r += 2
    fa_key = "floor_area_m2" if res["units"] == "metric" else "floor_area_ft2"
    au = "m2" if res["units"] == "metric" else "ft2"
    info = [("Project", name), ("Country", res["country"]), ("Currency", cur), ("Units", res["units"]),
            ("Date", stamp.strftime("%Y-%m-%d %H:%M")), ("Construction system", res["system"]["name"]),
            ("Finish level", f"{res['finish']['label']}: " + "; ".join(res["finish"]["includes"])),
            ("Furnished", res["furnished"]["text"]), (res["experience"]["text"], ""),
            ("Floor area", f"{v[fa_key]:,.3f} {au}"),
            ("Prices", "SAMPLE — not market rates (all-in: materials + labor)"),
            ("Assumptions", "TYPICAL — confirm with your engineer")]
    for k, val in info:
        ws.cell(row=r, column=1, value=k).font = Font(bold=True)
        ws.cell(row=r, column=2, value=val)
        r += 1
    r += 1
    _hdr(ws, r, ["Total", "Amount", "Currency", "Note"])
    r += 1
    rows = [("Direct cost (materials + labor)", v["direct_cost"], ""),
            ("  of which materials", v["materials_total"], "amount − labor"),
            ("  of which labor", v["labor_total"], f"{res['labor']['share_pct']}% of direct cost"),
            ("General requirements", v["general_requirements"], f"{res['markups']['rates']['general_requirements_pct']}%"),
            ("Overhead and profit", v["overhead_profit"], f"{res['markups']['rates']['overhead_profit_pct']}%"),
            ("Contingency", v["contingency"], f"{res['markups']['rates']['contingency_pct']}%"),
            (res["markups"]["tax_name"], v["vat"], f"{res['markups']['rates']['tax_pct']}%"),
            ("CONSTRUCTION TOTAL", v["construction_total"], ""),
            ("Furniture (final price, tax included)", v["furniture"], res["furniture"]["how"]),
            ("Permits and professional fees (final prices, tax included)", v["fees_total"], ""),
            ("PROJECT TOTAL", v["project_total"], "construction + furniture + fees")]
    for k, amt, note in rows:
        ws.cell(row=r, column=1, value=k).font = Font(bold=k.isupper())
        c = ws.cell(row=r, column=2, value=amt)
        c.number_format, c.font = MONEY, Font(bold=k.isupper())
        ws.cell(row=r, column=3, value=cur)
        ws.cell(row=r, column=4, value=note)
        r += 1
    cpa = [x for x in res["ratios"] if x["id"] == "cost_per_floor_area"]
    if cpa:
        ws.cell(row=r, column=1, value=f"Cost per floor area ({cur}/{au})")
        ws.cell(row=r, column=2, value=cpa[0]["value"]).number_format = MONEY
        ws.cell(row=r, column=4, value=f"typical {cpa[0]['range'][0]:,.0f}–{cpa[0]['range'][1]:,.0f}")
        r += 1
    sc = res["schedule"]
    ws.cell(row=r, column=1, value="Construction time")
    ws.cell(row=r, column=2, value=f"{sc['working_days']} working days ≈ {sc['calendar_days']} calendar days ({sc['weeks']} weeks)")
    r += 2
    if res["warnings"]:
        ws.cell(row=r, column=1, value="Warnings").font = Font(bold=True, color="9C0006")
        r += 1
        for w in res["warnings"]:
            ws.cell(row=r, column=1, value="⚠ " + w).fill = WARN
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
            r += 1
    for t in [x["text"] for x in res["lessons_applied"]]:
        ws.cell(row=r, column=1, value=t)
        r += 1
    r += 1
    ws.cell(row=r, column=1, value="Scope (order of work)").font = Font(bold=True)
    r += 1
    for s in res["scope"]:
        ws.cell(row=r, column=1, value=s["name"]).font = Font(bold=True)
        ws.cell(row=r, column=2, value="; ".join(s["items"]))
        r += 1
    _w(ws, [52, 30, 10, 60])
    _wrap(ws, 2, 5)

    # ---------------------------------------------------------------- Assumptions
    ws = wb.create_sheet("Assumptions")
    _disc(ws, 6)
    ws["A2"] = "Every value marked TYPICAL is an assumption — confirm with your engineer. Member sizes are not designed."
    ws["A2"].font = Font(italic=True, color="9C5700")
    _hdr(ws, 3, ["Group", "Assumption", "Value", "Unit", "Source", "Note"])
    r = 4
    for e in res.get("entries") or []:
        val = e["value"]
        if isinstance(val, list):
            val = " × ".join(str(x) for x in val)
        ws.cell(row=r, column=1, value=e["group"])
        ws.cell(row=r, column=2, value=e["label"])
        ws.cell(row=r, column=3, value=val)
        ws.cell(row=r, column=4, value=e["unit"])
        src = {"typical": "TYPICAL — confirm with your engineer", "given": "given by user",
               "edited": "edited by user", "lesson": "lesson"}.get(e["source"], e["source"])
        c = ws.cell(row=r, column=5, value=src)
        if e["source"] == "typical":
            c.fill = WARN
        ws.cell(row=r, column=6, value=e.get("note", ""))
        r += 1
    if not res.get("entries"):
        ws.cell(row=4, column=1, value="Assumptions were given in full (golden-test style input); see the Quantities sheet.")
    for c in res["conversions"]:
        ws.cell(row=r, column=1, value="Unit conversion")
        ws.cell(row=r, column=2, value=c)
        r += 1
    for d in res["defaults_used"]:
        ws.cell(row=r, column=1, value="Default used")
        ws.cell(row=r, column=2, value=d)
        r += 1
    _w(ws, [30, 46, 14, 10, 34, 60])

    # ---------------------------------------------------------------- Quantities
    ws = wb.create_sheet("Quantities")
    _disc(ws, 5)
    _hdr(ws, 3, ["Group", "Quantity", "Value", "Unit", "Formula (inputs)"])
    r = 4
    for it in res["quantities"]:
        ws.cell(row=r, column=1, value=it["group"])
        ws.cell(row=r, column=2, value=it["name"])
        c = ws.cell(row=r, column=3, value=it["value"])
        c.number_format = "#,##0" if it["unit"] == "pcs" else QTY
        ws.cell(row=r, column=4, value=it["unit"])
        ws.cell(row=r, column=5, value=it["formula"])
        r += 1
    ws.cell(row=r + 1, column=1, value=res["rounding"]).font = Font(italic=True)
    _w(ws, [16, 46, 14, 10, 90])

    # ---------------------------------------------------------------- Materials
    ws = wb.create_sheet("Materials")
    _disc(ws, 5)
    ws["A2"] = "Material quantities from typical estimating factors (editable in the playbook) — TYPICAL."
    _hdr(ws, 3, ["Material", "Quantity", "Unit", "Formula", "Note"])
    r = 4
    for m in res["materials"]:
        ws.cell(row=r, column=1, value=m["name"])
        ws.cell(row=r, column=2, value=m["value"]).number_format = "#,##0" if isinstance(m["value"], int) else QTY
        ws.cell(row=r, column=3, value=m["unit"])
        ws.cell(row=r, column=4, value=m["formula"])
        ws.cell(row=r, column=5, value=m["tag"])
        r += 1
    _w(ws, [46, 14, 8, 60, 16])

    # ---------------------------------------------------------------- BOQ
    ws = wb.create_sheet("BOQ")
    _disc(ws, 13)
    ws["A2"] = f"Bill of Quantities — {cur} — SAMPLE prices, not market rates. Amount = ROUND(Qty × Unit price, 2)."
    ws["A2"].font = Font(italic=True, color="9C5700")
    _hdr(ws, 3, ["Phase", "Code", "Item", "Trade", "Qty", "Unit", "Unit price", "Amount (Excel)", "ARIA amount",
                 "Labor", "Materials (Excel)", "Crew-days", "Quantity / labor basis"])
    r = 4
    first = r
    for ln in res["boq"]:
        ws.cell(row=r, column=1, value=ln["phase"])
        ws.cell(row=r, column=2, value=ln["code"])
        ws.cell(row=r, column=3, value=ln["desc"])
        ws.cell(row=r, column=4, value=ln["trade"])
        ws.cell(row=r, column=5, value=ln["qty"]).number_format = QTY
        ws.cell(row=r, column=6, value=ln["unit"])
        ws.cell(row=r, column=7, value=ln["unit_price"]).number_format = MONEY
        ws.cell(row=r, column=8, value=f"=ROUND(E{r}*G{r},2)").number_format = MONEY
        ws.cell(row=r, column=9, value=ln["amount"]).number_format = MONEY
        ws.cell(row=r, column=10, value=ln["labor_amount"]).number_format = MONEY
        ws.cell(row=r, column=11, value=f"=H{r}-J{r}").number_format = MONEY
        lab = ln.get("labor")
        ws.cell(row=r, column=12, value=lab["crew_days"] if lab else None).number_format = QTY
        basis = ln["qty_formula"] + (f"; converted {ln['conversion']}" if ln["conversion"] else "")
        if lab:
            basis += f"; labor: {lab['formula']} × crew {', '.join(f'{n} {t}' for t, n in lab['crew'].items())}"
        ws.cell(row=r, column=13, value=basis)
        r += 1
    last = r - 1
    ws.cell(row=r, column=3, value="DIRECT COST").font = Font(bold=True)
    ws.cell(row=r, column=8, value=f"=SUM(H{first}:H{last})").number_format = MONEY
    ws.cell(row=r, column=9, value=v["direct_cost"]).number_format = MONEY
    ws.cell(row=r, column=10, value=f"=SUM(J{first}:J{last})").number_format = MONEY
    ws.cell(row=r, column=11, value=f"=SUM(K{first}:K{last})").number_format = MONEY
    boq_total_row = r
    ws.cell(row=r + 2, column=1, value="Column H uses live Excel formulas; column I is ARIA's engine result "
            "(Python, decimal, ROUND_HALF_UP). They should match.").font = Font(italic=True)
    _w(ws, [12, 16, 48, 13, 12, 7, 12, 15, 15, 13, 15, 10, 80])

    # ---------------------------------------------------------------- Markups
    ws = wb.create_sheet("Markups")
    _disc(ws, 5)
    mk = res["markups"]["rates"]
    _hdr(ws, 3, ["Line", "Rate %", "Amount (Excel)", "ARIA amount", "Excel formula"])
    lines = [("Direct cost", None, f"=BOQ!H{boq_total_row}", v["direct_cost"]),
             ("General requirements", mk["general_requirements_pct"], "=ROUND(C4*B5/100,2)", v["general_requirements"]),
             ("Subtotal", None, "=C4+C5", v["subtotal_after_gr"]),
             ("Overhead and profit", mk["overhead_profit_pct"], "=ROUND(C6*B7/100,2)", v["overhead_profit"]),
             ("Subtotal", None, "=C6+C7", v["subtotal_after_ohp"]),
             ("Contingency", mk["contingency_pct"], "=ROUND(C8*B9/100,2)", v["contingency"]),
             ("Subtotal before tax", None, "=C8+C9", v["subtotal_before_vat"]),
             (res["markups"]["tax_name"], mk["tax_pct"], "=ROUND(C10*B11/100,2)", v["vat"]),
             ("CONSTRUCTION TOTAL", None, "=C10+C11", v["construction_total"])]
    r = 4
    for label, rate, f, eng in lines:
        ws.cell(row=r, column=1, value=label).font = Font(bold=label.isupper())
        ws.cell(row=r, column=2, value=rate)
        ws.cell(row=r, column=3, value=f).number_format = MONEY
        ws.cell(row=r, column=4, value=eng).number_format = MONEY
        ws.cell(row=r, column=5, value=f[1:])
        r += 1
    r += 1
    ws.cell(row=r, column=1, value="Below the construction total (final prices, tax included, no markups)").font = Font(bold=True)
    r += 1
    fee_rows = []
    for fe in res["fees"]:
        ws.cell(row=r, column=1, value=fe["label"])
        ws.cell(row=r, column=2, value=fe["pct"])
        ws.cell(row=r, column=3, value=f"=ROUND(C12*B{r}/100,2)" if fe["pct"] is not None else fe["amount"]).number_format = MONEY
        ws.cell(row=r, column=4, value=fe["amount"]).number_format = MONEY
        ws.cell(row=r, column=5, value=fe["how"])
        fee_rows.append(r)
        r += 1
    ws.cell(row=r, column=1, value="Furniture")
    ws.cell(row=r, column=3, value=v["furniture"]).number_format = MONEY
    ws.cell(row=r, column=4, value=v["furniture"]).number_format = MONEY
    ws.cell(row=r, column=5, value=res["furniture"]["how"])
    furn_row = r
    r += 1
    ws.cell(row=r, column=1, value="PROJECT TOTAL").font = Font(bold=True)
    ws.cell(row=r, column=3, value="=C12+" + "+".join(f"C{x}" for x in fee_rows + [furn_row])).number_format = MONEY
    ws.cell(row=r, column=4, value=v["project_total"]).number_format = MONEY
    ws.cell(row=r + 2, column=1, value="Markups are applied in this order, each rounded to 2 decimals: general requirements, "
            "overhead and profit, contingency, tax.").font = Font(italic=True)
    _w(ws, [58, 9, 18, 18, 60])

    # ---------------------------------------------------------------- Labor & Schedule
    ws = wb.create_sheet("Labor & Schedule")
    _disc(ws, 6)
    lab = res["labor"]
    ws["A3"] = f"Labor rates ({lab['rate_basis']}, SAMPLE — not market rates); daily cost per person:"
    ws["A3"].font = Font(bold=True)
    r = 4
    for t, rate in lab["daily_rates"].items():
        ws.cell(row=r, column=1, value=t.replace("_", " "))
        ws.cell(row=r, column=2, value=rate).number_format = MONEY
        ws.cell(row=r, column=3, value=f"{cur} per {lab['hours_per_day']}-hour day")
        r += 1
    r += 1
    _hdr(ws, r, ["Phase", "Crew-days", "Crews", "Working days", "How"])
    r += 1
    for p in sc["phases"]:
        ws.cell(row=r, column=1, value=p["name"])
        ws.cell(row=r, column=2, value=p["crew_days"])
        ws.cell(row=r, column=3, value=p["crews"])
        ws.cell(row=r, column=4, value=p["working_days"])
        ws.cell(row=r, column=5, value=p["how"])
        r += 1
    ws.cell(row=r, column=1, value="Total").font = Font(bold=True)
    ws.cell(row=r, column=4, value=sc["working_days"]).font = Font(bold=True)
    ws.cell(row=r, column=5, value=f"≈ {sc['calendar_days']} calendar days ({sc['weeks']} weeks)")
    r += 1
    ws.cell(row=r, column=1, value=sc["note"])
    r += 2
    _hdr(ws, r, ["Trade", "Person-days", "", "", ""])
    r += 1
    for t, d in sc["trade_days"].items():
        ws.cell(row=r, column=1, value=t.replace("_", " "))
        ws.cell(row=r, column=2, value=d).number_format = QTY
        r += 1
    _w(ws, [40, 14, 18, 14, 60])

    # ---------------------------------------------------------------- Ratio Checks
    ws = wb.create_sheet("Ratio Checks")
    _disc(ws, 6)
    _hdr(ws, 3, ["Check", "Value", "Unit", "Typical range", "Status", "Reason"])
    r = 4
    for x in res["ratios"] + [dict(s, value="", unit="", range=["", ""]) for s in res["scope_checks"]]:
        ws.cell(row=r, column=1, value=x["label"])
        ws.cell(row=r, column=2, value=x["value"])
        ws.cell(row=r, column=3, value=x["unit"])
        rng = x["range"]
        ws.cell(row=r, column=4, value=f"{rng[0]:,} – {rng[1]:,}" if rng[0] != "" else "")
        c = ws.cell(row=r, column=5, value="OK" if x["status"] == "ok" else "WARNING")
        c.fill = GREEN if x["status"] == "ok" else RED
        ws.cell(row=r, column=6, value=" ".join(t for t in (x.get("reason", ""), x.get("note", ""), x.get("tuned", "")) if t))
        r += 1
    _w(ws, [52, 14, 12, 22, 12, 90])
    _wrap(ws, 6, 4)

    # ---------------------------------------------------------------- Code Checks
    ws = wb.create_sheet("Code Checks")
    _disc(ws, 6)
    _hdr(ws, 3, ["Check", "Required", "This house", "Status", "Citation (from ARIA's library)", "Message"])
    r = 4
    for c0 in res["code_checks"]:
        ws.cell(row=r, column=1, value=c0["label"])
        ws.cell(row=r, column=2, value=c0["required"])
        ws.cell(row=r, column=3, value=c0["actual"])
        c = ws.cell(row=r, column=4, value=c0["status"])
        c.fill = {"PASS": GREEN, "FAIL": RED}.get(c0["status"], WARN)
        ws.cell(row=r, column=5, value=c0["citation"])
        ws.cell(row=r, column=6, value=c0["message"])
        r += 1
    ws.cell(row=r + 1, column=1, value=res["code_note"]).font = Font(bold=True, color="9C0006")
    ws.cell(row=r + 2, column=1, value="ARIA checks code rules only from documents in its library and cites them. "
            "A rule that is not in the library is NOT CHECKED.").font = Font(italic=True)
    _w(ws, [52, 30, 22, 14, 70, 50])

    # ---------------------------------------------------------------- Notes & Disclaimer
    ws = wb.create_sheet("Notes & Disclaimer")
    notes = [("DISCLAIMER", DISCLAIMER), ("Assumptions", "TYPICAL — confirm with your engineer."),
             ("Structure", res["code_note"]), ("Prices", "All prices are fictional: SAMPLE — not market rates."),
             ("Rounding", res["rounding"]), ("Formula", res["formula"]),
             ("Labor", "Labor = crew-days × crew daily cost; crew-days = quantity ÷ productivity (TYPICAL rates). "
                       "Materials = amount − labor.")]
    notes += [("Risk", x) for x in res["risks"]] + [("Note", n) for n in res["notes"]]
    for i, (k, t) in enumerate(notes, 1):
        ws.cell(row=i, column=1, value=k).font = Font(bold=True, color="9C5700" if k == "DISCLAIMER" else "000000")
        ws.cell(row=i, column=2, value=t).alignment = Alignment(wrap_text=True)
    ws["B1"].fill = WARN
    _w(ws, [16, 120])
    wb.save(path)
    return path


__all__ = ["export_house", "SHEETS"]
