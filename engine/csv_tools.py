"""CSV input: cross-sections (for earthworks) and item lists (for estimates)."""
from __future__ import annotations

import csv
import io
import re

from .calcs.common import ARIAError, to_decimal


def _rows(text: str) -> list[dict]:
    if not text or not text.strip():
        raise ARIAError("the CSV file is empty")
    rd = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if not rd.fieldnames:
        raise ARIAError("the CSV file has no header row")
    rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in rd]
    rows = [r for r in rows if any(r.values())]
    if not rows:
        raise ARIAError("the CSV file has no data rows")
    return rows


def _station_value(s: str) -> float:
    """Accept 20, 20.5 or chainage '0+020'."""
    m = re.fullmatch(r"(\d+)\+(\d+(?:\.\d+)?)", s)
    if m:
        return float(m.group(1)) * 1000 + float(m.group(2))
    return float(to_decimal(s, "station"))


def parse_cross_sections(text: str) -> dict:
    """Return input for earthworks_average_end_area.

    Columns: station_m (or station_ft, or station '0+020'), cut_area_m2 / cut_area_ft2, fill_area_m2 / fill_area_ft2.
    """
    rows = _rows(text)
    cols = set(rows[0])
    if "station_m" in cols:
        sk, su = "station_m", "m"
    elif "station_ft" in cols:
        sk, su = "station_ft", "ft"
    elif "station" in cols:
        sk, su = "station", "m"
    else:
        raise ARIAError("CSV needs a station column: station_m, station_ft or station (0+020)")
    au = "ft2" if any(c.endswith("_ft2") for c in cols) else "m2"
    ck, fk = f"cut_area_{au}", f"fill_area_{au}"
    if ck not in cols and fk not in cols:
        raise ARIAError(f"CSV needs {ck} and/or {fk} columns")
    out = {"stations": [], "station_unit": su, "area_unit": au, "labels": [], "notes": []}
    if sk == "station":
        out["notes"].append("CSV column 'station' has no unit; stations taken as metres (chainage 0+020 = 20 m).")
    if ck in cols:
        out["cut_areas"] = []
    if fk in cols:
        out["fill_areas"] = []
    for i, r in enumerate(rows, start=2):
        try:
            out["stations"].append(_station_value(r[sk]))
            for key, arr in ((ck, "cut_areas"), (fk, "fill_areas")):
                if key in cols:
                    if not r[key]:
                        out["notes"].append(f"CSV row {i}: {key} is blank; taken as 0.")
                    out[arr].append(float(to_decimal(r[key] or "0", key)))
        except ARIAError as e:
            raise ARIAError(f"CSV row {i}: {e}")
        out["labels"].append(r.get("station", ""))
    return out


def parse_items(text: str) -> list[dict]:
    """Item list for cost_estimate. Columns: desc (or description), qty, unit, unit_price (optional), item_code (optional)."""
    rows = _rows(text)
    cols = set(rows[0])
    dk = "desc" if "desc" in cols else "description" if "description" in cols else None
    if not dk or "qty" not in cols or "unit" not in cols:
        raise ARIAError("item CSV needs columns: desc (or description), qty, unit; optional unit_price, item_code")
    items = []
    for i, r in enumerate(rows, start=2):
        try:
            it = {"desc": r[dk], "qty": float(to_decimal(r["qty"], "qty")), "unit": r["unit"]}
            if r.get("unit_price"):
                it["unit_price"] = str(to_decimal(r["unit_price"], "unit_price"))
            if r.get("item_code"):
                it["price_code"] = r["item_code"].upper()
        except ARIAError as e:
            raise ARIAError(f"CSV row {i}: {e}")
        items.append(it)
    return items
