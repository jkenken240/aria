"""House quantity takeoff. All math is here (tested), never in the AI.

Rules (shown in every report):
- Each quantity is rounded to 3 decimals (ROUND_HALF_UP). Sums and later steps use the rounded values shown,
  so every line can be checked by hand.
- Metric: m, m2, m3. Imperial: ft, ft2; concrete and excavation in yd3 (ft3 / 27).
- Piece counts (CHB, bricks, studs) are rounded UP to whole pieces.
"""
from __future__ import annotations

import math
from decimal import ROUND_CEILING, Decimal

from ..calcs.common import ARIAError, fmt, r3
from .assume import AREA_UNIT, LEN_UNIT, VOL_UNIT, D

ALIASES_UNIT = {"%": "pct"}


class Q:
    def __init__(self, units: str):
        self.units = units
        self.lu, self.au, self.vu = LEN_UNIT[units], AREA_UNIT[units], VOL_UNIT[units]
        self.items: dict[str, dict] = {}

    def add(self, key, name, value, unit, formula, group):
        v = Decimal(str(r3(value)))
        self.items[key] = {"key": key, "name": name, "value": float(v), "unit": unit, "formula": formula,
                           "group": group, "_d": v}
        return v

    def count(self, key, name, value, unit, formula, group):
        """Round UP to whole pieces (after rounding the area to 3 decimals)."""
        v = Decimal(value).to_integral_value(rounding=ROUND_CEILING)
        self.items[key] = {"key": key, "name": name, "value": int(v), "unit": unit, "formula": formula,
                           "group": group, "_d": v}
        return v

    def vol(self, x):
        """A volume computed from lengths: m3 stays, ft3 -> yd3."""
        return x / 27 if self.units == "imperial" else x

    def vtxt(self, expr):
        return f"({expr}) / 27" if self.units == "imperial" else expr

    def get(self, key, default=None):
        it = self.items.get(key)
        return it["_d"] if it else default

    def flat(self) -> dict:
        out = {}
        for k, it in self.items.items():
            suf = ALIASES_UNIT.get(it["unit"], it["unit"]).replace("/", "_per_")
            out[k if (suf in ("", "lot") or k.endswith("_" + suf)) else f"{k}_{suf}"] = it["value"]
        return out

    def public(self) -> list[dict]:
        return [{k: v for k, v in it.items() if k != "_d"} for it in self.items.values()]


def g(a, path, default=None, required=True):
    cur = a
    for p in path.split("."):
        if not isinstance(cur, dict) or p not in cur or cur[p] is None:
            if required and default is None:
                raise ARIAError(f"missing assumption '{path}'")
            return default
        cur = cur[p]
    return cur


def takeoff(a: dict) -> Q:
    units = a.get("units", "metric")
    q = Q(units)
    lu, au, vu = q.lu, q.au, q.vu
    kind = a.get("system_kind", "rc_frame_masonry")
    L, W, H = D(g(a, "length")), D(g(a, "width")), D(g(a, "height"))
    storeys = int(a.get("storeys", 1))
    for nm, v in (("length", L), ("width", W), ("height", H)):
        if v <= 0:
            raise ARIAError(f"dimension must be greater than zero: {nm} = {fmt(float(v))} {lu}")

    # ---------------------------------------------------------------- geometry
    G = "Geometry"
    fp = q.add("footprint", "Footprint area", L * W, au, f"{fmt(float(L))} × {fmt(float(W))}", G)
    fa = q.add("floor_area", "Floor area (all floors)", fp * storeys, au, f"{fmt(float(fp))} × {storeys} storey(s)", G)
    per = D(g(a, "exterior_wall.perimeter", required=False) or 2 * (L + W))
    q.add("perimeter", "Perimeter", per, lu, f"2 × ({fmt(float(L))} + {fmt(float(W))})", G)
    rt = g(a, "roof.type", "gable")
    slope = float(g(a, "roof.slope_deg", 0, required=False) or 0)
    oh = D(g(a, "roof.overhang", 0, required=False) or 0)
    if oh < 0:
        raise ARIAError("roof overhang must not be negative")
    if not 0 <= slope < 60:
        raise ARIAError("roof slope must be between 0 and 60 degrees")
    rp = q.add("roof_plan", "Roof plan area", (L + 2 * oh) * (W + 2 * oh), au,
               f"({fmt(float(L))} + 2 × {fmt(float(oh))}) × ({fmt(float(W))} + 2 × {fmt(float(oh))})", G)
    cos = Decimal(repr(math.cos(math.radians(slope))))
    q.add("roof_area", "Roof area (sloped)", rp / cos, au,
          f"{fmt(float(rp))} / cos({fmt(slope)}°)" + (" (hip roof: same slope on all sides, same area rule)" if rt == "hip" else ""), G)
    eaves = q.add("eaves", "Eaves (overhang) area", rp - fp, au, f"{fmt(float(rp))} − {fmt(float(fp))}", G)

    # openings and walls
    win = D(g(a, "openings.windows", 0, required=False) or 0)
    q.add("windows", "Window area", win, au, "from the door and window schedule", G)
    q.add("window_ratio", "Window area / floor area", win / fa * 100, "%", f"{fmt(float(win))} / {fmt(float(fa))} × 100", G)
    nid = int(g(a, "openings.interior_doors.count", 0, required=False) or 0)
    q.add("doors_count", "Doors (main + service + interior)", 2 + nid, "pcs", f"1 + 1 + {nid}", G)
    ext_open = D(g(a, "exterior_wall.openings", 0, required=False) or 0)
    int_len = D(g(a, "interior_wall.length", 0, required=False) or 0)
    int_open = D(g(a, "interior_wall.openings", 0, required=False) or 0)
    egross = q.add("exterior_wall_gross", "Exterior wall area, gross", per * H * storeys, au,
                   f"{fmt(float(per))} × {fmt(float(H))} × {storeys}", "Walls")
    ext = q.add("exterior_wall", "Exterior wall area, net of openings", egross - ext_open, au,
                f"{fmt(float(egross))} − {fmt(float(ext_open))}", "Walls")
    igross = q.add("interior_wall_gross", "Interior wall area, gross", int_len * H, au,
                   f"{fmt(float(int_len))} × {fmt(float(H))}", "Walls")
    intw = q.add("interior_wall", "Interior wall area, net of openings", igross - int_open, au,
                 f"{fmt(float(igross))} − {fmt(float(int_open))}", "Walls")
    if ext < 0 or intw < 0:
        raise ARIAError("wall openings are larger than the wall area; check the door and window sizes")

    # stairs geometry (2 storeys)
    opening = Decimal(0)
    if storeys > 1:
        n = int(g(a, "stairs.risers"))
        tread, sw = D(g(a, "stairs.tread")), D(g(a, "stairs.width"))
        going = (n - 1) * tread
        opening = q.add("stair_opening", "Stair opening in the upper floor", sw * going, au,
                        f"{fmt(float(sw))} × ({n} − 1) × {fmt(float(tread))}", G)

    # finishes common to all systems
    tbl, tbw = D(g(a, "tb_room.l", 0, required=False) or 0), D(g(a, "tb_room.w", 0, required=False) or 0)
    th = D(g(a, "tb_room.tile_height", 0, required=False) or 0)
    tdoor = D(g(a, "tb_room.door", 0, required=False) or 0)
    toilets = int(a.get("toilets", 1 if tbl else 0))
    one = 2 * (tbl + tbw) * th - tdoor
    q.add("tb_wall_tile", "Toilet and bath wall tiles", max(Decimal(0), one) * toilets, au,
          f"{toilets} × (2 × ({fmt(float(tbl))} + {fmt(float(tbw))}) × {fmt(float(th))} − {fmt(float(tdoor))})", "Finishes")
    q.add("floor_tile", "Floor finish area", fa - opening, au,
          f"{fmt(float(fa))}" + (f" − {fmt(float(opening))} stair opening" if opening else ""), "Finishes")

    if kind == "rc_frame_masonry":
        _rc(q, a, L, W, H, storeys, fp, fa, per, rp, ext, intw, opening)
    elif kind == "wood_frame":
        _wood(q, a, L, W, H, storeys, fp, fa, per, ext, intw, egross, igross, int_len, opening, eaves)
    elif kind == "framed_veneer":
        _veneer(q, a, L, W, H, storeys, fp, fa, per, ext, intw, egross, igross, opening, eaves)
    else:
        raise ARIAError(f"unknown construction system kind '{kind}'")
    q.add("walls_per_floor", "Wall area (exterior + interior, net) per floor area", (ext + intw) / fa, "ratio",
          f"({fmt(float(ext))} + {fmt(float(intw))}) / {fmt(float(fa))}", "Checks")
    return q


def _rebar(q: Q, a: dict, members: list[str]):
    f = a.get("factors", {}).get("rebar", {})
    total = Decimal(0)
    parts = []
    for m in members:
        v = q.get(m)
        if v is None or m not in f:
            continue
        k = D(f[m])
        total += v * k
        parts.append(f"{fmt(float(v))} × {fmt(float(k))}")
    if parts:
        unit = "kg" if q.units == "metric" else "lb"
        q.add("rebar", "Reinforcing steel (rule of thumb per member)", total, unit,
              " + ".join(parts) + f"  ({unit} per {q.vu} by member type, editable)", "Structure")


def _rc(q: Q, a, L, W, H, storeys, fp, fa, per, rp, ext, intw, opening):
    S, lu, au, vu = "Structure", q.lu, q.au, q.vu
    fo = a["footing"]
    n, l, w, t = int(fo["count"]), D(fo["l"]), D(fo["w"]), D(fo["t"])
    vf = q.add("footings", "Footings", q.vol(n * l * w * t), vu, q.vtxt(f"{n} × {fmt(float(l))} × {fmt(float(w))} × {fmt(float(t))}"), S)
    co = a["column"]
    cn, cb, chh, cht = int(co["count"]), D(co["b"]), D(co["h"]), D(co["height"])
    vc = q.add("columns", "Columns", q.vol(cn * cb * chh * cht), vu,
               q.vtxt(f"{cn} × {fmt(float(cb))} × {fmt(float(chh))} × {fmt(float(cht))}"), S)
    parts = [vf, vc]
    names = ["footings", "columns"]
    beams = [("tie_beams", "tie_beam", "Tie beams"), ("roof_beams", "roof_beam", "Roof beams")]
    if storeys > 1:
        beams.insert(1, ("floor_beams", "floor_beam", "2nd floor beams"))
    for key, path, name in beams:
        bm = a[path]
        bl, bb, bd = D(bm["total_length"]), D(bm["b"]), D(bm["d"])
        v = q.add(key, name, q.vol(bl * bb * bd), vu, q.vtxt(f"{fmt(float(bl))} × {fmt(float(bb))} × {fmt(float(bd))}"), S)
        if key != "floor_beams":
            parts.append(v)
            names.append(key)
    frame = q.add("frame_concrete", "RC frame concrete (footings + columns + tie beams + roof beams)", sum(parts), vu,
                  " + ".join(fmt(float(p)) for p in parts), S)
    sog_t = D(a["slab_on_grade_t"])
    sog = q.add("slab_on_grade", "Slab on grade", q.vol(fp * sog_t), vu, q.vtxt(f"{fmt(float(fp))} × {fmt(float(sog_t))}"), S)
    lint = q.add("lintels", "Lintels and stiffeners", D(a.get("lintels", 0) or 0), vu, "from the assumptions", S)
    total = frame + sog + lint
    tparts = ["frame", "slab on grade", "lintels"]
    if storeys > 1:
        st = D(a["suspended_slab"]["t"])
        ss = q.add("suspended_slab", "Suspended slab (2nd floor)", q.vol((fp - opening) * st), vu,
                   q.vtxt(f"({fmt(float(fp))} − {fmt(float(opening))}) × {fmt(float(st))}"), S)
        fb = q.get("floor_beams")
        q.add("suspended_slab_area", "Suspended slab area (2nd floor)", fp - opening, au,
              f"{fmt(float(fp))} − {fmt(float(opening))}", S)
        sf = q.add("suspended_floor", "Suspended floor (slab + 2nd floor beams)", ss + fb, vu,
                   f"{fmt(float(ss))} + {fmt(float(fb))}", S)
        s = a["stairs"]
        nr, rise, tread, sw, waist = int(s["risers"]), D(s["rise"]), D(s["tread"]), D(s["width"]), D(s["waist"])
        riser = rise / nr
        going = (nr - 1) * tread
        incl = Decimal(repr(math.sqrt(float(going * going + rise * rise))))
        sv = q.add("stairs", "RC stairs (waist slab + steps)",
                   q.vol(incl * sw * waist + (nr - 1) * riser * tread / 2 * sw), vu,
                   q.vtxt(f"√({fmt(float(going))}² + {fmt(float(rise))}²) × {fmt(float(sw))} × {fmt(float(waist))} + "
                          f"({nr} − 1) × ({fmt(float(rise))} / {nr}) × {fmt(float(tread))} / 2 × {fmt(float(sw))}"), S)
        total += sf + sv
        tparts += ["suspended floor", "stairs"]
    if a.get("roof", {}).get("type") == "flat" and a.get("roof_slab"):
        rt = D(a["roof_slab"]["t"])
        rs = q.add("roof_slab", "Flat roof slab", q.vol(rp * rt), vu, q.vtxt(f"{fmt(float(rp))} × {fmt(float(rt))}"), S)
        total += rs
        tparts.append("roof slab")
    q.add("concrete_total", "Concrete, all", total, vu, " + ".join(tparts), S)

    # formwork (contact area), for checks and the materials sheet
    F = "Formwork"
    fw = [q.add("formwork_footings", "Formwork, footing sides", 2 * (l + w) * t * n, au,
                f"2 × ({fmt(float(l))} + {fmt(float(w))}) × {fmt(float(t))} × {n}", F),
          q.add("formwork_columns", "Formwork, columns", 2 * (cb + chh) * cht * cn, au,
                f"2 × ({fmt(float(cb))} + {fmt(float(chh))}) × {fmt(float(cht))} × {cn}", F)]
    tb = a["tie_beam"]
    fw.append(q.add("formwork_tie_beams", "Formwork, tie beam sides", 2 * D(tb["d"]) * D(tb["total_length"]), au,
                    f"2 × {fmt(tb['d'])} × {fmt(tb['total_length'])}", F))
    rb = a["roof_beam"]
    fw.append(q.add("formwork_roof_beams", "Formwork, roof beams (bottom + 2 sides)",
                    (D(rb["b"]) + 2 * D(rb["d"])) * D(rb["total_length"]), au,
                    f"({fmt(rb['b'])} + 2 × {fmt(rb['d'])}) × {fmt(rb['total_length'])}", F))
    q.add("formwork_frame", "Formwork, RC frame", sum(fw), au, " + ".join(fmt(float(x)) for x in fw), F)
    q.add("formwork_per_concrete", "Formwork per m3 of frame concrete" if q.units == "metric" else "Formwork per yd3 of frame concrete",
          sum(fw) / frame, f"{au}/{vu}", f"{fmt(float(sum(fw)))} / {fmt(float(frame))}", "Checks")
    _rebar(q, a, ["footings", "columns", "tie_beams", "roof_beams", "floor_beams", "suspended_slab", "stairs",
                  "slab_on_grade", "lintels", "roof_slab"])

    # walls, plaster, ceiling, paint
    M = "Walls"
    fac = a.get("factors", {})
    ue, ui = D(fac.get("masonry_units_exterior", 12.5)), D(fac.get("masonry_units_interior", 12.5))
    q.count("chb_exterior", "Masonry units, exterior walls", ext * ue, "pcs", f"{fmt(float(ext))} × {fmt(float(ue))}, rounded up", M)
    q.count("chb_interior", "Masonry units, interior walls", intw * ui, "pcs", f"{fmt(float(intw))} × {fmt(float(ui))}, rounded up", M)
    faces = int(fac.get("plaster_faces_exterior", 2))
    par = Decimal(0)
    if a.get("parapet") and a["parapet"].get("height"):
        ph = D(a["parapet"]["height"])
        par = q.add("parapet_wall", "Parapet wall area", per * ph, au, f"{fmt(float(per))} × {fmt(float(ph))}", M)
    pl = q.add("plaster", "Plaster", faces * ext + 2 * intw + 2 * par, au,
               f"{faces} × {fmt(float(ext))} + 2 × {fmt(float(intw))}" + (f" + 2 × {fmt(float(par))}" if par else ""), M)
    ce = q.add("ceiling", "Ceiling area (interior + eaves soffit)", rp + fp * (storeys - 1), au,
               f"{fmt(float(rp))}" + (f" + {fmt(float(fp))} × {storeys - 1}" if storeys > 1 else "") + " (roof plan area)", "Finishes")
    q.add("paint", "Paint area (plastered walls + ceiling)", pl + ce, au, f"{fmt(float(pl))} + {fmt(float(ce))}", "Finishes")
    q.add("concrete_per_floor", "Concrete per floor area", total / fa, f"{vu}/{au}", f"{fmt(float(total))} / {fmt(float(fa))}", "Checks")


def _wood(q: Q, a, L, W, H, storeys, fp, fa, per, ext, intw, egross, igross, int_len, opening, eaves):
    S, lu, au, vu = "Structure", q.lu, q.au, q.vu
    sf = a["strip_footing"]
    sl, sb, sd = D(sf["length"]), D(sf["b"]), D(sf["d"])
    total = q.add("strip_footings", "Strip footings", q.vol(sl * sb * sd), vu,
                  q.vtxt(f"{fmt(float(sl))} × {fmt(float(sb))} × {fmt(float(sd))}"), S)
    parts = ["strip footings"]
    members = ["strip_footings"]
    fw = a.get("foundation_wall")
    if fw and fw.get("height"):
        fh, ft = D(fw["height"]), D(fw["t"])
        total += q.add("foundation_walls", "Foundation walls", q.vol(per * fh * ft), vu,
                       q.vtxt(f"{fmt(float(per))} × {fmt(float(fh))} × {fmt(float(ft))}"), S)
        parts.append("foundation walls")
        members.append("foundation_walls")
        q.add("dampproofing", "Damp-proofing, outside of foundation walls", per * fh, au,
              f"{fmt(float(per))} × {fmt(float(fh))}", S)
    if a.get("slab_on_grade_t"):
        st = D(a["slab_on_grade_t"])
        total += q.add("slab_on_grade", "Slab on grade / basement floor", q.vol(fp * st), vu,
                       q.vtxt(f"{fmt(float(fp))} × {fmt(float(st))}"), S)
        parts.append("slab")
        members.append("slab_on_grade")
    ex = a.get("excavation")
    if ex and ex.get("depth"):
        ws, dp = D(ex.get("working_space", 0)), D(ex["depth"])
        q.add("excavation", "Basement excavation", q.vol((L + 2 * ws) * (W + 2 * ws) * dp), vu,
              q.vtxt(f"({fmt(float(L))} + 2 × {fmt(float(ws))}) × ({fmt(float(W))} + 2 × {fmt(float(ws))}) × {fmt(float(dp))}"), S)
    q.add("concrete_total", "Concrete, all", total, vu, " + ".join(parts), S)
    q.add("concrete_per_floor", "Concrete per floor area", total / fa, f"{vu}/{au}", f"{fmt(float(total))} / {fmt(float(fa))}", "Checks")
    _rebar(q, a, members)
    F = "Framing"
    q.add("wall_framing_exterior", "Exterior wall framing (gross wall area)", egross, au, f"{fmt(float(egross))}", F)
    q.add("wall_framing_interior", "Interior wall framing (gross wall area)", igross, au, f"{fmt(float(igross))}", F)
    framed = storeys - 1 + (1 if a.get("foundation") in ("basement", "crawlspace") else 0)
    if framed:
        q.add("floor_framing", "Floor framing (joists + subfloor)", fp * framed - opening, au,
              f"{fmt(float(fp))} × {framed} floor(s)" + (f" − {fmt(float(opening))} stair opening" if opening else ""), F)
    spl = D(a.get("factors", {}).get("studs_per_length", 1))
    q.count("studs", "Studs (incl. plates, corners, openings)", (per * storeys + int_len) * spl, "pcs",
            f"({fmt(float(per))} × {storeys} + {fmt(float(int_len))}) × {fmt(float(spl))}, rounded up", F)
    q.add("sheathing", "Wall sheathing and house wrap", egross, au, f"{fmt(float(egross))}", F)
    q.add("siding", "Exterior cladding / siding", ext, au, f"{fmt(float(ext))}", F)
    q.add("wall_insulation", "Exterior wall insulation", ext, au, f"{fmt(float(ext))}", F)
    q.add("ceiling_insulation", "Attic / ceiling insulation", fp, au, f"{fmt(float(fp))}", F)
    ce = q.add("ceiling", "Interior ceiling area", fp * storeys, au, f"{fmt(float(fp))} × {storeys}", "Finishes")
    q.add("soffit", "Eaves soffit and fascia (area)", eaves, au, f"{fmt(float(eaves))}", "Finishes")
    dw = q.add("drywall", "Drywall / plasterboard (walls + ceilings)", ext + 2 * intw + ce, au,
               f"{fmt(float(ext))} + 2 × {fmt(float(intw))} + {fmt(float(ce))}", "Finishes")
    q.add("paint", "Interior paint area (drywall)", dw, au, f"{fmt(float(dw))}", "Finishes")


def _veneer(q: Q, a, L, W, H, storeys, fp, fa, per, ext, intw, egross, igross, opening, eaves):
    S, au, vu = "Structure", q.au, q.vu
    r = a["raft"]
    t, el, eb, ed = D(r["slab_t"]), D(r["edge_length"]), D(r["edge_b"]), D(r["edge_d"])
    raft = q.add("raft_slab", "Raft slab with edge beams", q.vol(fp * t + el * eb * ed), vu,
                 q.vtxt(f"{fmt(float(fp))} × {fmt(float(t))} + {fmt(float(el))} × {fmt(float(eb))} × {fmt(float(ed))}"), S)
    q.add("concrete_total", "Concrete, all", raft, vu, "raft slab", S)
    q.add("concrete_per_floor", "Concrete per floor area", raft / fa, f"{vu}/{au}", f"{fmt(float(raft))} / {fmt(float(fa))}", "Checks")
    _rebar(q, a, ["raft_slab"])
    F = "Framing"
    q.add("wall_frames", "Wall frames (exterior + interior, gross area)", egross + igross, au,
          f"{fmt(float(egross))} + {fmt(float(igross))}", F)
    if storeys > 1:
        q.add("floor_framing", "Upper floor framing (joists + flooring sheets)", fp - opening, au,
              f"{fmt(float(fp))} − {fmt(float(opening))}", F)
    q.add("brick_veneer", "Brick veneer (exterior, net of openings)", ext, au, f"{fmt(float(ext))}", "Walls")
    bpa = D(a.get("factors", {}).get("bricks_per_area", 50))
    q.count("bricks", "Bricks", ext * bpa, "pcs", f"{fmt(float(ext))} × {fmt(float(bpa))}, rounded up", "Walls")
    q.add("wall_insulation", "Wall insulation batts", ext, au, f"{fmt(float(ext))}", F)
    q.add("ceiling_insulation", "Ceiling insulation batts", fp, au, f"{fmt(float(fp))}", F)
    ce = q.add("ceiling", "Interior ceiling area", fp * storeys, au, f"{fmt(float(fp))} × {storeys}", "Finishes")
    q.add("soffit", "Eaves lining (area)", eaves, au, f"{fmt(float(eaves))}", "Finishes")
    pb = q.add("plasterboard", "Plasterboard (walls + ceilings)", ext + 2 * intw + ce, au,
               f"{fmt(float(ext))} + 2 × {fmt(float(intw))} + {fmt(float(ce))}", "Finishes")
    q.add("paint", "Interior paint area (plasterboard)", pb, au, f"{fmt(float(pb))}", "Finishes")


__all__ = ["takeoff", "Q", "g"]
