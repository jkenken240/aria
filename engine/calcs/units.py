"""Units and conversions.

All factors are exact definitions (1 ft = 0.3048 m, 1 lb = 0.45359237 kg).
Every unit belongs to one kind (length, area, volume, mass, linear_mass).
Converting between kinds is refused.
"""
from __future__ import annotations

from .common import ARIAError, Result, fmt, r3, to_decimal

FT = 0.3048
IN = 0.0254
YD = 0.9144
LB = 0.45359237

# unit -> (kind, factor to the SI base unit of that kind)
UNITS: dict[str, tuple[str, float]] = {
    # length (base m)
    "m": ("length", 1.0),
    "mm": ("length", 0.001),
    "cm": ("length", 0.01),
    "km": ("length", 1000.0),
    "ft": ("length", FT),
    "in": ("length", IN),
    "yd": ("length", YD),
    "lm": ("length", 1.0),      # linear metre
    "lf": ("length", FT),       # linear foot
    # area (base m2)
    "m2": ("area", 1.0),
    "mm2": ("area", 1e-6),
    "ha": ("area", 10000.0),
    "ft2": ("area", FT * FT),
    "in2": ("area", IN * IN),
    "yd2": ("area", YD * YD),
    # volume (base m3)
    "m3": ("volume", 1.0),
    "l": ("volume", 0.001),
    "ft3": ("volume", FT ** 3),
    "yd3": ("volume", YD ** 3),
    # mass (base kg)
    "kg": ("mass", 1.0),
    "t": ("mass", 1000.0),
    "lb": ("mass", LB),
    "ton_us": ("mass", 2000 * LB),
    # counts / lump sums: never converted to another kind
    "each": ("count", 1.0), "pcs": ("count", 1.0), "set": ("count", 1.0), "bag": ("count", 1.0),
    "lot": ("lump sum", 1.0), "ls": ("lump sum", 1.0),
    # mass per length (base kg/m)
    "kg/m": ("linear_mass", 1.0),
    "lb/ft": ("linear_mass", LB / FT),
}

ALIASES = {
    "m²": "m2", "sq m": "m2", "sqm": "m2", "m^2": "m2",
    "m³": "m3", "cu m": "m3", "cum": "m3", "m^3": "m3", "cbm": "m3",
    "ft²": "ft2", "sq ft": "ft2", "sf": "ft2", "sqft": "ft2", "ft^2": "ft2",
    "ft³": "ft3", "cu ft": "ft3", "cf": "ft3", "ft^3": "ft3",
    "yd³": "yd3", "cu yd": "yd3", "cy": "yd3", "yd^3": "yd3",
    "yd²": "yd2", "sq yd": "yd2", "sy": "yd2",
    "feet": "ft", "foot": "ft", "'": "ft",
    "inch": "in", "inches": "in", '"': "in",
    "meter": "m", "meters": "m", "metre": "m", "metres": "m",
    "millimeter": "mm", "millimeters": "mm", "millimetre": "mm", "millimetres": "mm",
    "lbs": "lb", "pound": "lb", "pounds": "lb",
    "kilogram": "kg", "kilograms": "kg", "kgs": "kg",
    "tonne": "t", "tonnes": "t",
    "liter": "l", "litre": "l", "liters": "l", "litres": "l",
    "ea": "each", "pc": "pcs", "piece": "pcs", "pieces": "pcs", "no": "pcs", "nos": "pcs", "sets": "set",
    "bags": "bag", "lump sum": "ls", "l.s.": "ls", "lots": "lot",
    "lin m": "lm", "l.m.": "lm", "lin ft": "lf", "l.f.": "lf",
}

LABEL = {"m2": "m²", "m3": "m³", "ft2": "ft²", "ft3": "ft³", "yd3": "yd³", "yd2": "yd²",
         "mm2": "mm²", "in2": "in²"}

METRIC_LENGTH = {"m", "mm", "cm", "km", "lm"}
IMPERIAL_LENGTH = {"ft", "in", "yd", "lf"}


def label(unit: str) -> str:
    return LABEL.get(unit, unit)


def norm_unit(unit: str) -> str:
    if not isinstance(unit, str) or not unit.strip():
        raise ARIAError("missing unit")
    u = unit.strip()
    low = u.lower()
    if low in UNITS:
        return low
    if u in ALIASES:
        return ALIASES[u]
    if low in ALIASES:
        return ALIASES[low]
    raise ARIAError(f"unknown unit '{unit}'; supported: {', '.join(UNITS)}")


def kind_of(unit: str) -> str:
    return UNITS[norm_unit(unit)][0]


def convert_value(value: float, from_unit: str, to_unit: str) -> float:
    f, t = norm_unit(from_unit), norm_unit(to_unit)
    kf, ff = UNITS[f]
    kt, ft = UNITS[t]
    if kf != kt:
        raise ARIAError(f"cannot convert {kf.replace('_', ' ')} to {kt.replace('_', ' ')}")
    return value * ff / ft


def factor(from_unit: str, to_unit: str) -> float:
    return convert_value(1.0, from_unit, to_unit)


def unit_convert(inp) -> dict:
    """Convert one value. Input: {value, from, to}. A list or {"conversions": [...]} converts many."""
    if isinstance(inp, list):
        return {"tool": "unit_convert", "batch": [unit_convert(i) for i in inp]}
    if isinstance(inp, dict) and "conversions" in inp:
        return unit_convert(inp["conversions"])
    if not isinstance(inp, dict):
        raise ARIAError("input must be an object with value, from, to")
    if "value" not in inp:
        raise ARIAError("missing value")
    value = float(to_decimal(inp["value"], "value"))
    f = norm_unit(inp.get("from", ""))
    t = norm_unit(inp.get("to", ""))
    out = convert_value(value, f, t)
    k = factor(f, t)
    res = Result("unit_convert", "Unit conversion")
    res.formula = "result = value × factor"
    res.add_input("value", value, label(f))
    res.add_input("from", label(f), "")
    res.add_input("to", label(t), "")
    res.add_output("Result", r3(out), label(t), "value")
    res.step(f"factor {label(f)} → {label(t)} = {k:.9g}")
    res.step(f"{fmt(value)} {label(f)} × {k:.9g} = {fmt(r3(out))} {label(t)}")
    res.values["from"] = f
    res.values["to"] = t
    res.note("Exact definitions used: 1 ft = 0.3048 m, 1 in = 25.4 mm, 1 lb = 0.45359237 kg.")
    return res.build()
