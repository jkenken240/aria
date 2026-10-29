"""Trench, road pavement, curb and gutter, formwork."""
from __future__ import annotations

import math

from .common import ARIAError, Result, choose_system, fmt, gather_units, number, r3, read_dim, to_bool


def _sys(inp, names):
    return choose_system(inp, gather_units(inp, [(n, "length") for n in names]))


# ------------------------------------------------------------------ trench

def trench(inp: dict) -> dict:
    names = ["length", "width", "depth", "pipe_outer_diameter", "bedding_thickness"]
    system = _sys(inp, names)
    res = Result("trench", "Trench — excavation, pipe, bedding, backfill")
    res.units = system
    L = read_dim(res, inp, "length", system)
    W = read_dim(res, inp, "width", system)
    D = read_dim(res, inp, "depth", system)
    dp = read_dim(res, inp, "pipe_outer_diameter", system, label="pipe outer diameter",
                 required=False, allow_zero=True, default=0.0, aliases=("pipe_diameter",))
    tb = read_dim(res, inp, "bedding_thickness", system, label="bedding thickness",
                  required=False, allow_zero=True, default=0.0)
    if dp > W:
        raise ARIAError("pipe outer diameter is larger than the trench width")
    if dp + tb > D:
        raise ARIAError("pipe diameter plus bedding is deeper than the trench")
    exc = L * W * D
    pipe = math.pi / 4 * dp ** 2 * L
    bed = L * W * tb
    back = exc - pipe - bed
    lu, vu = ("m", "m³") if system == "metric" else ("ft", "ft³")
    res.formula = "Excavation = L × W × D;  Pipe = π/4 × Do² × L;  Bedding = L × W × tb;  Backfill = Excavation − Pipe − Bedding"
    res.step(f"Excavation = {fmt(r3(L))} × {fmt(r3(W))} × {fmt(r3(D))} = {fmt(r3(exc), 3)} {vu}")
    res.step(f"Pipe displacement = π/4 × {fmt(r3(dp))}² × {fmt(r3(L))} = {fmt(r3(pipe), 3)} {vu}")
    res.step(f"Bedding = {fmt(r3(L))} × {fmt(r3(W))} × {fmt(r3(tb))} = {fmt(r3(bed), 3)} {vu}")
    res.step(f"Backfill = {fmt(r3(exc), 3)} − {fmt(r3(pipe), 3)} − {fmt(r3(bed), 3)} = {fmt(r3(back), 3)} {vu}")
    res.note("Backfill is the compacted-in-place volume. Add a swell/shrink factor separately if needed.")
    if system == "metric":
        res.add_output("Excavation", r3(exc), "m³", "excavation_m3")
        res.add_output("Pipe displacement", r3(pipe), "m³", "pipe_displacement_m3")
        res.add_output("Bedding", r3(bed), "m³", "bedding_m3")
        res.add_output("Backfill", r3(back), "m³", "backfill_m3")
        res.estimate_lines += [{"desc": "Trench excavation", "qty": r3(exc), "unit": "m3", "price_code": "EXC-01"},
                               {"desc": "Trench backfill (compacted)", "qty": r3(back), "unit": "m3", "price_code": "EMB-01"}]
        if dp > 0:
            res.estimate_lines.append({"desc": "Pipe (laid)", "qty": r3(L), "unit": "lm", "price_code": "PIP-01"})
    else:
        for nm, v, k in (("Excavation", exc, "excavation"), ("Pipe displacement", pipe, "pipe_displacement"),
                         ("Bedding", bed, "bedding"), ("Backfill", back, "backfill")):
            res.add_output(nm, r3(v), "ft³", f"{k}_ft3")
            res.add_output(nm, r3(v / 27), "yd³", f"{k}_yd3")
        res.estimate_lines += [{"desc": "Trench excavation", "qty": r3(exc / 27), "unit": "yd3", "price_code": "EXC-01"},
                               {"desc": "Trench backfill (compacted)", "qty": r3(back / 27), "unit": "yd3", "price_code": "EMB-01"}]
        if dp > 0:
            res.estimate_lines.append({"desc": "Pipe (laid)", "qty": r3(L), "unit": "lf", "price_code": "PIP-01"})
    res.estimate_lines = [e for e in res.estimate_lines if e["qty"] > 0]
    return res.build()


# ------------------------------------------------------------------ pavement

def pavement(inp: dict) -> dict:
    names = ["length", "width", "pavement_thickness", "base_course_thickness"]
    system = _sys(inp, names)
    mat = str(inp.get("material", "concrete")).lower()
    if mat not in ("concrete", "asphalt"):
        raise ARIAError("material must be 'concrete' or 'asphalt'")
    res = Result("pavement", f"Road pavement — {mat}")
    res.units = system
    res.add_input("material", mat)
    L = read_dim(res, inp, "length", system)
    W = read_dim(res, inp, "width", system)
    tp = read_dim(res, inp, "pavement_thickness", system, label="pavement thickness")
    tb = read_dim(res, inp, "base_course_thickness", system, label="base course thickness",
                  required=False, allow_zero=True, default=0.0)
    area = L * W
    vp = area * tp
    vb = area * tb
    au, vu = ("m²", "m³") if system == "metric" else ("ft²", "ft³")
    res.formula = "Area = L × W;  Pavement V = Area × tp;  Base V = Area × tb"
    res.note("Base course width is taken equal to the pavement width (no extra width under shoulders or curbs).")
    res.step(f"Area = {fmt(r3(L))} × {fmt(r3(W))} = {fmt(r3(area), 3)} {au}")
    res.step(f"Pavement V = {fmt(r3(area), 3)} × {fmt(r3(tp))} = {fmt(r3(vp), 3)} {vu}")
    res.step(f"Base course V = {fmt(r3(area), 3)} × {fmt(r3(tb))} = {fmt(r3(vb), 3)} {vu}")
    density = number(inp, "asphalt_density_t_per_m3", None, minimum=0.000001)
    code = "PCC-01" if mat == "concrete" else "ASP-01"
    if system == "metric":
        res.add_output("Area", r3(area), "m²", "area_m2")
        res.add_output("Pavement volume", r3(vp), "m³", "pavement_volume_m3")
        res.add_output("Base course volume", r3(vb), "m³", "base_course_volume_m3")
        res.estimate_lines.append({"desc": f"{mat.title()} pavement", "qty": r3(vp), "unit": "m3", "price_code": code})
        res.estimate_lines.append({"desc": "Base course", "qty": r3(vb), "unit": "m3", "price_code": "BAS-01"})
        if mat == "asphalt" and density:
            res.add_input("asphalt density", density, "t/m³")
            res.step(f"Asphalt mass = {fmt(r3(vp), 3)} × {fmt(density)} = {fmt(r3(vp * density), 3)} t")
            res.add_output("Asphalt mass", r3(vp * density), "t", "asphalt_mass_t")
    else:
        res.add_output("Area", r3(area), "ft²", "area_ft2")
        res.add_output("Area", r3(area / 9), "yd²", "area_yd2")
        res.add_output("Pavement volume", r3(vp), "ft³", "pavement_volume_ft3")
        res.add_output("Pavement volume", r3(vp / 27), "yd³", "pavement_volume_yd3")
        res.add_output("Base course volume", r3(vb), "ft³", "base_course_volume_ft3")
        res.add_output("Base course volume", r3(vb / 27), "yd³", "base_course_volume_yd3")
        res.estimate_lines.append({"desc": f"{mat.title()} pavement", "qty": r3(vp / 27), "unit": "yd3", "price_code": code})
        res.estimate_lines.append({"desc": "Base course", "qty": r3(vb / 27), "unit": "yd3", "price_code": "BAS-01"})
    res.estimate_lines = [e for e in res.estimate_lines if e["qty"] > 0]
    return res.build()


# ------------------------------------------------------------------ curb and gutter

def curb_and_gutter(inp: dict) -> dict:
    system = _sys(inp, ["road_length"])
    res = Result("curb_and_gutter", "Curb and gutter — linear length")
    res.units = system
    L = read_dim(res, inp, "road_length", system, label="road length", aliases=("length",))
    sides = number(inp, "sides", 2, integer=True)
    if sides not in (1, 2):
        raise ARIAError("sides must be 1 or 2")
    res.add_input("sides", sides, "")
    total = L * sides
    res.formula = "Total length = road length × sides"
    if system == "metric":
        res.step(f"Total = {fmt(r3(L))} × {sides} = {fmt(r3(total), 3)} lm")
        res.add_output("Total length", r3(total), "lm", "total_length_lm")
        res.estimate_lines.append({"desc": "Curb and gutter", "qty": r3(total), "unit": "lm", "price_code": "CRB-01"})
    else:
        res.step(f"Total = {fmt(r3(L))} × {sides} = {fmt(r3(total), 3)} lf")
        res.add_output("Total length", r3(total), "lf", "total_length_lf")
        res.estimate_lines.append({"desc": "Curb and gutter", "qty": r3(total), "unit": "lf", "price_code": "CRB-01"})
    return res.build()


# ------------------------------------------------------------------ formwork

FORM_ELEMENTS = {
    "slab": ["length", "width", "thickness"],
    "beam": ["length", "width", "depth"],
    "column": ["length", "width", "height"],
    "wall": ["length", "height", "thickness"],
    "footing": ["length", "width", "thickness"],
}


def formwork_area(inp: dict) -> dict:
    el = str(inp.get("element", "")).strip().lower().rstrip("s")
    if el not in FORM_ELEMENTS:
        raise ARIAError(f"unknown element '{inp.get('element')}'; use one of: {', '.join(FORM_ELEMENTS)}")
    dims = FORM_ELEMENTS[el]
    system = _sys(inp, dims)
    res = Result("formwork_area", f"Formwork area — {el}")
    res.units = system
    res.add_input("element", el)
    alias = {"depth": ("thickness", "height"), "thickness": ("depth",)}
    v = {d: read_dim(res, inp, d, system, aliases=alias.get(d, ())) for d in dims}
    qty = number(inp, "qty", 1, minimum=1, integer=True)
    edges = to_bool(inp.get("include_edges"), "include_edges", True)
    res.add_input("quantity", qty, "pcs")
    res.add_input("include edges/sides", "yes" if edges else "no")
    au = "m²" if system == "metric" else "ft²"
    soffit = side = 0.0
    if el == "slab":
        L, W, t = v["length"], v["width"], v["thickness"]
        soffit = L * W
        side = 2 * (L + W) * t if edges else 0.0
        res.formula = "Soffit = L × W;  Edges = 2 × (L + W) × t;  Total = (soffit + edges) × qty"
        res.step(f"Soffit = {fmt(r3(L))} × {fmt(r3(W))} = {fmt(r3(soffit), 3)} {au}")
        res.step(f"Edges = 2 × ({fmt(r3(L))} + {fmt(r3(W))}) × {fmt(r3(t))} = {fmt(r3(side), 3)} {au}")
    elif el == "beam":
        L, W, d = v["length"], v["width"], v["depth"]
        soffit = L * W
        side = 2 * L * d if edges else 0.0
        res.formula = "Soffit = L × b;  Sides = 2 × L × d;  Total = (soffit + sides) × qty"
        res.step(f"Soffit = {fmt(r3(L))} × {fmt(r3(W))} = {fmt(r3(soffit), 3)} {au}")
        res.step(f"Sides = 2 × {fmt(r3(L))} × {fmt(r3(d))} = {fmt(r3(side), 3)} {au}")
    elif el == "column":
        a, b, h = v["length"], v["width"], v["height"]
        side = 2 * (a + b) * h
        res.formula = "Sides = 2 × (a + b) × H;  Total = sides × qty"
        res.step(f"Sides = 2 × ({fmt(r3(a))} + {fmt(r3(b))}) × {fmt(r3(h))} = {fmt(r3(side), 3)} {au}")
    elif el == "wall":
        L, H, t = v["length"], v["height"], v["thickness"]
        side = 2 * L * H + (2 * H * t if edges else 0.0)
        res.formula = "Faces = 2 × L × H;  Ends = 2 × H × t (if edges);  Total = (faces + ends) × qty"
        res.step(f"Faces + ends = 2 × {fmt(r3(L))} × {fmt(r3(H))} + {'2 × ' + fmt(r3(H)) + ' × ' + fmt(r3(t)) if edges else '0'} = {fmt(r3(side), 3)} {au}")
    else:  # footing: sides only, bottom is soil
        L, W, t = v["length"], v["width"], v["thickness"]
        side = 2 * (L + W) * t
        res.formula = "Sides = 2 × (L + W) × t;  Total = sides × qty"
        res.step(f"Sides = 2 × ({fmt(r3(L))} + {fmt(r3(W))}) × {fmt(r3(t))} = {fmt(r3(side), 3)} {au}")
    total = (soffit + side) * qty
    res.step(f"Total = ({fmt(r3(soffit), 3)} + {fmt(r3(side), 3)}) × {qty} = {fmt(r3(total), 3)} {au}")
    s = "m2" if system == "metric" else "ft2"
    res.add_output("Soffit", r3(soffit * qty), au, f"soffit_{s}")
    res.add_output("Edges / sides", r3(side * qty), au, f"edges_{s}")
    res.add_output("Total formwork", r3(total), au, f"total_{s}")
    res.values[f"sides_{s}"] = r3(side * qty)
    res.estimate_lines.append({"desc": f"Formwork ({el})", "qty": r3(total), "unit": s, "price_code": "FRM-01"})
    return res.build()
