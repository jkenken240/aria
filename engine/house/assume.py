"""Facts -> full list of typical assumptions (shown and editable BEFORE pricing).

A senior engineer does not ask for things that have a standard answer: ARIA fills every missing item from the
country playbook, labels it "TYPICAL — confirm with your engineer", and says what it assumed.
Only the floor size (length and width) and the country have no default.

`build(facts, overrides, lessons)` returns:
  assumptions  nested dict used by the takeoff (see takeoff.py)
  entries      flat editable list: path, label, value, unit, source (given / typical / edited / lesson), note
  defaults_used  plain sentences ("Roof type not given: assumed gable, the usual for PH.")
  conversions  unit conversions done on the user's numbers
"""
from __future__ import annotations

import math
import re
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from ..calcs.common import ARIAError, fmt, r3
from ..calcs.units import convert_value, norm_unit
from ..codes.profiles import normalize_country
from . import playbook as pbm
from .playbook import LABEL

FINISHES = ("economy", "standard", "premium")
FURNISHED = ("none", "basic", "full")
ROOF_TYPES = ("gable", "hip", "flat")
FOUNDATIONS = ("slab", "basement", "crawlspace")
LEN_UNIT = {"metric": "m", "imperial": "ft"}
AREA_UNIT = {"metric": "m2", "imperial": "ft2"}
VOL_UNIT = {"metric": "m3", "imperial": "yd3"}
TOP_FACTS = ("country", "units", "storeys", "building_type", "system", "finish", "furnished", "length", "width",
             "height", "bedrooms", "toilets", "kitchen", "roof_type", "slope_deg", "overhang", "roofing",
             "sewer_available", "foundation", "name", "area")


def D(x) -> Decimal:
    return Decimal(repr(float(x))) if isinstance(x, float) else Decimal(str(x))


def ceil_step(x, step) -> float:
    """Round x UP to the next multiple of step (3-decimal result)."""
    x, step = D(x), D(step)
    if step <= 0:
        return r3(x)
    n = (x / step).to_integral_value(rounding=ROUND_CEILING)
    return r3(n * step)


class Units:
    """Converts playbook values (written in the playbook's own units) to the estimate's units."""

    def __init__(self, native: str, target: str):
        self.native, self.target = native, target

    def _f(self, kind):
        if self.native == self.target:
            return 1.0
        frm = {"length": LEN_UNIT, "area": AREA_UNIT, "volume": VOL_UNIT}
        if kind in frm:
            return convert_value(1.0, frm[kind][self.native], frm[kind][self.target])
        if kind == "per_area":
            return 1.0 / self._f("area")
        if kind == "per_length":
            return 1.0 / self._f("length")
        if kind == "vol_per_area":
            return self._f("volume") / self._f("area")
        if kind == "mass_per_volume":
            m = {"metric": "kg", "imperial": "lb"}
            return convert_value(1.0, m[self.native], m[self.target]) / self._f("volume")
        raise ARIAError(f"unknown unit kind {kind}")

    def cv(self, v, kind="length"):
        if v is None:
            return None
        if isinstance(v, (list, tuple)):
            return [self.cv(x, kind) for x in v]
        return r3(float(v) * self._f(kind)) if self.native != self.target else float(v)


def _num(v, name, *, minimum=None, allow_zero=False, integer=False):
    if isinstance(v, bool) or v is None:
        raise ARIAError(f"{name} must be a number")
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ARIAError(f"{name} must be a number, got '{v}'")
    if not math.isfinite(x):
        raise ARIAError(f"{name} must be a finite number")
    if integer and not x.is_integer():
        raise ARIAError(f"{name} must be a whole number")
    if allow_zero:
        if x < 0:
            raise ARIAError(f"{name} must not be negative ({fmt(x)})")
    elif x <= 0:
        raise ARIAError(f"{name} must be greater than zero ({fmt(x)})")
    if minimum is not None and x < minimum:
        raise ARIAError(f"{name} must be at least {fmt(minimum)}")
    return int(x) if integer else x


def read_length(raw, name, target: str, conversions: list, *, allow_zero=False, notes: list | None = None):
    """'7 m' / {'value':7,'unit':'m'} / 7 (number in the target units) -> float in target units.
    A plain number is read in the estimate's unit, and a visible note says so (never silently)."""
    unit = LEN_UNIT[target]
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and notes is not None:
        notes.append(f"{name.capitalize()} given without a unit: read as {unit}.")
    if isinstance(raw, dict):
        val, u = raw.get("value"), raw.get("unit")
    elif isinstance(raw, str):
        s = raw.strip().replace(",", "")
        i = 0
        while i < len(s) and (s[i].isdigit() or s[i] in ".-+"):
            i += 1
        val, u = s[:i], s[i:].strip()
        if not val:
            raise ARIAError(f"{name} must be a number with a unit, e.g. '7 m'")
    else:
        val, u = raw, unit
    x = _num(val, name, allow_zero=allow_zero)
    u = norm_unit(u or unit)
    if u != unit:
        y = r3(convert_value(x, u, unit))
        conversions.append(f"{name}: {fmt(x)} {u} = {fmt(y)} {unit}")
        x = y
    return x


class Builder:
    def __init__(self, facts: dict, overrides: dict | None, lessons: list | None):
        self.facts = dict(facts or {})
        self.over = dict(overrides or {})
        self.lessons = {}
        self.applied: list[dict] = []
        for ls in lessons or []:
            if ls.get("kind") == "assumption":
                self.lessons[ls["path"]] = ls
        self.entries: list[dict] = []
        self.skipped: list[str] = []
        self.defaults_used: list[str] = []
        self.conversions: list[str] = []
        self.a: dict = {}

    # ---------------------------------------------------------------- recording
    def put(self, path, value):
        cur = self.a
        parts = path.split(".")
        for p in parts[:-1]:
            cur = cur.setdefault(p, {})
        cur[parts[-1]] = value

    def pick(self, path, default, label, unit="", *, group="General", note="", given=False, kind=None,
             check=None):
        """Edited value > lesson > given/typical default. Records an editable entry."""
        src = "given" if given else "typical"
        val = default
        if unit in ("m", "ft"):
            check = self._limited(path, unit, check)
        if path in self.over and self.over[path] not in (None, ""):
            val, src = self.over[path], "edited"
        elif path in self.lessons and self.lessons[path].get("enabled", True):
            ls = self.lessons[path]
            try:
                lv = check(ls["value"]) if check is not None else ls["value"]
            except (ARIAError, TypeError, ValueError) as e:
                self.skipped.append(f"Lesson skipped ({ls.get('reason', '')}): {path} = {ls['value']} is not valid ({e}).")
            else:
                val, src = lv, "lesson"
                self.applied.append(ls)
        if check is not None and val is not None:
            val = check(val)
        self.put(path, val)
        self.entries.append({"path": path, "label": label, "value": val, "unit": unit, "source": src,
                             "group": group, "note": note, "typical": src == "typical",
                             "tag": LABEL if src == "typical" else ""})
        return val

    def _footprint_from_area(self, common, units, lu, au):
        raw = self.fact("area")
        if isinstance(raw, dict):
            val, un = raw.get("value"), raw.get("unit")
        else:
            m = re.match(r"^\s*([0-9][0-9,]*(?:[.][0-9]+)?)\s*(.*)$", str(raw))
            if not m:
                raise ARIAError("area must be a number with a unit, e.g. '40 m2'")
            val, un = m.group(1).replace(",", ""), m.group(2).strip()
        a = _num(val, "area")
        un = norm_unit(un or au)
        a_t = r3(convert_value(a, un, au)) if un != au else a
        if un != au:
            self.conversions.append(f"area: {fmt(a)} {un} = {fmt(a_t)} {au}")
        lim = float((common.get("limits") or {}).get("length", 100)) ** 2
        lim_t = lim if au == "m2" else lim * 10.763910417
        if a_t > lim_t:
            raise ARIAError(f"area = {fmt(a_t)} {au} is more than the typical limit for one house "
                            f"({fmt(r3(lim_t))} {au}); check for a typing mistake")
        ratio = float(common.get("footprint_length_to_width", 1.0))
        L = r3(math.sqrt(a_t * ratio))
        W = r3(L / ratio)
        self.facts["length"], self.facts["width"] = f"{L} {lu}", f"{W} {lu}"
        how = "square" if ratio == 1.0 else f"length : width = {fmt(ratio)} : 1"
        self.defaults_used.append(
            f"Only the floor area ({fmt(a_t)} {au}) was given: assumed a {how} footprint of {fmt(L)} x {fmt(W)} {lu} "
            "(read as the area of one floor). Change the length and width if the house is different.")

    @staticmethod
    def _max(v, limit, name, what):
        if v > limit:
            raise ARIAError(f"{fmt(v)} {name} is not realistic for one house (limit {limit}); check {what}")
        return v

    def _limit_key(self, path):
        head, _, tail = path.partition(".")
        if path in ("length", "width", "height", "slab_on_grade_t"):
            return path
        if tail == "overhang":
            return "overhang"
        if head in ("footing", "strip_footing"):
            return "wall_length" if tail == "length" else "footing"
        if head == "column":
            return "column_height" if tail == "height" else "column"
        if head in ("tie_beam", "roof_beam", "floor_beam"):
            return "wall_length" if tail == "total_length" else "beam"
        if head in ("tb_room", "bedroom"):
            return "tile_height" if tail == "tile_height" else "room"
        if head == "interior_wall" or head == "exterior_wall":
            return "wall_length"
        if head == "openings":
            return "door"
        return None

    def _limited(self, path, unit, check):
        key = self._limit_key(path)
        lim = (pbm.common().get("limits") or {}).get(key) if key else None
        if lim is None:
            return check
        lim_native = float(lim) if unit == "m" else float(lim) * 3.280839895

        def run(v):
            out = check(v) if check is not None else v
            vals = out if isinstance(out, (list, tuple)) else [out]
            for x in vals:
                if isinstance(x, (int, float)) and not isinstance(x, bool) and x > lim_native:
                    raise ARIAError(f"{path} = {fmt(x)} {unit} is more than the typical limit "
                                    f"({fmt(round(lim_native, 3))} {unit}); check for a typing mistake")
            return out
        return run

    def fact(self, key):
        v = self.facts.get(key)
        return None if v in (None, "") else v

    # ---------------------------------------------------------------- build
    def build(self) -> dict:
        f = self.facts
        if not self.fact("country"):
            raise ARIAError("missing country; supported: PH, AU, CA, US, AE, IT")
        cc = normalize_country(f["country"])
        pb = pbm.country(cc)
        common = pbm.common()
        units = (self.over.get("units") or self.fact("units") or pb["units"])
        if units not in ("metric", "imperial"):
            raise ARIAError("units must be 'metric' or 'imperial'")
        u = Units(pb["units"], units)
        lu, au, vu = LEN_UNIT[units], AREA_UNIT[units], VOL_UNIT[units]
        dfl, rules = pb["defaults"], pb["rules"]
        self.put("country", cc)
        self.put("units", units)
        self.entries.append({"path": "country", "label": "Country", "value": cc, "unit": "", "source": "given",
                             "group": "General", "note": pb["name"], "typical": False, "tag": ""})
        self.entries.append({"path": "units", "label": "Units", "value": units, "unit": "",
                             "source": "given" if self.fact("units") else "typical", "group": "General",
                             "note": f"{pb['name']} default: {pb['units']}", "typical": not self.fact("units"),
                             "tag": "" if self.fact("units") else LABEL})

        # ---- size (no default: must be given). Area only -> footprint from the playbook ratio, stated.
        if (self.fact("area") is not None and self.fact("length") is None and self.fact("width") is None
                and "length" not in self.over and "width" not in self.over):
            self._footprint_from_area(common, units, lu, au)
        # ---- size
        missing = [k for k in ("length", "width") if self.fact(k) is None and k not in self.over]
        if missing:
            raise ARIAError("missing floor " + " and ".join(missing) + " (with units); a house estimate needs "
                            "the floor length and width")
        unitless: list[str] = []
        L = self.pick("length", read_length(self.over.get("length", f.get("length")), "length", units,
                                            self.conversions, notes=unitless if "length" not in self.over else None),
                      "Floor length", lu, group="Size", given=True, check=lambda v: _num(v, "length"))
        W = self.pick("width", read_length(self.over.get("width", f.get("width")), "width", units,
                                           self.conversions, notes=unitless if "width" not in self.over else None),
                      "Floor width", lu, group="Size", given=True, check=lambda v: _num(v, "width"))
        if self.fact("height") is not None:
            h0, hg = read_length(f["height"], "height", units, self.conversions, notes=unitless), True
        else:
            h0, hg = u.cv(dfl["height"]), False
            self.defaults_used.append(f"Height not given: assumed {fmt(h0)} {lu} floor to ceiling, typical for {cc}.")
        if unitless:
            self.defaults_used.insert(0, " ".join(unitless) + f" ({pb['name']} default units: {pb['units']}.)")
        H = self.pick("height", h0, "Floor-to-ceiling height", lu, group="Size", given=hg,
                      check=lambda v: _num(v, "height"))

        bt = self.fact("building_type")
        st_default = 2 if bt in ("two_storey", "two-storey", "2-storey") else dfl.get("storeys", 1)
        storeys = self.pick("storeys", int(_num(st_default if self.fact("storeys") is None else self.fact("storeys"), "storeys", integer=True)),
                            "Storeys", "", group="Size", given=self.fact("storeys") is not None or bt is not None,
                            check=lambda v: _num(v, "storeys", integer=True))
        if storeys not in (1, 2):
            raise ARIAError("ARIA estimates 1-storey and 2-storey houses only (levels 1 and 2)")
        self.put("building_type", "bungalow" if storeys == 1 else "two_storey")

        finish = self._choice("finish", dfl["finish"], FINISHES, "Finish level", "finish level", cc)
        tier = pb["tiers"][finish]
        self.entries[-1]["note"] = "; ".join(tier["includes"])
        self._choice("furnished", dfl["furnished"], FURNISHED, "Furnished", "furnishing", cc)
        sysid = self.fact("system") or pb["default_system"]
        if sysid not in pb["systems"]:
            raise ARIAError(f"construction system '{sysid}' is not in the {cc} playbook; available: "
                            + ", ".join(pb["systems"]))
        system = self.pick("system", sysid, "Construction system", "", group="General",
                           given=self.fact("system") is not None, note=pb["systems"][sysid]["name"])
        if system not in pb["systems"]:
            raise ARIAError(f"construction system '{system}' is not in the {cc} playbook")
        if not self.fact("system"):
            self.defaults_used.append(f"Construction system: {pb['systems'][system]['name']} — the usual way to "
                                      f"build a house in {pb['name']}.")
        kind = pb["systems"][system].get("kind", system)
        self.put("system_kind", kind)

        footprint = D(L) * D(W)
        floor_area = footprint * storeys
        fa_native = float(floor_area) / u._f("area")
        if self.fact("bedrooms") is not None:
            b0, bg = _num(f["bedrooms"], "bedrooms", integer=True, allow_zero=True), True
        else:
            b0, bg = max(1, int((D(fa_native) / D(dfl["bedrooms_per_floor_area"])).quantize(Decimal(1), rounding=ROUND_HALF_UP))), False
            self.defaults_used.append(f"Bedrooms not given: assumed {b0} for {fmt(r3(floor_area))} {au} of floor.")
        bedrooms = self.pick("bedrooms", b0, "Bedrooms", "", group="Rooms", given=bg,
                             check=lambda v: self._max(_num(v, "bedrooms", integer=True, allow_zero=True), 12, "bedrooms",
                                                       "a bedroom count"))
        if self.fact("toilets") is not None:
            t0, tg = _num(f["toilets"], "toilets", integer=True, allow_zero=True), True
        else:
            t0, tg = max(1, math.ceil(bedrooms / dfl["bedrooms_per_toilet"])), False
            self.defaults_used.append(f"Toilet and bath count not given: assumed {t0}.")
        toilets = self.pick("toilets", t0, "Toilet and baths", "", group="Rooms", given=tg,
                            check=lambda v: _num(v, "toilets", integer=True, allow_zero=True))
        kitchen = self._choice("kitchen", dfl["kitchen"], ("open", "closed"), "Kitchen type", "kitchen type", cc,
                               group="Rooms", quiet=True)
        if self.fact("sewer_available") is not None:
            sw0, swg = _bool(f["sewer_available"]), True
        else:
            sw0, swg = bool(dfl["sewer_available"]), False
            self.defaults_used.append("Sewer not known: assumed " + ("a sewer line is available." if sw0 else
                                      "no sewer, so a septic tank is included."))
        sewer = self.pick("sewer_available", sw0, "Sewer available", "", group="Site", given=swg, check=_bool)

        # ---- roof
        rd = dfl["roof"]
        rtype = self._choice("roof_type", rd["type"], ROOF_TYPES, "Roof type", "roof type", cc, path="roof.type",
                             group="Roof")
        if rtype == "flat":
            s0, o0 = 0, 0
        else:
            s0 = _num(self.fact("slope_deg"), "slope", allow_zero=True) if self.fact("slope_deg") is not None else rd["slope_deg"]
            o0 = (read_length(f["overhang"], "overhang", units, self.conversions, allow_zero=True)
                  if self.fact("overhang") is not None else u.cv(rd["overhang"]))
        slope = self.pick("roof.slope_deg", s0, "Roof slope", "deg", group="Roof",
                          given=self.fact("slope_deg") is not None,
                          check=lambda v: _slope(v))
        overhang = self.pick("roof.overhang", o0, "Roof overhang (eaves)", lu, group="Roof",
                             given=self.fact("overhang") is not None,
                             check=lambda v: _num(v, "overhang", allow_zero=True))
        self.pick("roof.roofing", self.fact("roofing") or rd["roofing"], "Roofing type", "", group="Roof",
                  given=self.fact("roofing") is not None)
        if rtype == "flat" and (slope or overhang):
            raise ARIAError("a flat roof has slope 0 and no overhang in this estimator")

        perimeter = 2 * (D(L) + D(W))
        tb = rules["tb_room"]
        tbl = self.pick("tb_room.l", u.cv(tb["l"]), "Toilet and bath length", lu, group="Rooms",
                        check=lambda v: _num(v, "toilet and bath length"))
        tbw = self.pick("tb_room.w", u.cv(tb["w"]), "Toilet and bath width", lu, group="Rooms",
                        check=lambda v: _num(v, "toilet and bath width"))

        if kind == "rc_frame_masonry":
            self._rc_frame(pb, u, tier, L, W, H, storeys, lu, au, vu, finish)
            bay_x, bay_y = self.a["grid"]["spacing_x"], self.a["grid"]["spacing_y"]
        else:
            bay_x = bay_y = None
            if kind == "wood_frame":
                self._wood_frame(pb, u, tier, L, W, H, storeys, lu, perimeter)
            elif kind == "framed_veneer":
                self._framed_veneer(pb, u, tier, L, W, H, storeys, lu, perimeter)
            else:
                raise ARIAError(f"unknown construction system kind '{kind}'")

        # ---- rule-of-thumb factors (editable)
        mu_ = "kg" if units == "metric" else "lb"
        for mem, val in (pb.get("rebar_kg_per_m3") or {}).items():
            self.pick(f"factors.rebar.{mem}", u.cv(val, "mass_per_volume"), f"Rebar, {mem.replace('_', ' ')}",
                      f"{mu_}/{vu}", group="Factors", check=lambda v: _num(v, "rebar factor", allow_zero=True))

        # ---- rooms and walls
        bs = rules.get("bedroom_size")
        bl0 = bay_x if bs is None else u.cv(bs[0])
        bw0 = bay_y if bs is None else u.cv(bs[1])
        self.pick("bedroom.l", bl0, "Bedroom length (typical room)", lu, group="Rooms",
                  check=lambda v: _num(v, "bedroom length"))
        self.pick("bedroom.w", bw0, "Bedroom width (typical room)", lu, group="Rooms",
                  check=lambda v: _num(v, "bedroom width"))
        bwl = rules["bedroom_wall_length"]
        per_bed = D(bay_x) if bwl == "grid" else D(u.cv(bwl))
        int_len = per_bed * bedrooms + (D(tbl) + D(tbw)) * toilets
        kit_wall = 0
        if kitchen == "closed":
            kit_wall = D(bay_y) if rules.get("closed_kitchen_wall", "grid") == "grid" else D(u.cv(rules["closed_kitchen_wall"]))
            int_len += kit_wall
        self.pick("interior_wall.length", r3(int_len), "Interior wall length (all floors)", lu, group="Walls",
                  note=f"{bedrooms} bedroom(s) × {fmt(r3(per_bed))} {lu} + {toilets} T&B × ({fmt(tbl)} + {fmt(tbw)}) {lu}"
                       + (f" + closed kitchen {fmt(r3(kit_wall))} {lu}" if kitchen == "closed" else ""),
                  check=lambda v: _num(v, "interior wall length", allow_zero=True))

        win_pct = self.pick("window_pct", tier["window_pct"], "Window area as % of floor area", "%",
                            group="Openings", note="code minimum is checked separately",
                            check=lambda v: _num(v, "window %", allow_zero=True))
        win = self.pick("openings.windows", ceil_step(floor_area * D(win_pct) / 100, u.cv(rules["window_round_up"], "area")),
                        "Window area (all windows)", au, group="Openings",
                        note=f"{fmt(win_pct)}% × {fmt(r3(floor_area))} {au}, rounded up",
                        check=lambda v: _num(v, "window area", allow_zero=True))
        md = self.pick("openings.main_door", u.cv(rules["main_door"]), "Main door (width, height)", lu,
                       group="Openings", check=lambda v: _size(v, "main door"))
        sd = self.pick("openings.service_door", u.cv(rules["service_door"]), "Service door (width, height)", lu,
                       group="Openings", check=lambda v: _size(v, "service door"))
        n_int = bedrooms + toilets + (1 if kitchen == "closed" else 0)
        nid = self.pick("openings.interior_doors.count", n_int, "Interior doors", "pcs", group="Openings",
                        check=lambda v: _num(v, "interior doors", integer=True, allow_zero=True))
        isz = self.pick("openings.interior_doors.size", u.cv(rules["interior_door"]), "Interior door (width, height)",
                        lu, group="Openings", check=lambda v: _size(v, "interior door"))
        self.pick("exterior_wall.perimeter", r3(perimeter), "Exterior wall perimeter", lu, group="Walls",
                  note=f"2 × ({fmt(L)} + {fmt(W)})", check=lambda v: _num(v, "perimeter"))
        ext_open = D(win) + D(md[0]) * D(md[1]) + D(sd[0]) * D(sd[1])
        self.pick("exterior_wall.openings", r3(ext_open), "Exterior wall openings", au, group="Walls",
                  note="windows + main door + service door",
                  check=lambda v: _num(v, "exterior openings", allow_zero=True))
        self.pick("interior_wall.openings", r3(D(nid) * D(isz[0]) * D(isz[1])), "Interior wall openings", au,
                  group="Walls", note="interior doors", check=lambda v: _num(v, "interior openings", allow_zero=True))
        self.pick("tb_room.tile_height", min(u.cv(tier["tb_tile_height"]), H), "Toilet and bath wall tile height", lu,
                  group="Finishes", check=lambda v: _max(_num(v, "tile height", allow_zero=True), H, "tile height",
                                                          "the floor-to-ceiling height"))
        if r3(D(tbl) * D(tbw) * max(toilets, 1)) > r3(D(L) * D(W) * storeys):
            raise ARIAError("the toilet and bath rooms are bigger than the floor area; check their size and count")
        if storeys > 1:
            self.defaults_used.append("Interior walls: one room list for the whole house (bedrooms upstairs, living "
                                      "and kitchen downstairs); every wall is one storey high.")
        self.pick("tb_room.door", r3(D(isz[0]) * D(isz[1])), "Toilet and bath door area", au, group="Finishes",
                  check=lambda v: _num(v, "T&B door area", allow_zero=True))

        # ---- money settings
        mk = pb["markups"]
        for k, lab in (("general_requirements_pct", "General requirements (mobilization, temporary works, clean-up)"),
                       ("overhead_profit_pct", "Contractor overhead and profit"),
                       ("contingency_pct", "Contingency"), ("tax_pct", mk["tax_name"])):
            self.pick(f"markups.{k}", mk[k], lab, "%", group="Markups",
                      check=lambda v, k=k: _pct(v, k))
        self.put("markups.tax_name", mk["tax_name"])
        return {"assumptions": self.a, "entries": self.entries, "defaults_used": self.defaults_used,
                "conversions": self.conversions, "lessons_applied": self.applied, "label": LABEL,
                "lesson_warnings": self.skipped}

    # ---------------------------------------------------------------- helpers
    def _choice(self, key, default, allowed, label, words, cc, *, path=None, group="General", quiet=False):
        path = path or key
        v = self.fact(key)
        given = v is not None
        if given:
            v = str(v).strip().lower()
        else:
            v = default
            if not quiet:
                self.defaults_used.append(f"{label} not given: assumed {v}, the usual for {cc}.")

        def chk(x):
            x = str(x).strip().lower()
            if x not in allowed:
                raise ARIAError(f"unknown {words} '{x}'; use one of: {', '.join(allowed)}")
            return x
        return self.pick(path, chk(v), label, "", group=group, given=given, check=chk)

    def _members(self, pb, u, tier, span_native, storeys=1):
        m = {k: dict(v) for k, v in tier["members"].items()}
        add = pb["tiers"].get("per_storey_extra") or {}
        if storeys > 1 and add:
            n = storeys - 1
            for k in ("l", "w"):
                m["footing"][k] = r3(D(m["footing"][k]) + D(add["footing"]) * n)
            m["footing"]["t"] = r3(D(m["footing"]["t"]) + D(add.get("footing_t", 0)) * n)
            for k in ("b", "h"):
                m["column"][k] = r3(D(m["column"][k]) + D(add["column"]) * n)
        ex = pb["tiers"].get("long_span_extra") or {}
        thr = pb["rules"].get("long_span_threshold", 3.5)
        if span_native > thr + 1e-9 and ex:
            for k in ("tie_beam", "roof_beam", "floor_beam"):
                if k in m:
                    m[k]["d"] = r3(D(m[k]["d"]) + D(ex["beam_depth_add"]))
            m["footing"]["l"] = r3(D(m["footing"]["l"]) + D(ex["footing_add"]))
            m["footing"]["w"] = r3(D(m["footing"]["w"]) + D(ex["footing_add"]))
        return {k: {kk: u.cv(vv) for kk, vv in v.items()} for k, v in m.items()}

    def _rc_frame(self, pb, u, tier, L, W, H, storeys, lu, au, vu, finish):
        rules = pb["rules"]
        g = "Structure (typical, not designed)"
        maxs = D(u.cv(rules["grid_max_spacing"]))
        bx = int((D(L) / maxs).to_integral_value(rounding=ROUND_CEILING))
        by = int((D(W) / maxs).to_integral_value(rounding=ROUND_CEILING))
        bx = self.pick("grid.bays_x", bx, "Grid bays along the length", "", group=g,
                       note=f"column spacing at most {fmt(float(maxs))} {lu}",
                       check=lambda v: _num(v, "bays", integer=True))
        by = self.pick("grid.bays_y", by, "Grid bays along the width", "", group=g,
                       check=lambda v: _num(v, "bays", integer=True))
        sx, sy = r3(D(L) / bx), r3(D(W) / by)
        self.put("grid.spacing_x", sx)
        self.put("grid.spacing_y", sy)
        cols = (bx + 1) * (by + 1)
        self.put("grid.columns", cols)
        beam_total = r3((by + 1) * D(L) + (bx + 1) * D(W))
        span_native = max(sx, sy) / u._f("length")
        m = self._members(pb, u, tier, span_native, storeys)
        note = "TYPICAL size, not designed" + (" (bigger for 2 storeys)" if storeys > 1 and pb["tiers"].get("per_storey_extra") else "")
        self.pick("footing.count", cols, "Footings", "pcs", group=g, note=f"one per column, grid {bx + 1} × {by + 1}",
                  check=lambda v: _num(v, "footing count", integer=True))
        for k, lab in (("l", "length"), ("w", "width"), ("t", "thickness")):
            self.pick(f"footing.{k}", m["footing"][k], f"Footing {lab}", lu, group=g, note=note,
                      check=lambda v, lab=lab: _num(v, f"footing {lab}"))
        self.pick("column.count", cols, "Columns", "pcs", group=g, check=lambda v: _num(v, "columns", integer=True))
        self.pick("column.b", m["column"]["b"], "Column width", lu, group=g, note=note, check=lambda v: _num(v, "column width"))
        self.pick("column.h", m["column"]["h"], "Column depth", lu, group=g, note=note, check=lambda v: _num(v, "column depth"))
        extra, fz = D(u.cv(rules["column_extra_height"])), D(u.cv(rules["floor_zone"]))
        ch = r3(D(H) * storeys + extra + fz * (storeys - 1))
        self.pick("column.height", ch, "Column height (footing to roof beam)", lu, group=g,
                  note=f"{storeys} × {fmt(H)} + {fmt(float(extra))}" + (f" + {fmt(float(fz))} floor zone" if storeys > 1 else ""),
                  check=lambda v: _num(v, "column height"))
        beams = [("tie_beam", "Tie beam"), ("roof_beam", "Roof beam")] + ([("floor_beam", "2nd floor beam")] if storeys > 1 else [])
        for key, lab in beams:
            self.pick(f"{key}.total_length", beam_total, f"{lab} total length", lu, group=g,
                      note=f"{by + 1} lines × {fmt(L)} + {bx + 1} lines × {fmt(W)}",
                      check=lambda v, lab=lab: _num(v, f"{lab} length"))
            self.pick(f"{key}.b", m[key]["b"], f"{lab} width", lu, group=g, note=note, check=lambda v: _num(v, "beam width"))
            self.pick(f"{key}.d", m[key]["d"], f"{lab} depth", lu, group=g, note=note, check=lambda v: _num(v, "beam depth"))
        self.pick("slab_on_grade_t", u.cv(tier["slab_on_grade_t"]), "Slab-on-grade thickness", lu, group=g,
                  note="on 100 mm compacted gravel bedding", check=lambda v: _num(v, "slab thickness"))
        fa = D(L) * D(W) * storeys
        lint = ceil_step(fa * D(u.cv(rules["lintels_per_floor_area"], "vol_per_area")), u.cv(rules["lintels_round_up"], "volume"))
        self.pick("lintels", lint, "Lintels and stiffeners (concrete)", vu, group=g,
                  note=f"{fmt(rules['lintels_per_floor_area'])} per floor area, rounded up",
                  check=lambda v: _num(v, "lintels", allow_zero=True))
        if storeys > 1:
            self.pick("suspended_slab.t", u.cv(tier["suspended_slab_t"]), "Suspended slab thickness", lu, group=g,
                      note=note, check=lambda v: _num(v, "suspended slab thickness"))
            self._stairs(pb, u, H, lu, g)
        if self.a["roof"]["type"] == "flat":
            self.pick("roof_slab.t", u.cv(tier.get("roof_slab_t", tier["suspended_slab_t"])), "Flat roof slab thickness",
                      lu, group=g, note=note, check=lambda v: _num(v, "roof slab thickness"))
            self.pick("parapet.height", u.cv(rules.get("parapet_height", 1.0)), "Parapet height", lu, group=g,
                      check=lambda v: _num(v, "parapet height", allow_zero=True))
        mu = rules["masonry_units_per_area"]
        mu = mu if isinstance(mu, dict) else {"exterior": mu, "interior": mu}
        self.pick("factors.masonry_units_exterior", u.cv(mu["exterior"], "per_area"), "Masonry units per area, exterior",
                  f"pcs/{au}", group="Factors", check=lambda v: _num(v, "masonry units"))
        self.pick("factors.masonry_units_interior", u.cv(mu["interior"], "per_area"), "Masonry units per area, interior",
                  f"pcs/{au}", group="Factors", check=lambda v: _num(v, "masonry units"))
        self.put("factors.plaster_faces_exterior", rules.get("plaster_faces_exterior", 2))

    def _stairs(self, pb, u, H, lu, g):
        s = pb["rules"]["stairs"]
        rise = r3(D(H) + D(u.cv(pb["rules"]["floor_zone"])))
        self.pick("stairs.rise", rise, "Stair rise (floor to floor)", lu, group=g,
                  check=lambda v: _num(v, "stair rise"))
        self.pick("stairs.width", u.cv(s["width"]), "Stair width", lu, group=g, check=lambda v: _num(v, "stair width"))
        risers = int((D(self.a["stairs"]["rise"]) / D(u.cv(s["max_riser"]))).to_integral_value(rounding=ROUND_CEILING))
        self.pick("stairs.risers", risers, "Stair risers", "pcs", group=g,
                  note=f"riser at most {fmt(u.cv(s['max_riser']))} {lu}", check=lambda v: _num(v, "risers", integer=True))
        self.pick("stairs.tread", u.cv(s["tread"]), "Stair tread (going)", lu, group=g, check=lambda v: _num(v, "tread"))
        if "waist" in s:
            self.pick("stairs.waist", u.cv(s["waist"]), "Stair waist slab thickness", lu, group=g,
                      check=lambda v: _num(v, "waist"))

    def _wood_frame(self, pb, u, tier, L, W, H, storeys, lu, perimeter):
        rules = pb["rules"]
        g = "Structure (typical, not designed)"
        fnd = self._choice("foundation", pb["defaults"]["foundation"], FOUNDATIONS, "Foundation type", "foundation",
                           pb["country"], group=g)
        sf = tier["strip_footing"]
        self.pick("strip_footing.length", r3(perimeter), "Strip footing length", lu, group=g, note="under exterior walls",
                  check=lambda v: _num(v, "strip footing length"))
        self.pick("strip_footing.b", u.cv(sf["b"]), "Strip footing width", lu, group=g, note="TYPICAL, not designed",
                  check=lambda v: _num(v, "strip footing width"))
        self.pick("strip_footing.d", u.cv(sf["d"]), "Strip footing depth", lu, group=g, check=lambda v: _num(v, "strip footing depth"))
        fw_h = {"slab": rules.get("stem_wall_height", 0), "crawlspace": rules["crawl_wall_height"],
                "basement": rules["basement_wall_height"]}[fnd]
        if fw_h:
            self.pick("foundation_wall.height", u.cv(fw_h), "Foundation wall height", lu, group=g,
                      check=lambda v: _num(v, "foundation wall height"))
            self.pick("foundation_wall.t", u.cv(tier["foundation_wall_t"]), "Foundation wall thickness", lu, group=g,
                      check=lambda v: _num(v, "foundation wall thickness"))
        if fnd == "basement":
            self.pick("excavation.depth", u.cv(rules["basement_excavation_depth"]), "Basement excavation depth", lu,
                      group=g, check=lambda v: _num(v, "excavation depth"))
            self.pick("excavation.working_space", u.cv(rules["excavation_working_space"]),
                      "Excavation working space each side", lu, group=g,
                      check=lambda v: _num(v, "working space", allow_zero=True))
        if fnd in ("slab", "basement"):
            self.pick("slab_on_grade_t", u.cv(tier["slab_on_grade_t"]), "Slab thickness (ground / basement floor)", lu,
                      group=g, check=lambda v: _num(v, "slab thickness"))
        self.pick("framing.exterior_stud", tier["exterior_stud"], "Exterior wall studs", "", group=g,
                  note=f"at {rules['stud_spacing_label']} on centre")
        self.pick("framing.interior_stud", tier["interior_stud"], "Interior wall studs", "", group=g)
        self.pick("factors.studs_per_length", u.cv(rules["studs_per_length"], "per_length"),
                  "Studs per length of wall (incl. plates, corners, openings)", f"pcs/{lu}", group="Factors",
                  check=lambda v: _num(v, "studs per length"))
        if storeys > 1:
            self._stairs(pb, u, H, lu, g)

    def _framed_veneer(self, pb, u, tier, L, W, H, storeys, lu, perimeter):
        rules = pb["rules"]
        g = "Structure (typical, not designed)"
        r = tier["raft"]
        self.pick("raft.slab_t", u.cv(r["slab_t"]), "Raft slab thickness", lu, group=g, note="TYPICAL, not designed",
                  check=lambda v: _num(v, "raft slab thickness"))
        self.pick("raft.edge_length", r3(perimeter), "Raft edge beam length", lu, group=g,
                  check=lambda v: _num(v, "edge beam length"))
        self.pick("raft.edge_b", u.cv(r["edge_b"]), "Raft edge beam width", lu, group=g, check=lambda v: _num(v, "edge beam width"))
        self.pick("raft.edge_d", u.cv(r["edge_d"]), "Raft edge beam depth below slab", lu, group=g,
                  check=lambda v: _num(v, "edge beam depth"))
        self.pick("framing.material", tier["frame_material"], "Wall frame material", "", group=g)
        self.pick("factors.bricks_per_area", u.cv(rules["bricks_per_area"], "per_area"), "Bricks per area (veneer)",
                  f"pcs/{AREA_UNIT[u.target]}", group="Factors", check=lambda v: _num(v, "bricks per area"))
        if storeys > 1:
            self._stairs(pb, u, H, lu, g)


def _max(v, limit, name, what):
    if v > float(limit) + 1e-9:
        raise ARIAError(f"{name} ({fmt(v)}) must not be more than {what} ({fmt(float(limit))})")
    return v


def _bool(v) -> bool:
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("true", "yes", "y", "1"):
        return True
    if s in ("false", "no", "n", "0"):
        return False
    raise ARIAError(f"expected yes or no, got '{v}'")


def _slope(v):
    x = _num(v, "roof slope", allow_zero=True)
    if x >= 60:
        raise ARIAError("roof slope must be below 60 degrees")
    return x


def _pct(v, k):
    x = _num(v, k, allow_zero=True)
    if x > 100:
        raise ARIAError(f"{k} must be between 0 and 100")
    return x


def _size(v, name):
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        raise ARIAError(f"{name} must be [width, height]")
    return [_num(v[0], f"{name} width"), _num(v[1], f"{name} height")]


def build(facts: dict, overrides: dict | None = None, lessons: list | None = None) -> dict:
    return Builder(facts, overrides, lessons).build()


__all__ = ["build", "ceil_step", "Units", "read_length", "LEN_UNIT", "AREA_UNIT", "VOL_UNIT", "D"]
