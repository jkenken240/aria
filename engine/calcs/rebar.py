"""Rebar weight.

Metric: unit weight = d² / 162 kg/m (d in mm).
Imperial (US/CA): ASTM A615 standard bar sizes #3–#11, lb/ft.
Canadian metric bars (10M–35M): CSA G30.18 nominal mass, kg/m.
"""
from __future__ import annotations

from .common import ARIAError, Result, find_dim, fmt, norm_system, number, r3, to_decimal
from .units import convert_value
from .units import FT, LB

IMPERIAL_BARS = {  # bar size: (nominal diameter in, weight lb/ft)
    "#3": (0.375, 0.376), "#4": (0.500, 0.668), "#5": (0.625, 1.043),
    "#6": (0.750, 1.502), "#7": (0.875, 2.044), "#8": (1.000, 2.670),
    "#9": (1.128, 3.400), "#10": (1.270, 4.303), "#11": (1.410, 5.313),
}
CA_METRIC_BARS = {  # bar: (nominal diameter mm, mass kg/m)
    "10M": (11.3, 0.785), "15M": (16.0, 1.570), "20M": (19.5, 2.355),
    "25M": (25.2, 3.925), "30M": (29.9, 5.495), "35M": (35.7, 7.850),
}
KGM_TO_LBFT = FT / LB  # 1 kg/m = 0.671969 lb/ft


def _bar_length(bar: dict, i: int):
    found = find_dim(bar, "length", "length")
    if found is None:
        raise ARIAError(f"missing length (with unit) for bar {i + 1}, e.g. length_m: 6 or length: '6 m'")
    raw, unit, _ = found
    v = float(to_decimal(raw, f"bar {i + 1} length"))
    if v <= 0:
        raise ARIAError(f"dimension must be greater than zero: bar {i + 1} length = {fmt(v)} {unit}")
    return v, unit


def _bar_diameter_mm(bar: dict, i: int):
    found = find_dim(bar, "diameter", "length")
    if found is None:
        return None
    raw, unit, _ = found
    v = float(to_decimal(raw, f"bar {i + 1} diameter"))
    if v <= 0:
        raise ARIAError(f"dimension must be greater than zero: bar {i + 1} diameter = {fmt(v)} {unit}")
    return convert_value(v, unit, "mm")


def rebar_weight(inp: dict) -> dict:
    bars = inp.get("bars")
    if not isinstance(bars, list) or not bars:
        raise ARIAError("missing bars: give a list of {diameter_mm or bar_size, count, length_m}")
    system = inp.get("units")
    if system is None:
        system = "imperial" if all(str(b.get("bar_size", "")).startswith("#") for b in bars if isinstance(b, dict)) else "metric"
    system = norm_system(system)
    res = Result("rebar_weight", "Rebar weight")
    res.units = system
    lines = []
    total = 0.0
    wu = "kg" if system == "metric" else "lb"
    res.formula = ("Metric bar: w = d² / 162 kg/m;  Imperial bar: standard weight lb/ft;  "
                   "Weight = w × count × length")
    for i, bar in enumerate(bars):
        if not isinstance(bar, dict):
            raise ARIAError(f"bar {i + 1} must be an object")
        count = number(bar, "count", required=True, integer=True)
        if count < 1:
            raise ARIAError(f"bar {i + 1}: count must be at least 1")
        length, lunit = _bar_length(bar, i)
        size = str(bar.get("bar_size", "")).strip().upper()
        dmm = _bar_diameter_mm(bar, i)
        if dmm is not None:
            d = dmm
            w_kgm = d * d / 162
            name, native = f"Ø{fmt(r3(d))} mm", "metric"
            how = f"{fmt(d)}² / 162 = {w_kgm:.4f} kg/m"
        elif size in IMPERIAL_BARS:
            d = None
            w_lbft = IMPERIAL_BARS[size][1]
            name, native = size, "imperial"
            how = f"{size} standard weight = {w_lbft:.3f} lb/ft (ASTM A615)"
        elif size in CA_METRIC_BARS:
            d = CA_METRIC_BARS[size][0]
            w_kgm = CA_METRIC_BARS[size][1]
            name, native = size, "metric"
            how = f"{size} nominal mass = {w_kgm:.3f} kg/m (CSA G30.18)"
        else:
            raise ARIAError(f"bar {i + 1}: give diameter_mm or a bar_size "
                            f"(#3–#11 or 10M–35M), got '{bar.get('bar_size')}'")
        # length in the output system
        if system == "metric":
            L = convert_value(length, lunit, "m")
            if native == "metric":
                w = w_kgm
            else:
                w = w_lbft / KGM_TO_LBFT
                res.conversion(f"{name}: {w_lbft:.3f} lb/ft = {w:.4f} kg/m")
            lu, uw = "m", "kg/m"
        else:
            L = convert_value(length, lunit, "ft")
            if native == "imperial":
                w = w_lbft
            else:
                w = w_kgm * KGM_TO_LBFT
                res.conversion(f"{name}: {w_kgm:.4f} kg/m = {w:.4f} lb/ft")
            lu, uw = "ft", "lb/ft"
        if lunit not in (lu,):
            res.conversion(f"bar {i + 1} length: {fmt(length)} {lunit} = {fmt(r3(L))} {lu}")
        tl = L * count
        weight = w * tl
        total += weight
        res.add_input(f"bar {i + 1} size", name, "")
        res.add_input(f"bar {i + 1} count", count, "pcs")
        res.add_input(f"bar {i + 1} length", length, lunit)
        res.step(f"{name}: {how}; total length = {count} × {fmt(r3(L))} = {fmt(r3(tl), 3)} {lu}; "
                 f"weight = {fmt(r3(tl), 3)} × {w:.4f} = {fmt(r3(weight), 3)} {wu}")
        line = {"bar": name, "count": count, f"total_length_{lu}": r3(tl),
                f"unit_weight_{uw.replace('/', '_per_')}": r3(w), f"weight_{wu}": r3(weight)}
        if native == "metric" and d is not None:
            line["diameter_mm"] = d if not float(d).is_integer() else int(d)
        else:
            line["bar_size"] = name
        lines.append(line)
    res.values["lines"] = lines
    for ln in lines:
        res.add_output(f"{ln['bar']} weight", ln[f"weight_{wu}"], wu)
    res.add_output("Total weight", r3(total), wu, f"total_weight_{wu}")
    res.note("Weights use the unrounded unit weight; only the shown results are rounded. "
             "Total is the sum of unrounded line weights, then rounded.")
    res.note("Add lap splices, hooks and wastage separately if not included in the bar lengths.")
    res.estimate_lines.append({"desc": "Reinforcing steel", "qty": r3(total), "unit": wu, "price_code": "REB-01"})
    return res.build()
