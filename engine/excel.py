"""Excel report: Summary, Inputs, Calculations, Estimate, Notes & Disclaimer."""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .calcs.common import DISCLAIMER, ROUNDING_TEXT
from .paths import reports_dir

SHEETS = ["Summary", "Inputs", "Calculations", "Estimate", "Notes & Disclaimer"]
HEAD = PatternFill("solid", fgColor="1F3A5F")
HFONT = Font(bold=True, color="FFFFFF")
WARN = PatternFill("solid", fgColor="FFF4CE")
THIN = Side(style="thin", color="BBBBBB")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def _header(ws, row, cols):
    for i, c in enumerate(cols, 1):
        cell = ws.cell(row=row, column=i, value=c)
        cell.fill, cell.font, cell.border = HEAD, HFONT, BOX


def _widths(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _disclaimer(ws, row=1, span=6):
    c = ws.cell(row=row, column=1, value="⚠ " + DISCLAIMER)
    c.font = Font(bold=True, color="9C5700")
    c.fill = WARN
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=span)


def safe_name(name: str) -> str:
    return re.sub(r"[^\w\- ]+", "", name).strip().replace(" ", "_") or "ARIA_report"


def export_report(project: dict, results: list[dict], estimate: dict | None, path: Path | None = None,
                  brain: str = "") -> Path:
    """Write the workbook. `results` are engine results, `estimate` a cost_estimate result (optional)."""
    name = project.get("name") or "ARIA project"
    stamp = dt.datetime.now()
    path = Path(path) if path else reports_dir() / f"{safe_name(name)}_{stamp:%Y%m%d_%H%M%S}.xlsx"
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()

    # -------------------------------------------------- Summary
    ws = wb.active
    ws.title = "Summary"
    _disclaimer(ws, 1, 4)
    ws["A3"] = "ARIA — Quantity takeoff and cost estimate"
    ws["A3"].font = Font(bold=True, size=14)
    info = [("Project", name), ("Country", project.get("country", "")), ("Units", project.get("units", "")),
            ("Date", stamp.strftime("%Y-%m-%d %H:%M")), ("Prepared with", f"ARIA Stage 1{(' — brain: ' + brain) if brain else ''}"),
            ("Prices", "SAMPLE — not market rates (unless edited by the user)")]
    for i, (k, v) in enumerate(info, 5):
        ws.cell(row=i, column=1, value=k).font = Font(bold=True)
        ws.cell(row=i, column=2, value=v)
    r = 5 + len(info) + 1
    _header(ws, r, ["Calculation", "Result", "Value", "Unit"])
    r += 1
    for res in results:
        first = True
        for o in res.get("outputs", []):
            ws.cell(row=r, column=1, value=res.get("title") if first else "")
            ws.cell(row=r, column=2, value=o["name"])
            ws.cell(row=r, column=3, value=o["value"])
            ws.cell(row=r, column=4, value=o["unit"])
            first = False
            r += 1
    if estimate:
        v = estimate["values"]
        r += 1
        ws.cell(row=r, column=1, value="Estimate total").font = Font(bold=True)
        ws.cell(row=r, column=3, value=v["total"]).number_format = "#,##0.00"
        ws.cell(row=r, column=4, value=v["currency"])
    _widths(ws, [34, 30, 16, 10])

    # -------------------------------------------------- Inputs
    ws = wb.create_sheet("Inputs")
    _disclaimer(ws, 1, 4)
    _header(ws, 3, ["Calculation", "Input", "Value", "Unit"])
    r = 4
    for res in results + ([estimate] if estimate else []):
        for i, inp in enumerate(res.get("inputs", [])):
            ws.cell(row=r, column=1, value=res.get("title") if i == 0 else "")
            ws.cell(row=r, column=2, value=inp["name"])
            ws.cell(row=r, column=3, value=inp["value"])
            ws.cell(row=r, column=4, value=inp["unit"])
            r += 1
        for c in res.get("conversions", []):
            ws.cell(row=r, column=2, value="conversion")
            ws.cell(row=r, column=3, value=c)
            r += 1
    _widths(ws, [34, 26, 40, 10])

    # -------------------------------------------------- Calculations
    ws = wb.create_sheet("Calculations")
    _disclaimer(ws, 1, 3)
    r = 3
    for res in results + ([estimate] if estimate else []):
        ws.cell(row=r, column=1, value=res.get("title")).font = Font(bold=True, size=12)
        r += 1
        ws.cell(row=r, column=1, value="Formula").font = Font(bold=True)
        ws.cell(row=r, column=2, value=res.get("formula"))
        r += 1
        for s in res.get("steps", []):
            ws.cell(row=r, column=1, value="Step")
            ws.cell(row=r, column=2, value=s)
            r += 1
        for c in res.get("conversions", []):
            ws.cell(row=r, column=1, value="Conversion")
            ws.cell(row=r, column=2, value=c)
            r += 1
        for o in res.get("outputs", []):
            ws.cell(row=r, column=1, value="Result")
            ws.cell(row=r, column=2, value=f"{o['name']} = {o['value']} {o['unit']}".strip())
            r += 1
        ws.cell(row=r, column=1, value="Rounding")
        ws.cell(row=r, column=2, value=res.get("rounding", ROUNDING_TEXT))
        r += 1
        for n in res.get("notes", []):
            ws.cell(row=r, column=1, value="Note")
            ws.cell(row=r, column=2, value=n)
            r += 1
        r += 1
    for row in ws.iter_rows(min_row=3):
        row[1].alignment = Alignment(wrap_text=True, vertical="top")
    _widths(ws, [14, 120])

    # -------------------------------------------------- Estimate (live Excel formulas)
    ws = wb.create_sheet("Estimate")
    _disclaimer(ws, 1, 9)
    if not estimate:
        ws["A3"] = "No estimate in this report."
    else:
        v = estimate["values"]
        ws["A3"] = f"Cost estimate — {v['country']} — currency {v['currency']}"
        ws["A3"].font = Font(bold=True, size=12)
        ws["A4"] = "Prices are SAMPLE values — not market rates — unless edited by the user."
        ws["A4"].font = Font(italic=True, color="9C5700")
        _header(ws, 6, ["Item", "Code", "Qty", "Unit", "Unit price", "Amount", "Excel formula", "ARIA engine amount", "Unit conversion"])
        r = 7
        first = r
        for ln in v["lines"]:
            ws.cell(row=r, column=1, value=ln["desc"])
            ws.cell(row=r, column=2, value=ln.get("price_code", ""))
            ws.cell(row=r, column=3, value=ln["qty"]).number_format = "#,##0.000"
            ws.cell(row=r, column=4, value=ln["unit"])
            ws.cell(row=r, column=5, value=ln["unit_price"]).number_format = "#,##0.00"
            f = f"=ROUND(C{r}*E{r},2)"
            ws.cell(row=r, column=6, value=f).number_format = "#,##0.00"
            ws.cell(row=r, column=7, value=f[1:])
            ws.cell(row=r, column=8, value=ln["amount"]).number_format = "#,##0.00"
            ws.cell(row=r, column=9, value=ln.get("conversion", ""))
            r += 1
        last = r - 1
        rows = [
            ("Direct cost", f"=SUM(F{first}:F{last})", v["direct_cost"]),
            (f"Contingency {v['contingency_pct']:g}%", f"=ROUND(F{r}*{v['contingency_pct']:g}/100,2)", v["contingency"]),
            ("Subtotal", f"=F{r}+F{r + 1}", v["subtotal"]),
            (f"{v['tax_name']} {v['tax_pct']:g}%", f"=ROUND(F{r + 2}*{v['tax_pct']:g}/100,2)", v["tax"]),
            ("TOTAL", f"=F{r + 2}+F{r + 3}", v["total"]),
        ]
        for i, (label, f, eng) in enumerate(rows):
            rr = r + i
            ws.cell(row=rr, column=1, value=label).font = Font(bold=True)
            c = ws.cell(row=rr, column=6, value=f)
            c.number_format = "#,##0.00"
            c.font = Font(bold=label == "TOTAL")
            ws.cell(row=rr, column=7, value=f[1:])
            ws.cell(row=rr, column=8, value=eng).number_format = "#,##0.00"
        ws.cell(row=r + 6, column=1, value="Column F uses live Excel formulas. Column H is ARIA's engine result "
                "(Python, decimal, ROUND_HALF_UP). They should match.").font = Font(italic=True)
    _widths(ws, [34, 9, 12, 7, 12, 14, 26, 18, 34])

    # -------------------------------------------------- Notes & Disclaimer
    ws = wb.create_sheet("Notes & Disclaimer")
    lines = [("DISCLAIMER", DISCLAIMER), ("Rounding", ROUNDING_TEXT),
             ("Money", "Money uses exact decimal arithmetic. Each line is rounded to 2 decimals, then summed."),
             ("Prices", "All sample prices are fictional: SAMPLE — not market rates."),
             ("Tax", "Tax rates are sample defaults per country and must be confirmed for the project."),
             ("Units", "Metric by default; imperial supported. Every unit conversion is shown in the Inputs and Calculations sheets.")]
    notes = {n for res in results + ([estimate] if estimate else []) for n in res.get("notes", [])}
    lines += [("Note", n) for n in sorted(notes)]
    for i, (k, t) in enumerate(lines, 1):
        ws.cell(row=i, column=1, value=k).font = Font(bold=True, color="9C5700" if k == "DISCLAIMER" else "000000")
        c = ws.cell(row=i, column=2, value=t)
        c.alignment = Alignment(wrap_text=True)
    ws["B1"].fill = WARN
    _widths(ws, [16, 110])

    wb.save(path)
    return path
