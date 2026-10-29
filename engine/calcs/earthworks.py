"""Earthworks: average end area method and prismoidal method."""
from __future__ import annotations

from .common import ARIAError, Result, fmt, norm_system, r3, to_decimal
from .units import convert_value, label, norm_unit


def _series(inp: dict, name: str, kinds: dict[str, str], unit_key: str):
    """Read a list like stations_m / cut_areas_m2, or stations + station_unit."""
    for u in kinds:
        key = f"{name}_{u}"
        if key in inp and inp[key] is not None:
            return inp[key], u
    if name in inp and inp[name] is not None:
        u = inp.get(unit_key)
        if not u:
            raise ARIAError(f"missing unit for {name} (give {unit_key})")
        try:
            u = norm_unit(str(u))
        except ARIAError:
            u = str(u)
        if u not in kinds:
            raise ARIAError(f"unit for {name} must be one of: {', '.join(kinds)}")
        return inp[name], u
    return None, None


def _numbers(lst, name):
    if not isinstance(lst, (list, tuple)):
        raise ARIAError(f"{name} must be a list of numbers")
    return [float(to_decimal(x, name)) for x in lst]


def earthworks_average_end_area(inp: dict) -> dict:
    st_raw, su = _series(inp, "stations", {"m": "m", "ft": "ft"}, "station_unit")
    if st_raw is None:
        raise ARIAError("missing stations (with unit), e.g. stations_m")
    stations = _numbers(st_raw, "stations")
    cut_raw, cu = _series(inp, "cut_areas", {"m2": "m2", "ft2": "ft2"}, "area_unit")
    fill_raw, fu = _series(inp, "fill_areas", {"m2": "m2", "ft2": "ft2"}, "area_unit")
    if cut_raw is None and fill_raw is None:
        raise ARIAError("missing cut_areas and fill_areas (give at least one, with unit)")
    if len(stations) < 2:
        raise ARIAError("need at least 2 stations")
    cut = _numbers(cut_raw, "cut_areas") if cut_raw is not None else None
    fill = _numbers(fill_raw, "fill_areas") if fill_raw is not None else None
    for arr in (cut, fill):
        if arr is not None and len(arr) != len(stations):
            raise ARIAError("stations and areas count do not match")
    for a, b in zip(stations, stations[1:]):
        if b <= a:
            raise ARIAError("stations must increase")
    for nm, arr in (("cut_areas", cut), ("fill_areas", fill)):
        if arr is not None and any(x < 0 for x in arr):
            raise ARIAError(f"{nm} must not be negative")

    system = norm_system(inp["units"]) if inp.get("units") else ("imperial" if su == "ft" else "metric")
    lu, au = ("m", "m2") if system == "metric" else ("ft", "ft2")
    res = Result("earthworks_average_end_area", "Earthworks — average end area method")
    res.units = system
    if su != lu:
        res.conversion(f"stations converted {su} → {lu} (× {convert_value(1, su, lu):.6g})")
    stations = [convert_value(s, su, lu) for s in stations]
    if cut is not None and cu != au:
        res.conversion(f"cut areas converted {label(cu)} → {label(au)} (× {convert_value(1, cu, au):.6g})")
        cut = [convert_value(a, cu, au) for a in cut]
    if fill is not None and fu != au:
        res.conversion(f"fill areas converted {label(fu)} → {label(au)} (× {convert_value(1, fu, au):.6g})")
        fill = [convert_value(a, fu, au) for a in fill]
    cut = cut or [0.0] * len(stations)
    fill = fill or [0.0] * len(stations)

    res.formula = "V = (A1 + A2) / 2 × L   for each pair of stations; total = sum"
    res.add_input("stations", ", ".join(fmt(s) for s in stations), lu)
    res.add_input("cut areas", ", ".join(fmt(a) for a in cut), label(au))
    res.add_input("fill areas", ", ".join(fmt(a) for a in fill), label(au))
    vcut = vfill = 0.0
    segments = []
    vu = "m³" if system == "metric" else "ft³"
    for i in range(len(stations) - 1):
        L = stations[i + 1] - stations[i]
        c = (cut[i] + cut[i + 1]) / 2 * L
        f = (fill[i] + fill[i + 1]) / 2 * L
        vcut += c
        vfill += f
        segments.append({"from": stations[i], "to": stations[i + 1], "length": r3(L), "cut": r3(c), "fill": r3(f)})
        res.step(f"{fmt(stations[i])}–{fmt(stations[i + 1])}: cut ({fmt(cut[i])} + {fmt(cut[i + 1])})/2 × {fmt(r3(L))} = {fmt(r3(c), 3)} {vu}; "
                 f"fill ({fmt(fill[i])} + {fmt(fill[i + 1])})/2 × {fmt(r3(L))} = {fmt(r3(f), 3)} {vu}")
    net = vcut - vfill
    ntype = "cut" if net > 0 else "fill" if net < 0 else "balanced"
    res.step(f"Net = cut − fill = {fmt(r3(vcut), 3)} − {fmt(r3(vfill), 3)} = {fmt(r3(net), 3)} {vu} ({ntype})")
    res.values["segments"] = segments
    res.values["net_type"] = ntype
    if system == "metric":
        res.add_output("Cut volume", r3(vcut), "m³", "cut_volume_m3")
        res.add_output("Fill volume", r3(vfill), "m³", "fill_volume_m3")
        res.add_output(f"Net ({ntype})", r3(abs(net)), "m³", None)
        res.values["net_m3"] = r3(abs(net))
        res.estimate_lines += [{"desc": "Excavation (cut)", "qty": r3(vcut), "unit": "m3", "price_code": "EXC-01"},
                               {"desc": "Embankment fill", "qty": r3(vfill), "unit": "m3", "price_code": "EMB-01"}]
    else:
        res.add_output("Cut volume", r3(vcut), "ft³", "cut_volume_ft3")
        res.add_output("Cut volume", r3(vcut / 27), "yd³", "cut_volume_yd3")
        res.add_output("Fill volume", r3(vfill), "ft³", "fill_volume_ft3")
        res.add_output("Fill volume", r3(vfill / 27), "yd³", "fill_volume_yd3")
        res.add_output(f"Net ({ntype})", r3(abs(net)), "ft³", None)
        res.add_output(f"Net ({ntype})", r3(abs(net) / 27), "yd³", None)
        res.values["net_ft3"] = r3(abs(net))
        res.values["net_yd3"] = r3(abs(net) / 27)
        res.estimate_lines += [{"desc": "Excavation (cut)", "qty": r3(vcut / 27), "unit": "yd3", "price_code": "EXC-01"},
                               {"desc": "Embankment fill", "qty": r3(vfill / 27), "unit": "yd3", "price_code": "EMB-01"}]
    res.estimate_lines = [e for e in res.estimate_lines if e["qty"] > 0]
    res.note("Net shown as a positive amount with its type (cut or fill).")
    return res.build()


def earthworks_prismoidal(inp: dict) -> dict:
    from .common import choose_system, gather_units, read_dim
    names = [("length", "length"), ("area_start", "area"), ("area_mid", "area"), ("area_end", "area")]
    system = choose_system(inp, gather_units(inp, names))
    res = Result("earthworks_prismoidal", "Earthworks — prismoidal method")
    res.units = system
    L = read_dim(res, inp, "length", system)
    a1 = read_dim(res, inp, "area_start", system, kind="area", allow_zero=True)
    am = read_dim(res, inp, "area_mid", system, kind="area", allow_zero=True)
    a2 = read_dim(res, inp, "area_end", system, kind="area", allow_zero=True)
    v = L / 6 * (a1 + 4 * am + a2)
    res.formula = "V = L / 6 × (A1 + 4·Am + A2)"
    vu = "m³" if system == "metric" else "ft³"
    res.step(f"V = {fmt(r3(L))} / 6 × ({fmt(r3(a1))} + 4 × {fmt(r3(am))} + {fmt(r3(a2))}) = {fmt(r3(v), 3)} {vu}")
    res.note("Am is the area of the section at mid-length (not the average of A1 and A2).")
    if system == "metric":
        res.add_output("Volume", r3(v), "m³", "volume_m3")
        res.estimate_lines.append({"desc": "Excavation (prismoidal)", "qty": r3(v), "unit": "m3", "price_code": "EXC-01"})
    else:
        res.add_output("Volume", r3(v), "ft³", "volume_ft3")
        res.add_output("Volume", r3(v / 27), "yd³", "volume_yd3")
        res.estimate_lines.append({"desc": "Excavation (prismoidal)", "qty": r3(v / 27), "unit": "yd3", "price_code": "EXC-01"})
    return res.build()
