"""Concrete volume for slab, footing, column, beam, wall."""
from __future__ import annotations

import math

from .common import ARIAError, Result, choose_system, fmt, gather_units, number, r3, read_dim

ELEMENTS = {
    "slab": ["length", "width", "thickness"],
    "footing": ["length", "width", "thickness"],
    "column": ["length", "width", "height"],
    "beam": ["length", "width", "depth"],
    "wall": ["length", "height", "thickness"],
}
ALIASES = {"thickness": ("depth",), "depth": ("thickness", "height")}


def element_of(inp: dict) -> str:
    el = str(inp.get("element", "")).strip().lower()
    if el.endswith("s"):
        el = el[:-1]
    if el not in ELEMENTS:
        raise ARIAError(f"unknown element '{inp.get('element')}'; use one of: {', '.join(ELEMENTS)}")
    return el


def concrete_volume(inp: dict) -> dict:
    el = element_of(inp)
    circular = el == "column" and (str(inp.get("shape", "")).lower() == "circular"
                                   or any(k == "diameter" or k.startswith("diameter_") for k in inp))
    dims = ["diameter", "height"] if circular else ELEMENTS[el]
    system = choose_system(inp, gather_units(inp, [(d, "length") for d in dims]))
    res = Result("concrete_volume", f"Concrete volume — {el}{' (circular)' if circular else ''}")
    res.units = system
    res.add_input("element", el)
    vals = {d: read_dim(res, inp, d, system, aliases=ALIASES.get(d, ()) if not circular else ()) for d in dims}
    qty = number(inp, "qty", 1, minimum=1, integer=True)
    waste = number(inp, "waste_pct", 0, minimum=0)
    if waste > 100:
        raise ARIAError("waste_pct must be 100 or less")
    res.add_input("quantity", qty, "pcs")
    res.add_input("waste", waste, "%")

    lu = "m" if system == "metric" else "ft"
    vu = "m³" if system == "metric" else "ft³"
    if circular:
        each = math.pi / 4 * vals["diameter"] ** 2 * vals["height"]
        res.formula = "V = π/4 × D² × H × qty × (1 + waste/100)"
        res.step(f"V each = π/4 × {fmt(r3(vals['diameter']))}² × {fmt(r3(vals['height']))} = {fmt(r3(each), 3)} {vu}")
    else:
        a, b, c = (vals[d] for d in dims)
        each = a * b * c
        sym = " × ".join(d[0].upper() if d != "thickness" else "t" for d in dims)
        res.formula = f"V = {sym} × qty × (1 + waste/100)"
        res.step(f"V each = {fmt(r3(a))} × {fmt(r3(b))} × {fmt(r3(c))} {lu} = {fmt(r3(each), 3)} {vu}")
    net = each * qty
    withw = net * (1 + waste / 100)
    res.step(f"Net V = {fmt(r3(each), 3)} × {qty} = {fmt(r3(net), 3)} {vu}")
    res.step(f"V with waste = {fmt(r3(net), 3)} × (1 + {fmt(waste)}/100) = {fmt(r3(withw), 3)} {vu}")

    if system == "metric":
        res.add_output("Volume each", r3(each), "m³", "volume_each_m3")
        res.add_output("Net volume", r3(net), "m³", "net_volume_m3")
        res.add_output("Waste volume", r3(withw - net), "m³", "waste_volume_m3")
        res.add_output("Volume with waste", r3(withw), "m³", "volume_with_waste_m3")
        res.estimate_lines.append({"desc": f"Concrete ({el})", "qty": r3(withw), "unit": "m3", "price_code": "CON-01"})
    else:
        res.add_output("Volume each", r3(each), "ft³", "volume_each_ft3")
        res.add_output("Net volume", r3(net), "ft³", "net_volume_ft3")
        res.add_output("Net volume", r3(net / 27), "yd³", "net_volume_yd3")
        res.add_output("Volume with waste", r3(withw), "ft³", "volume_with_waste_ft3")
        res.add_output("Volume with waste", r3(withw / 27), "yd³", "volume_with_waste_yd3")
        res.step(f"yd³ = ft³ / 27: {fmt(r3(net), 3)} / 27 = {fmt(r3(net / 27), 3)} yd³")
        res.estimate_lines.append({"desc": f"Concrete ({el})", "qty": r3(withw / 27), "unit": "yd3", "price_code": "CON-01"})
    return res.build()
