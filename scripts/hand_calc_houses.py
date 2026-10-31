"""Independent hand calculation for the golden house tests GH-02 to GH-12.

This script does NOT import or call the ARIA engine. It reads only data (the playbook YAML files and the SAMPLE
price CSV files) and writes every step as plain arithmetic, for example
    "Footings": "round3(9 × 1.4 × 1.4 × 0.4)" = 7.056
The steps go into test_cases/golden_house_levels.json. The test suite then
  1. re-checks every written step with its own small calculator (so the written arithmetic is true), and
  2. checks that the engine gives exactly the same quantities and money.

Rules used (the same rules ARIA states in its reports):
  quantities rounded to 3 decimals, ROUND_HALF_UP; later steps use the rounded values;
  piece counts rounded up; money rounded to 2 decimals per line, then summed;
  markups in order: general requirements, overhead and profit, contingency, tax.

Run:  python scripts/hand_calc_houses.py      (rewrites the golden file; only run when the cases change)
"""
from __future__ import annotations

import ast
import csv
import json
import math
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- tiny calculator (also used by the test)
def _dec(x) -> Decimal:
    return Decimal(repr(x)) if isinstance(x, float) else Decimal(str(x))


FUNCS = {
    "round3": lambda x: x.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
    "round2": lambda x: x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
    "ceil": lambda x: x.to_integral_value(rounding=ROUND_CEILING),
    "cos_deg": lambda x: Decimal(repr(math.cos(math.radians(float(x))))),
    "sqrt": lambda x: Decimal(repr(math.sqrt(float(x)))),
    "max": lambda *xs: max(xs),
    "min": lambda *xs: min(xs),
}


def calc(expr: str) -> Decimal:
    src = expr.replace("×", "*").replace("−", "-").replace("÷", "/")
    tree = ast.parse(src, mode="eval")

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return _dec(n.value)
        if isinstance(n, ast.BinOp):
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Add):
                return a + b
            if isinstance(n.op, ast.Sub):
                return a - b
            if isinstance(n.op, ast.Mult):
                return a * b
            if isinstance(n.op, ast.Div):
                return a / b
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -ev(n.operand)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS:
            return FUNCS[n.func.id](*[ev(a) for a in n.args])
        raise ValueError(f"not allowed in a hand-calc step: {ast.dump(n)}")
    return ev(tree)


def num(x) -> str:
    """Plain number text for an expression (no exponent, no trailing zeros)."""
    d = _dec(x)
    s = format(d.normalize(), "f") if d != d.to_integral_value() else str(int(d))
    return s


class Hand:
    def __init__(self):
        self.steps: list[dict] = []

    def S(self, label: str, expr: str) -> Decimal:
        v = calc(expr)
        self.steps.append({"label": label, "expr": expr, "value": num(v)})
        return v


# ---------------------------------------------------------------- data
def playbook(cc):
    return yaml.safe_load((ROOT / "engine" / "playbook" / f"{cc.lower()}.yaml").read_text(encoding="utf-8"))


def common():
    return yaml.safe_load((ROOT / "engine" / "playbook" / "common.yaml").read_text(encoding="utf-8"))


def prices(cc, tier):
    out = {}
    for r in csv.DictReader((ROOT / "sample_data" / f"house_prices_{cc.lower()}_sample.csv").read_text(encoding="utf-8-sig").splitlines()):
        if r["tier"] == tier:
            out[r["item_code"]] = (r["unit"], Decimal(r["unit_price"]))
    return out


# ---------------------------------------------------------------- one case
def case(cid, level, cc, facts, title):
    pb, cm = playbook(cc), common()
    h = Hand()
    S = h.S
    units = pb["units"]
    lu = "m" if units == "metric" else "ft"
    sfx = "_m" if units == "metric" else "_ft"
    au = "m2" if units == "metric" else "ft2"
    vu = "m3" if units == "metric" else "yd3"
    sysid = facts.get("system", pb["default_system"])
    kind = pb["systems"][sysid].get("kind", sysid)
    tier_name = facts["finish"]
    tier = pb["tiers"][tier_name]
    rules, dfl = pb["rules"], pb["defaults"]
    L, W, H = _dec(facts["length"]), _dec(facts["width"]), _dec(facts.get("height", dfl["height"]))
    st = int(facts.get("storeys", 1))
    beds, toilets = int(facts["bedrooms"]), int(facts["toilets"])
    kitchen = facts.get("kitchen", dfl["kitchen"])
    sewer = facts.get("sewer_available", dfl["sewer_available"])
    roof = dict(dfl["roof"])
    roof.update({k: v for k, v in (("type", facts.get("roof_type")),) if v})
    slope = _dec(0 if roof["type"] == "flat" else roof["slope_deg"])
    oh = _dec(0 if roof["type"] == "flat" else roof["overhang"])
    furnished = facts.get("furnished", "none")
    inp = {"country": cc, "building_type": "bungalow" if st == 1 else "two_storey", "storeys": st, "system": sysid,
           "finish": tier_name, "furnished": furnished, "units": units, f"length{sfx}": float(L),
           f"width{sfx}": float(W), f"height{sfx}": float(H), "bedrooms": beds, "toilets": toilets,
           "kitchen": kitchen, "sewer_available": sewer,
           "roof": {"type": roof["type"], "slope_deg": float(slope), f"overhang{sfx}": float(oh)}}

    # ------------------------------------------------ geometry and openings
    fp = S("Footprint", f"round3({num(L)} × {num(W)})")
    fa = S("Floor area", f"round3({num(fp)} × {st})")
    per = S("Perimeter", f"round3(2 × ({num(L)} + {num(W)}))")
    tbl, tbw = _dec(rules["tb_room"]["l"]), _dec(rules["tb_room"]["w"])
    q = {}
    if kind == "rc_frame_masonry":
        maxs = _dec(rules["grid_max_spacing"])
        bx = S("Grid bays along the length", f"ceil({num(L)} ÷ {num(maxs)})")
        by = S("Grid bays along the width", f"ceil({num(W)} ÷ {num(maxs)})")
        sx = S("Column spacing x", f"round3({num(L)} ÷ {num(bx)})")
        sy = S("Column spacing y", f"round3({num(W)} ÷ {num(by)})")
        cols = S("Columns", f"({num(bx)} + 1) × ({num(by)} + 1)")
        beam_total = S("Beam line total length", f"round3(({num(by)} + 1) × {num(L)} + ({num(bx)} + 1) × {num(W)})")
        m = {k: dict(v) for k, v in tier["members"].items()}
        ps = pb["tiers"].get("per_storey_extra")
        if st > 1 and ps:
            for k in ("l", "w"):
                m["footing"][k] = float(S(f"Footing {k}, 2 storeys", f"round3({m['footing'][k]} + {ps['footing']} × ({st} − 1))"))
            for k in ("b", "h"):
                m["column"][k] = float(S(f"Column {k}, 2 storeys", f"round3({m['column'][k]} + {ps['column']} × ({st} − 1))"))
        if max(sx, sy) > _dec(rules.get("long_span_threshold", 3.5)):
            ex = pb["tiers"]["long_span_extra"]
            for k in ("tie_beam", "roof_beam", "floor_beam"):
                m[k]["d"] = float(S(f"{k} depth, long span", f"round3({m[k]['d']} + {ex['beam_depth_add']})"))
            m["footing"]["l"] = float(S("Footing length, long span", f"round3({m['footing']['l']} + {ex['footing_add']})"))
            m["footing"]["w"] = float(S("Footing width, long span", f"round3({m['footing']['w']} + {ex['footing_add']})"))
        ch = S("Column height", f"round3({num(H)} × {st} + {num(rules['column_extra_height'])} + {num(rules['floor_zone'])} × ({st} − 1))")
        bed_l, bed_w = sx, sy
        per_bed = sx
        inp["grid"] = {"columns": int(cols), f"spacing{sfx}": float(max(sx, sy))}
        inp["footing"] = {"count": int(cols), f"l{sfx}": m["footing"]["l"], f"w{sfx}": m["footing"]["w"], f"t{sfx}": m["footing"]["t"]}
        inp["column"] = {"count": int(cols), f"b{sfx}": m["column"]["b"], f"h{sfx}": m["column"]["h"], f"height{sfx}": float(ch)}
        for k in ["tie_beam", "roof_beam"] + (["floor_beam"] if st > 1 else []):
            inp[k] = {f"total_length{sfx}": float(beam_total), f"b{sfx}": m[k]["b"], f"d{sfx}": m[k]["d"]}
        inp[f"slab_on_grade_t{sfx}"] = tier["slab_on_grade_t"]
        lint = S("Lintels (volume)", f"round3(ceil({num(fa)} × {num(rules['lintels_per_floor_area'])} ÷ {num(rules['lintels_round_up'])}) × {num(rules['lintels_round_up'])})")
        inp[f"lintels_{vu}"] = float(lint)
        if roof["type"] == "flat":
            inp["roof_slab"] = {f"t{sfx}": tier["roof_slab_t"]}
            inp["parapet"] = {f"height{sfx}": rules["parapet_height"]}
        mu = rules["masonry_units_per_area"]
        mu = mu if isinstance(mu, dict) else {"exterior": mu, "interior": mu}
        inp["factors"] = {"masonry_units_exterior": mu["exterior"], "masonry_units_interior": mu["interior"],
                          "plaster_faces_exterior": rules.get("plaster_faces_exterior", 2)}
    else:
        bed_l, bed_w = _dec(rules["bedroom_size"][0]), _dec(rules["bedroom_size"][1])
        per_bed = _dec(rules["bedroom_wall_length"])
        inp["factors"] = {}
    inp["bedroom"] = {f"l{sfx}": float(bed_l), f"w{sfx}": float(bed_w)}
    kit = Decimal(0)
    if kitchen == "closed":
        cw = rules.get("closed_kitchen_wall", "grid")
        kit = sy if cw == "grid" else _dec(cw)
    int_len = S("Interior wall length", f"round3({beds} × {num(per_bed)} + {toilets} × ({num(tbl)} + {num(tbw)}) + {num(kit)})")
    win = S("Window area", f"round3(ceil({num(tier['window_pct'])} ÷ 100 × {num(fa)} ÷ {num(rules['window_round_up'])}) × {num(rules['window_round_up'])})")
    md, sd, idr = rules["main_door"], rules["service_door"], rules["interior_door"]
    n_int = beds + toilets + (1 if kitchen == "closed" else 0)
    ext_open = S("Exterior openings", f"round3({num(win)} + {num(md[0])} × {num(md[1])} + {num(sd[0])} × {num(sd[1])})")
    int_open = S("Interior openings", f"round3({n_int} × {num(idr[0])} × {num(idr[1])})")
    tdoor = S("Toilet and bath door area", f"round3({num(idr[0])} × {num(idr[1])})")
    inp["exterior_wall"] = {f"perimeter{sfx}": float(per), f"openings_{au}": float(ext_open)}
    inp["interior_wall"] = {f"length{sfx}": float(int_len), f"openings_{au}": float(int_open)}
    inp["openings"] = {f"windows_{au}": float(win), "main_door": md, "service_door": sd,
                       "interior_doors": {"count": n_int, "size": idr}}
    inp["tb_room"] = {f"l{sfx}": float(tbl), f"w{sfx}": float(tbw), f"tile_height{sfx}": tier["tb_tile_height"],
                      f"door_{au}": float(tdoor)}
    if st > 1:
        s = rules["stairs"]
        rise = S("Stair rise", f"round3({num(H)} + {num(rules['floor_zone'])})")
        nr = S("Stair risers", f"ceil({num(rise)} ÷ {num(s['max_riser'])})")
        inp["stairs"] = {f"rise{sfx}": float(rise), f"width{sfx}": s["width"], "risers": int(nr), f"tread{sfx}": s["tread"]}
        if "waist" in s:
            inp["stairs"][f"waist{sfx}"] = s["waist"]
        opening = S("Stair opening", f"round3({num(s['width'])} × ({num(nr)} − 1) × {num(s['tread'])})")
    else:
        opening = Decimal(0)
    if kind == "rc_frame_masonry" and st > 1:
        inp["suspended_slab"] = {f"t{sfx}": tier["suspended_slab_t"]}

    rp = S("Roof plan area", f"round3(({num(L)} + 2 × {num(oh)}) × ({num(W)} + 2 × {num(oh)}))")
    ra = S("Roof area", f"round3({num(rp)} ÷ cos_deg({num(slope)}))")
    eaves = S("Eaves area", f"round3({num(rp)} − {num(fp)})")
    egross = S("Exterior wall, gross", f"round3({num(per)} × {num(H)} × {st})")
    ext = S("Exterior wall, net", f"round3({num(egross)} − {num(ext_open)})")
    igross = S("Interior wall, gross", f"round3({num(int_len)} × {num(H)})")
    intw = S("Interior wall, net", f"round3({num(igross)} − {num(int_open)})")
    th = min(_dec(tier["tb_tile_height"]), H)
    inp["tb_room"][f"tile_height{sfx}"] = float(th)
    if th < _dec(idr[1]):
        tded = S("Tiled part of the T&B door", f"{num(idr[0])} × {num(th)}")
    else:
        tded = tdoor
    tbt = S("Toilet and bath wall tiles", f"round3(max(0, 2 × ({num(tbl)} + {num(tbw)}) × {num(th)} − {num(tded)}) × {toilets})")
    ftile = S("Floor finish area", f"round3({num(fa)} − {num(opening)})")
    q.update(footprint=fp, floor_area=fa, roof_area=ra, roof_plan=rp, windows=win, exterior_wall=ext,
             interior_wall=intw, tb_wall_tile=tbt, floor_tile=ftile, doors_count=Decimal(2 + n_int),
             exterior_wall_gross=egross, wall_framing_exterior=egross, wall_framing_interior=igross)

    def vol(label, expr):
        return S(label, f"round3(({expr}) ÷ 27)" if units == "imperial" else f"round3({expr})")

    reb = pb.get("rebar_kg_per_m3", {})
    rebar_parts = []
    if kind == "rc_frame_masonry":
        f_, c_ = inp["footing"], inp["column"]
        vf = vol("Footings", f"{int(cols)} × {num(f_[f'l{sfx}'])} × {num(f_[f'w{sfx}'])} × {num(f_[f't{sfx}'])}")
        vc = vol("Columns", f"{int(cols)} × {num(c_[f'b{sfx}'])} × {num(c_[f'h{sfx}'])} × {num(ch)}")
        tb_, rb_ = inp["tie_beam"], inp["roof_beam"]
        vt = vol("Tie beams", f"{num(beam_total)} × {num(tb_[f'b{sfx}'])} × {num(tb_[f'd{sfx}'])}")
        vr = vol("Roof beams", f"{num(beam_total)} × {num(rb_[f'b{sfx}'])} × {num(rb_[f'd{sfx}'])}")
        frame = S("RC frame concrete", f"{num(vf)} + {num(vc)} + {num(vt)} + {num(vr)}")
        sog = vol("Slab on grade", f"{num(fp)} × {num(tier['slab_on_grade_t'])}")
        q.update(footings=vf, columns=vc, tie_beams=vt, roof_beams=vr, frame_concrete=frame, slab_on_grade=sog, lintels=lint)
        rebar_parts += [("footings", vf), ("columns", vc), ("tie_beams", vt), ("roof_beams", vr)]
        total_c = [frame, sog, lint]
        if st > 1:
            fb_ = inp["floor_beam"]
            vfb = vol("2nd floor beams", f"{num(beam_total)} × {num(fb_[f'b{sfx}'])} × {num(fb_[f'd{sfx}'])}")
            ss = vol("Suspended slab", f"({num(fp)} − {num(opening)}) × {num(tier['suspended_slab_t'])}")
            ssa = S("Suspended slab area", f"round3({num(fp)} − {num(opening)})")
            sfl = S("Suspended floor", f"{num(ss)} + {num(vfb)}")
            s = inp["stairs"]
            going = S("Stair going", f"({num(nr)} − 1) × {num(s[f'tread{sfx}'])}")
            incl = S("Stair inclined length", f"sqrt({num(going)} × {num(going)} + {num(rise)} × {num(rise)})")
            sv = vol("RC stairs", f"{num(incl)} × {num(s[f'width{sfx}'])} × {num(s[f'waist{sfx}'])} + ({num(nr)} − 1) × ({num(rise)} ÷ {num(nr)}) × {num(s[f'tread{sfx}'])} ÷ 2 × {num(s[f'width{sfx}'])}")
            q.update(floor_beams=vfb, suspended_slab=ss, suspended_slab_area=ssa, suspended_floor=sfl, stairs=sv)
            rebar_parts += [("floor_beams", vfb), ("suspended_slab", ss), ("stairs", sv)]
            total_c += [sfl, sv]
        rebar_parts += [("slab_on_grade", sog), ("lintels", lint)]
        if roof["type"] == "flat":
            rs = vol("Flat roof slab", f"{num(rp)} × {num(tier['roof_slab_t'])}")
            q["roof_slab"] = rs
            total_c.append(rs)
            rebar_parts.append(("roof_slab", rs))
        S("Concrete, all", " + ".join(num(x) for x in total_c))
        par = Decimal(0)
        if roof["type"] == "flat":
            par = S("Parapet wall area", f"round3({num(per)} × {num(rules['parapet_height'])})")
            q["parapet_wall"] = par
        faces = inp["factors"]["plaster_faces_exterior"]
        pl = S("Plaster", f"round3({faces} × {num(ext)} + 2 × {num(intw)} + 2 × {num(par)})")
        ce = S("Ceiling", f"round3({num(rp)} + {num(fp)} × ({st} − 1))")
        pt = S("Paint", f"{num(pl)} + {num(ce)}")
        S("Masonry units, exterior (pcs)", f"ceil({num(ext)} × {num(inp['factors']['masonry_units_exterior'])})")
        S("Masonry units, interior (pcs)", f"ceil({num(intw)} × {num(inp['factors']['masonry_units_interior'])})")
        q.update(plaster=pl, ceiling=ce, paint=pt)
    elif kind == "wood_frame":
        fnd = facts.get("foundation", dfl["foundation"])
        inp["foundation"] = fnd
        sfp = tier["strip_footing"]
        inp["strip_footing"] = {f"length{sfx}": float(per), f"b{sfx}": sfp["b"], f"d{sfx}": sfp["d"]}
        sfv = vol("Strip footings", f"{num(per)} × {num(sfp['b'])} × {num(sfp['d'])}")
        q["strip_footings"] = sfv
        rebar_parts.append(("strip_footings", sfv))
        conc = [sfv]
        fwh = {"slab": rules.get("stem_wall_height", 0), "crawlspace": rules["crawl_wall_height"],
               "basement": rules["basement_wall_height"]}[fnd]
        if fwh:
            inp["foundation_wall"] = {f"height{sfx}": fwh, f"t{sfx}": tier["foundation_wall_t"]}
            fwv = vol("Foundation walls", f"{num(per)} × {num(fwh)} × {num(tier['foundation_wall_t'])}")
            q["foundation_walls"] = fwv
            q["dampproofing"] = S("Damp-proofing", f"round3({num(per)} × {num(fwh)})")
            rebar_parts.append(("foundation_walls", fwv))
            conc.append(fwv)
        if fnd in ("slab", "basement"):
            inp[f"slab_on_grade_t{sfx}"] = tier["slab_on_grade_t"]
            sog = vol("Slab", f"{num(fp)} × {num(tier['slab_on_grade_t'])}")
            q["slab_on_grade"] = sog
            rebar_parts.append(("slab_on_grade", sog))
            conc.append(sog)
        if fnd == "basement":
            dp, ws = rules["basement_excavation_depth"], rules["excavation_working_space"]
            inp["excavation"] = {f"depth{sfx}": dp, f"working_space{sfx}": ws}
            q["excavation"] = vol("Basement excavation", f"({num(L)} + 2 × {num(ws)}) × ({num(W)} + 2 × {num(ws)}) × {num(dp)}")
        S("Concrete, all", " + ".join(num(x) for x in conc))
        framed = st - 1 + (1 if fnd in ("basement", "crawlspace") else 0)
        if framed:
            q["floor_framing"] = S("Floor framing", f"round3({num(fp)} × {framed} − {num(opening)})")
        inp["factors"]["studs_per_length"] = rules["studs_per_length"]
        S("Studs (pcs)", f"ceil(({num(per)} × {st} + {num(int_len)}) × {num(rules['studs_per_length'])})")
        ce = S("Interior ceiling", f"round3({num(fp)} × {st})")
        dw = S("Drywall", f"round3({num(ext)} + 2 × {num(intw)} + {num(ce)})")
        q.update(siding=ext, wall_insulation=ext, ceiling_insulation=fp, ceiling=ce, drywall=dw, paint=dw, soffit=eaves,
                 sheathing=egross)
    else:  # framed_veneer
        r = tier["raft"]
        inp["raft"] = {f"slab_t{sfx}": r["slab_t"], f"edge_length{sfx}": float(per), f"edge_b{sfx}": r["edge_b"],
                       f"edge_d{sfx}": r["edge_d"]}
        raft = vol("Raft slab with edge beams", f"{num(fp)} × {num(r['slab_t'])} + {num(per)} × {num(r['edge_b'])} × {num(r['edge_d'])}")
        q["raft_slab"] = raft
        rebar_parts.append(("raft_slab", raft))
        q["wall_frames"] = S("Wall frames", f"round3({num(egross)} + {num(igross)})")
        if st > 1:
            q["floor_framing"] = S("Upper floor framing", f"round3({num(fp)} − {num(opening)})")
        inp["factors"]["bricks_per_area"] = rules["bricks_per_area"]
        S("Bricks (pcs)", f"ceil({num(ext)} × {num(rules['bricks_per_area'])})")
        ce = S("Interior ceiling", f"round3({num(fp)} × {st})")
        pbd = S("Plasterboard", f"round3({num(ext)} + 2 × {num(intw)} + {num(ce)})")
        q.update(brick_veneer=ext, wall_insulation=ext, ceiling_insulation=fp, ceiling=ce, plasterboard=pbd, paint=pbd,
                 soffit=eaves)
    inp["factors"]["rebar"] = {k: reb[k] for k, _ in rebar_parts if k in reb}
    if rebar_parts:
        S("Rebar (rule of thumb)", "round3(" + " + ".join(f"{num(v)} × {num(reb[k])}" for k, v in rebar_parts if k in reb) + ")")

    # ------------------------------------------------ BOQ
    pr = prices(cc, tier_name)
    ref = _dec(rules.get("lot_reference_floor_area", 0))
    lot_min = _dec(rules.get("lot_min_qty", 1))
    hrs = _dec(pb.get("hours_per_day", 8))
    daily = {}
    for t, rate in pb["labor"]["rates"].items():
        daily[t] = calc(f"round2({num(rate)} × {num(hrs)})") if pb["labor"]["rate_basis"] == "hourly" else _dec(rate)
    lines = {}
    labor_amounts = {}
    phase_days: dict[str, Decimal] = {}
    for it in pb["items"]:
        if st < it.get("storeys_min", 1):
            continue
        w = it.get("when")
        if (w == "no_sewer" and sewer) or (w == "sewer" and not sewer) or (w == "flat_roof" and roof["type"] != "flat"):
            continue
        if w and w.startswith("foundation:") and inp.get("foundation") != w.split(":", 1)[1]:
            continue
        if it.get("systems") and sysid not in it["systems"]:
            continue
        code = it["code"]
        if code not in pr:
            continue
        unit, price = pr[code]
        b = it["basis"]
        if b == "lot":
            qty = Decimal(1)
        elif b == "lot_scaled":
            sc = S(f"{code}: lot quantity", f"round3({num(fa)} ÷ {num(ref)})")
            qty = sc if sc > lot_min else lot_min
        elif b == "lot_per_door":
            sc = S(f"{code}: lot quantity", f"round3({2 + n_int} ÷ {num(rules['lot_reference_doors'])})")
            qty = sc if sc > lot_min else lot_min
        elif b == "per_toilet":
            qty = Decimal(toilets)
        else:
            if b not in q:
                continue
            qty = q[b]
        amt = S(f"{code}: amount", f"round2({num(qty)} × {num(price)})")
        lines[code] = amt
        inp.setdefault("prices", {})[code] = float(price)
        lab = it.get("labor")
        if lab:
            crew = " + ".join(f"{n} × {num(daily[t])}" for t, n in lab["crew"].items())
            if "driver" in lab:
                dq = q[lab["driver"]]
                days = S(f"{code}: crew-days", f"round3({num(dq)} ÷ {num(lab['rate'])})")
            elif "crew_days" in lab:
                days = S(f"{code}: crew-days", f"round3({num(lab['crew_days'])} × {num(qty)})")
            else:
                days = S(f"{code}: crew-days", f"round3({num(qty)} ÷ {num(lab['rate'])})")
            labor_amounts[code] = S(f"{code}: labor", f"round2({num(days)} × ({crew}))")
            phase_days[it["phase"]] = phase_days.get(it["phase"], Decimal(0)) + days
    direct = S("Direct cost", " + ".join(num(v) for v in lines.values()))
    mk = pb["markups"]
    gr = S("General requirements", f"round2({num(direct)} × {num(mk['general_requirements_pct'])} ÷ 100)")
    s1 = S("Subtotal after general requirements", f"{num(direct)} + {num(gr)}")
    ohp = S("Overhead and profit", f"round2({num(s1)} × {num(mk['overhead_profit_pct'])} ÷ 100)")
    s2 = S("Subtotal after overhead and profit", f"{num(s1)} + {num(ohp)}")
    cont = S("Contingency", f"round2({num(s2)} × {num(mk['contingency_pct'])} ÷ 100)")
    s3 = S("Subtotal before tax", f"{num(s2)} + {num(cont)}")
    tax = S(f"Tax ({mk['tax_name']})", f"round2({num(s3)} × {num(mk['tax_pct'])} ÷ 100)")
    ct = S("Construction total", f"{num(s3)} + {num(tax)}")
    fees = [S(f"Fee: {f['code']}", f"round2({num(ct)} × {num(f['default_pct'])} ÷ 100)") for f in pb["fees"]]
    fee_total = S("Fees total", " + ".join(num(x) for x in fees))
    furn = S("Furniture (playbook package, final price)", num(pb["furniture"][tier_name][furnished]))
    pt = S("Project total", f"{num(ct)} + {num(furn)} + {num(fee_total)}")
    labor_total = S("Labor total", " + ".join(num(v) for v in labor_amounts.values()))
    S("Materials total", f"{num(direct)} − {num(labor_total)}")
    sch = pb["schedule"]
    wd = Decimal(0)
    for ph in cm["phases"]:
        if ph["id"] in sch["fixed_days"]:
            wd += _dec(sch["fixed_days"][ph["id"]])
        elif ph["id"] in phase_days:
            wd += S(f"Working days, {ph['id']}", f"ceil({num(phase_days[ph['id']])} ÷ {sch['crews'].get(ph['id'], 1)})")
    wdays = S("Working days, total", num(wd))
    cal = S("Calendar days", f"ceil({num(wdays)} × 7 ÷ {pb['working_days_per_week']})")
    inp["markups"] = {k: mk[k] for k in ("general_requirements_pct", "overhead_profit_pct", "contingency_pct", "tax_pct")}
    price_block = inp.pop("prices")
    inp[f"prices_{pb['currency'].lower()}"] = {f"{c}_{pr[c][0]}": v for c, v in price_block.items()}

    def f3(x):
        return float(x)
    exq = {}
    vkey = {"m2": "m2", "ft2": "ft2", "m3": "m3", "yd3": "yd3"}
    for k in ("footings", "columns", "tie_beams", "roof_beams", "floor_beams", "frame_concrete", "slab_on_grade",
              "suspended_slab", "stairs", "roof_slab", "strip_footings", "foundation_walls", "raft_slab", "excavation"):
        if k in q:
            exq[f"{k}_{vu}"] = f3(q[k])
    for k in ("exterior_wall", "interior_wall", "roof_plan", "roof_area", "ceiling", "floor_tile", "tb_wall_tile", "paint",
              "plaster", "drywall", "plasterboard", "wall_frames", "floor_framing", "parapet_wall"):
        if k in q:
            exq[f"{k}_{vkey[au]}"] = f3(q[k])
    exq[f"eaves_{au}"] = f3(eaves)
    exq["window_ratio_pct"] = f3(calc(f"round3({num(win)} ÷ {num(fa)} × 100)"))
    h.steps.append({"label": "Window ratio %", "expr": f"round3({num(win)} ÷ {num(fa)} × 100)", "value": num(exq["window_ratio_pct"])})
    return {
        "id": cid, "level": level, "country": cc, "title": title, "facts": facts, "input": inp,
        "hand_calc": h.steps,
        "expected_quantities": exq,
        "expected_lines": {k: f3(v) for k, v in lines.items()},
        "expected_labor": {k: f3(v) for k, v in labor_amounts.items()},
        "expected_cost": {"direct_cost": f3(direct), "general_requirements": f3(gr), "subtotal_after_gr": f3(s1),
                          "overhead_profit": f3(ohp), "subtotal_after_ohp": f3(s2), "contingency": f3(cont),
                          "subtotal_before_vat": f3(s3), "vat": f3(tax), "construction_total": f3(ct),
                          "fees_total": f3(fee_total), "furniture": f3(furn), "project_total": f3(pt),
                          "labor_total": f3(labor_total)},
        "expected_schedule": {"working_days": int(wdays), "calendar_days": int(cal)},
    }


CASES = [
    ("GH-02", 1, "AU", {"country": "AU", "length": 10, "width": 12, "finish": "standard", "furnished": "basic", "bedrooms": 3, "toilets": 2},
     "Australia: 10 x 12 m brick veneer bungalow, standard"),
    ("GH-03", 1, "CA", {"country": "CA", "length": 10, "width": 12, "finish": "standard", "bedrooms": 3, "toilets": 2},
     "Canada: 10 x 12 m wood-frame bungalow on a full basement, standard"),
    ("GH-04", 1, "US", {"country": "US", "length": 30, "width": 40, "finish": "standard", "bedrooms": 3, "toilets": 2},
     "United States: 30 x 40 ft wood-frame bungalow on slab, standard (imperial)"),
    ("GH-05", 1, "AE", {"country": "AE", "length": 12, "width": 12, "finish": "standard", "furnished": "full", "bedrooms": 3, "toilets": 3},
     "UAE: 12 x 12 m RC villa with flat roof, standard"),
    ("GH-06", 1, "IT", {"country": "IT", "length": 10, "width": 10, "finish": "standard", "bedrooms": 2, "toilets": 1},
     "Italy: 10 x 10 m seismic RC bungalow with clay-tile roof, standard"),
    ("GH-07", 2, "PH", {"country": "PH", "length": 8, "width": 8, "storeys": 2, "finish": "standard", "bedrooms": 3, "toilets": 2},
     "Philippines: 8 x 8 m two-storey RC house, standard"),
    ("GH-08", 2, "AU", {"country": "AU", "length": 8, "width": 10, "storeys": 2, "finish": "standard", "bedrooms": 4, "toilets": 2},
     "Australia: 8 x 10 m two-storey brick veneer house, standard"),
    ("GH-09", 2, "CA", {"country": "CA", "length": 8, "width": 10, "storeys": 2, "finish": "economy", "bedrooms": 3, "toilets": 2},
     "Canada: 8 x 10 m two-storey wood-frame house on a full basement, economy"),
    ("GH-10", 2, "US", {"country": "US", "length": 28, "width": 32, "storeys": 2, "finish": "standard", "bedrooms": 4, "toilets": 3},
     "United States: 28 x 32 ft two-storey wood-frame house on slab, standard (imperial)"),
    ("GH-11", 2, "AE", {"country": "AE", "length": 10, "width": 12, "storeys": 2, "finish": "premium", "bedrooms": 4, "toilets": 4},
     "UAE: 10 x 12 m two-storey RC villa with flat roof, premium"),
    ("GH-12", 2, "IT", {"country": "IT", "length": 8, "width": 10, "storeys": 2, "finish": "standard", "bedrooms": 3, "toilets": 2},
     "Italy: 8 x 10 m two-storey seismic RC house, standard"),
]


def main():
    out = {"_note": ("Golden house tests GH-02 to GH-12 (GH-01 is in golden_house.json). Each case has an independent "
                     "hand calculation (hand_calc) written by scripts/hand_calc_houses.py, which does not use the "
                     "ARIA engine. Rounding: quantities 3 decimals, money 2 decimals, ROUND_HALF_UP, round each "
                     "money line then sum. Prices are SAMPLE — not market rates. Labor, fees, furniture and the "
                     "schedule use the shipped playbook data."),
           "cases": [case(*c) for c in CASES]}
    p = ROOT / "test_cases" / "golden_house_levels.json"
    p.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("wrote", p, len(out["cases"]), "cases")


if __name__ == "__main__":
    main()
