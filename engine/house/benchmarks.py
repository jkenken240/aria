"""Real project benchmarks (optional import). Ken imports past BOQ totals (CSV or Excel, names removed).

ARIA keeps only these columns (any other column, such as a client name, is dropped and reported):
  country, building_type (bungalow / two_storey), finish (economy / standard / premium),
  floor_area, area_unit (m2 or ft2), construction_total, and optional concrete (m3 or yd3), labor_cost, direct_cost
The data is saved in <data folder>/benchmarks/benchmarks.json (never uploaded to GitHub).
With 3 or more projects for one country + building type + finish level, the ratio range used by the checks is
tuned to [lowest × 0.9, highest × 1.1] of those projects, and the check says "tuned from N imported projects".
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
from decimal import Decimal
from pathlib import Path

from ..calcs.common import ARIAError, r3, to_decimal
from ..calcs.units import convert_value, norm_unit
from ..codes.profiles import normalize_country
from ..paths import data_dir

KEEP = ("country", "building_type", "finish", "floor_area", "area_unit", "construction_total", "concrete",
        "concrete_unit", "labor_cost", "direct_cost")
MIN_PROJECTS = 3


def path() -> Path:
    d = data_dir() / "benchmarks"
    d.mkdir(parents=True, exist_ok=True)
    return d / "benchmarks.json"


def all_rows() -> list[dict]:
    p = path()
    return json.loads(p.read_text(encoding="utf-8")).get("projects", []) if p.is_file() else []


def _read_table(src: Path) -> list[dict]:
    if src.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(src, read_only=True, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        wb.close()
        if not rows:
            return []
        head = [str(h or "").strip().lower() for h in rows[0]]
        return [{head[i]: ("" if v is None else str(v)) for i, v in enumerate(r) if i < len(head)} for r in rows[1:]]
    if src.suffix.lower() == ".csv":
        text = src.read_text(encoding="utf-8-sig")
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(io.StringIO(text))]
    raise ARIAError("benchmarks must be a .csv or .xlsx file")


def import_file(src) -> dict:
    src = Path(src)
    if not src.is_file():
        raise ARIAError(f"file not found: {src}")
    raw = _read_table(src)
    if not raw:
        raise ARIAError("the file has no rows")
    dropped = sorted({k for r in raw for k in r if k and k not in KEEP})
    good, bad = [], []
    for i, r in enumerate(raw, 2):
        try:
            row = {"country": normalize_country(r.get("country")),
                   "building_type": (r.get("building_type") or "bungalow").strip().lower(),
                   "finish": (r.get("finish") or "standard").strip().lower()}
            if row["building_type"] not in ("bungalow", "two_storey"):
                raise ARIAError("building_type must be bungalow or two_storey")
            if row["finish"] not in ("economy", "standard", "premium"):
                raise ARIAError("finish must be economy, standard or premium")
            au = norm_unit(r.get("area_unit") or "m2")
            fa = float(to_decimal(r.get("floor_area"), "floor_area"))
            if fa <= 0:
                raise ARIAError("floor_area must be greater than zero")
            row["floor_area_m2"] = r3(convert_value(fa, au, "m2"))
            ct = to_decimal(r.get("construction_total"), "construction_total")
            if ct <= 0:
                raise ARIAError("construction_total must be greater than zero")
            row["construction_total"] = str(ct)
            if r.get("concrete"):
                cu = norm_unit(r.get("concrete_unit") or "m3")
                row["concrete_m3"] = r3(convert_value(float(to_decimal(r["concrete"], "concrete")), cu, "m3"))
            for k in ("labor_cost", "direct_cost"):
                if r.get(k):
                    row[k] = str(to_decimal(r[k], k))
            good.append(row)
        except ARIAError as e:
            bad.append(f"row {i}: {e}")
    if not good:
        raise ARIAError("no usable rows; " + "; ".join(bad[:5]))
    rows = all_rows() + [dict(x, imported=dt.datetime.now().isoformat(timespec="seconds"), source=src.name) for x in good]
    path().write_text(json.dumps({"projects": rows}, indent=2), encoding="utf-8")
    return {"imported": len(good), "rejected": bad, "dropped_columns": dropped, "total_projects": len(rows)}


def clear() -> int:
    n = len(all_rows())
    path().write_text(json.dumps({"projects": []}), encoding="utf-8")
    return n


def tuned_ranges(pb: dict, building_type: str, finish: str) -> tuple[dict, str]:
    """Copy of the playbook ratio ranges, tuned by imported projects when there are enough of them."""
    import copy
    rr = copy.deepcopy(pb.get("ratios", {}))
    rows = [r for r in all_rows() if r["country"] == pb["country"] and r["building_type"] == building_type
            and r["finish"] == finish]
    if len(rows) < MIN_PROJECTS:
        return rr, ""
    to_native = 1.0 if pb["units"] == "metric" else convert_value(1, "ft2", "m2")  # money per m2 -> per ft2
    cpa = [float(Decimal(r["construction_total"]) / Decimal(str(r["floor_area_m2"]))) * to_native for r in rows]
    rr.setdefault("cost_per_floor_area", {})[finish] = [round(min(cpa) * 0.9, 2), round(max(cpa) * 1.1, 2)]
    conc = [r["concrete_m3"] / r["floor_area_m2"] for r in rows if r.get("concrete_m3")]
    if len(conc) >= MIN_PROJECTS and pb["units"] == "metric":
        rr["concrete_per_floor_area"] = [r3(min(conc) * 0.9), r3(max(conc) * 1.1)]
    ls = [float(Decimal(r["labor_cost"]) / Decimal(r["direct_cost"]) * 100) for r in rows
          if r.get("labor_cost") and r.get("direct_cost")]
    if len(ls) >= MIN_PROJECTS:
        rr["labor_share_pct"] = [r3(min(ls) * 0.9), r3(max(ls) * 1.1)]
    return rr, f"tuned from {len(rows)} imported projects"


__all__ = ["import_file", "all_rows", "clear", "tuned_ranges", "MIN_PROJECTS"]
