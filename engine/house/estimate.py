"""House estimate: assumptions -> quantities -> priced BOQ (materials + labor) -> markups -> fees and furniture
-> schedule -> materials list -> benchmark, scope and code checks -> one result for the app, chat and Excel.

Entry points
  assumptions(facts, overrides)  -> editable assumptions (shown BEFORE pricing)
  house_estimate(inp, ...)       -> full estimate (only after the user confirms the assumptions)
`inp` may be {"facts": {...}, "overrides": {...}}, the nested assumptions from assumptions(), or a golden-test
style input (keys with unit suffixes such as length_m, openings_m2, lintels_m3, prices_php).
"""
from __future__ import annotations

import copy
import re
from decimal import Decimal

from ..calcs.common import DISCLAIMER, ROUNDING_TEXT, ARIAError, fmt, r3
from ..calcs.units import convert_value, norm_unit
from ..codes.profiles import normalize_country
from . import assume as asm
from . import benchmarks as bm
from . import checks, lessons as lsn
from . import playbook as pbm
from . import pricing
from .takeoff import takeoff

SUFFIX = re.compile(r"_(m|mm|ft|in|m2|ft2|m3|ft3|yd3)$")
LEN_KEYS = {"length", "width", "height", "overhang", "spacing", "spacing_x", "spacing_y", "beam_line_length", "l", "w",
            "t", "b", "h", "d", "total_length", "perimeter", "slab_on_grade_t", "tile_height", "rise", "tread", "waist",
            "slab_t", "edge_length", "edge_b", "edge_d", "depth", "working_space"}
PRICE_SUFFIX = re.compile(r"_(lot|m|m2|m3|ft|ft2|ft3|yd3|lf|each|pcs|set)$")


def _strip(d, target: str, conv: list, prefix=""):
    """Golden-style keys: drop unit suffixes, converting to the target system when needed."""
    if not isinstance(d, dict):
        return d
    out = {}
    for k, v in d.items():
        if k.startswith("prices_"):
            out["prices"] = {PRICE_SUFFIX.sub("", c): p for c, p in v.items()}
            out["currency_given"] = k.split("_", 1)[1].upper()
            continue
        if k == "vat_pct":
            out["tax_pct"] = v
            continue
        m = SUFFIX.search(k)
        if m and isinstance(v, (int, float)) and not isinstance(v, bool):
            base, unit = k[: m.start()], m.group(1)
            if base == "lintels":
                unit_t = asm.VOL_UNIT[target]
            else:
                kind = {"m": "length", "mm": "length", "ft": "length", "in": "length", "m2": "area", "ft2": "area",
                        "m3": "volume", "ft3": "volume", "yd3": "volume"}[unit]
                unit_t = {"length": asm.LEN_UNIT, "area": asm.AREA_UNIT, "volume": asm.VOL_UNIT}[kind][target]
            if unit != unit_t:
                y = r3(convert_value(float(v), unit, unit_t))
                conv.append(f"{prefix}{base}: {fmt(v)} {unit} = {fmt(y)} {unit_t}")
                v = y
            out[base] = v
        elif isinstance(v, dict):
            out[k] = _strip(v, target, conv, prefix=f"{prefix}{k}.")
        else:
            out[k] = v
    return out


def _infer_units(raw: dict) -> str:
    keys = []

    def walk(d):
        for k, v in d.items():
            keys.append(k)
            if isinstance(v, dict):
                walk(v)
    walk(raw)
    imp = any(re.search(r"_(ft|in|ft2|ft3|yd3)$", k) for k in keys)
    met = any(re.search(r"_(m|mm|m2|m3)$", k) for k in keys)
    return "imperial" if imp and not met else "metric"


def normalize(raw: dict) -> tuple[dict, list[str], dict]:
    """Golden-style input -> nested assumptions (+ conversions, + explicit prices)."""
    if not isinstance(raw, dict):
        raise ARIAError("house input must be an object")
    target = raw.get("units") or _infer_units(raw)
    if target not in ("metric", "imperial"):
        raise ARIAError("units must be 'metric' or 'imperial'")
    conv: list[str] = []
    a = _strip(raw, target, conv)
    a["units"] = target
    a["country"] = normalize_country(a.get("country"))
    pb = pbm.country(a["country"])
    a.setdefault("system", pb["default_system"])
    if a["system"] not in pb["systems"]:
        raise ARIAError(f"construction system '{a['system']}' is not in the {a['country']} playbook")
    a.setdefault("system_kind", pb["systems"][a["system"]].get("kind", a["system"]))
    a.setdefault("storeys", 2 if a.get("building_type") == "two_storey" else 1)
    a.setdefault("building_type", "bungalow" if int(a["storeys"]) == 1 else "two_storey")
    a.setdefault("finish", pb["defaults"]["finish"])
    a.setdefault("furnished", "none")
    if a["finish"] not in ("economy", "standard", "premium"):
        raise ARIAError(f"unknown finish level '{a['finish']}'; use economy, standard or premium")
    if a["furnished"] not in ("none", "basic", "full"):
        raise ARIAError(f"unknown furnished level '{a['furnished']}'; use none, basic or full")
    a.setdefault("toilets", 1 if a.get("tb_room") else 0)
    a.setdefault("sewer_available", pb["defaults"]["sewer_available"])
    if "bedroom" not in a and a.get("grid", {}).get("spacing"):
        a["bedroom"] = {"l": a["grid"]["spacing"], "w": a["grid"]["spacing"]}
        a.setdefault("bedrooms", 2)
    mk = dict(pb["markups"])
    mk.update(a.get("markups") or {})
    a["markups"] = mk
    u = asm.Units(pb["units"], target)
    fac = a.setdefault("factors", {})
    rules = pb["rules"]
    mu = rules.get("masonry_units_per_area", 12.5)
    mu = mu if isinstance(mu, dict) else {"exterior": mu, "interior": mu}
    fac.setdefault("masonry_units_exterior", u.cv(mu["exterior"], "per_area"))
    fac.setdefault("masonry_units_interior", u.cv(mu["interior"], "per_area"))
    fac.setdefault("plaster_faces_exterior", rules.get("plaster_faces_exterior", 2))
    if "studs_per_length" in rules:
        fac.setdefault("studs_per_length", u.cv(rules["studs_per_length"], "per_length"))
    if "bricks_per_area" in rules:
        fac.setdefault("bricks_per_area", u.cv(rules["bricks_per_area"], "per_area"))
    rb = fac.setdefault("rebar", {})
    for m, v in (pb.get("rebar_kg_per_m3") or {}).items():
        rb.setdefault(m, u.cv(v, "mass_per_volume"))
    _check_numbers(a)
    _check_markups(a["markups"])
    from .assume import ROOF_TYPES
    rt = (a.get("roof") or {}).get("type", "gable")
    if rt not in ROOF_TYPES:
        raise ARIAError(f"unknown roof type '{rt}'; use one of: {', '.join(ROOF_TYPES)}")
    tb = a.get("tb_room") or {}
    if tb:
        H = float(a["height"])
        if float(tb.get("tile_height", 0)) > H + 1e-9:
            raise ARIAError(f"tile height ({fmt(tb['tile_height'])}) must not be more than the floor-to-ceiling height ({fmt(H)})")
        if float(tb.get("l", 0)) * float(tb.get("w", 0)) * max(int(a.get("toilets", 1)), 1) > \
                float(a["length"]) * float(a["width"]) * int(a.get("storeys", 1)):
            raise ARIAError("the toilet and bath rooms are bigger than the floor area; check their size and count")
    prices = a.pop("prices", None)
    a.pop("currency_given", None)
    return a, conv, prices or {}


COUNT_KEYS = {"count", "columns", "risers", "bedrooms", "toilets", "storeys", "bays_x", "bays_y"}
ZERO_OK = {"overhang", "slope_deg", "openings", "lintels", "windows", "tile_height", "door", "bedrooms", "toilets",
           "tax_pct", "general_requirements_pct", "overhead_profit_pct", "contingency_pct", "working_space",
           "height_parapet", "window_pct", "plaster_faces_exterior"}
SKIP = {"prices", "markups", "grid", "factors"}


def _check_numbers(a: dict, path=""):
    """Reject negative numbers anywhere, and zero for sizes (a footing of 0 m is a mistake, not a choice)."""
    for k, v in a.items():
        p = f"{path}{k}"
        if isinstance(v, dict):
            if k not in SKIP:
                _check_numbers(v, p + ".")
            continue
        vals = v if isinstance(v, list) else [v]
        for x in vals:
            if isinstance(x, bool) or not isinstance(x, (int, float)):
                continue
            if x < 0:
                raise ARIAError(f"{p} must not be negative ({fmt(x)})")
            if k in COUNT_KEYS and not float(x).is_integer():
                raise ARIAError(f"{p} must be a whole number ({fmt(x)})")
            if x == 0 and k not in ZERO_OK and not (path.startswith("parapet") or path.startswith("foundation_wall")):
                raise ARIAError(f"{p} must be greater than zero")


def _check_markups(mk: dict):
    for k in ("general_requirements_pct", "overhead_profit_pct", "contingency_pct", "tax_pct"):
        try:
            v = float(mk[k])
        except (TypeError, ValueError, KeyError):
            raise ARIAError(f"{k} must be a number")
        if not 0 <= v <= 100:
            raise ARIAError(f"{k} must be between 0 and 100 (got {fmt(v)})")


def _price_text(code, p) -> str:
    """A unit price must be a number of 0 or more; the message names the item."""
    from decimal import Decimal, InvalidOperation
    try:
        d = Decimal(str(p))
    except (InvalidOperation, ValueError):
        raise ARIAError(f"unit price for {code} must be a number (got '{p}')")
    if not d.is_finite() or d < 0:
        raise ARIAError(f"unit price for {code} must not be negative (got {p})")
    return str(d)


def assumptions(facts: dict, overrides: dict | None = None, use_lessons: bool = True) -> dict:
    """Build the editable assumptions. Lessons for this country / building type / finish are applied."""
    les = []
    if use_lessons and facts.get("country"):
        st = int(float((overrides or {}).get("storeys") or facts.get("storeys") or
                       (2 if facts.get("building_type") == "two_storey" else 1)))
        fin = str((overrides or {}).get("finish") or facts.get("finish") or
                  pbm.country(facts["country"])["defaults"]["finish"]).lower()
        les = lsn.matching(facts["country"], "bungalow" if st == 1 else "two_storey", fin)
    out = asm.build(facts, overrides, [x for x in les if x["kind"] == "assumption"])
    out["lessons_applied"] = [{"id": x["id"], "text": lsn.describe(x)} for x in out["lessons_applied"]]
    out["defaults_used"] = out["defaults_used"] + out.pop("lesson_warnings", [])
    out["experience"] = experience_status(out["assumptions"]["country"], int(out["assumptions"]["storeys"]))
    return out


def experience_status(cc: str, storeys: int) -> dict:
    exp = pbm.experience()
    done = exp.get("countries", {}).get(cc, {}).get("level", 0)
    need = 1 if storeys == 1 else 2
    out = {"country": cc, "level": done, "of": len(pbm.common()["levels"]), "needed": need,
           "text": f"Experience level: {done} of {len(pbm.common()['levels'])} for {cc}", "warning": ""}
    if done < need:
        name = pbm.common()["levels"][need - 1]["name"]
        out["warning"] = (f"Experience level {done} of {out['of']} for {cc} — {name} not yet proven. "
                          "Check this estimate with extra care.")
    return out


def _resolve(inp: dict, use_lessons: bool):
    """-> (assumptions, conversions, explicit prices, assumption-lessons applied)"""
    if "facts" in inp:
        res = assumptions(inp["facts"], inp.get("overrides"), use_lessons)
        return res["assumptions"], res["conversions"], {}, res["lessons_applied"], res["defaults_used"], res["entries"]
    if "system_kind" in inp and "footing" not in inp and "raft" not in inp and "strip_footing" not in inp:
        raise ARIAError("house assumptions are incomplete")
    a, conv, prices = normalize(copy.deepcopy(inp))
    return a, conv, prices, [], [], []


def house_estimate(inp: dict, *, prices: dict | None = None, use_lessons: bool = True, run_code_checks: bool = True,
                   fee_amounts: dict | None = None, furniture_amount=None, exclude_items: list | None = None,
                   use_benchmarks: bool = True) -> dict:
    a, conv, given_prices, applied, defaults_used, entries = _resolve(inp, use_lessons)
    cc = a["country"]
    pb = pbm.country(cc)
    common = pbm.common()
    tier = a["finish"]
    btype = a.get("building_type", "bungalow")
    applied = list(applied)
    exclude = list(exclude_items or [])
    extra_items = []
    price_list = pricing.load_prices(cc, tier)
    lesson_warn = []
    if use_lessons:
        for ls in lsn.matching(cc, btype, tier):
            try:
                ok = _apply_lesson(ls, pb, price_list, extra_items, exclude)
            except (ARIAError, ValueError, TypeError) as e:
                lesson_warn.append(f"Lesson skipped ({ls.get('reason', '')}): {e}")
                continue
            if ok:
                applied.append({"id": ls["id"], "text": lsn.describe(ls)})
    for code, p in {**given_prices, **(prices or {})}.items():
        p = _price_text(code, p)
        base = price_list.get(code)
        unit = base["unit"] if base else None
        if unit is None:
            item = next((i for i in pb["items"] if i["code"] == code), None)
            if item is None:
                raise ARIAError(f"unknown price item '{code}' for {cc}")
            unit = item["unit"]
        price_list[code] = {"code": code, "description": base["description"] if base else code, "unit": unit,
                            "unit_price": p, "note": "given"}
    for code in exclude:
        price_list.pop(code, None)
    if fee_amounts:
        for k, v in fee_amounts.items():
            if v is not None and float(_price_text(f"fee '{k}'", v)) < 0:
                raise ARIAError("fees must not be negative")
    if furniture_amount is not None:
        _price_text("furniture", furniture_amount)

    q = takeoff(a)
    boq = pricing.price_boq(a, q, pb, price_list, extra_items)
    # an excluded required item is reported by the scope check, not as "no price"
    boq["missing"] = [m for m in boq["missing"] if m["code"] not in exclude]
    tot = pricing.markups(boq["direct"], a["markups"])
    ff = pricing.fees_and_furniture(pb, a, tot["construction_total"], fee_amounts, furniture_amount)
    sched = pricing.schedule(boq["lines"], pb, common["phases"])
    mats = pricing.materials(q, pb)
    ranges, tuned = (bm.tuned_ranges(pb, btype, tier) if use_benchmarks else (pb.get("ratios", {}), ""))
    ratios = checks.ratio_checks(a, q, pb, boq, tot, ranges, tuned)
    template = pbm.template(btype)
    scope = checks.scope_checks(a, pb, boq, template, exclude)
    codes = checks.code_checks(a, q, pb, boq) if run_code_checks else []
    exp = experience_status(cc, int(a.get("storeys", 1)))
    labor_total = sum((ln["labor"]["_amount"] for ln in boq["lines"] if ln.get("labor")), Decimal("0.00"))
    warnings = [f"{r['label']}: {fmt(r['value'])} {r['unit']} is outside the typical range "
                f"{fmt(r['range'][0])}–{fmt(r['range'][1])}. {r['reason']}" + (f" {r['note']}" if r.get("note") else "")
                for r in ratios if r["status"] == "warn"]
    warnings += [f"{s['label']}. {s['reason']}" for s in scope]
    if exp["warning"]:
        warnings.insert(0, exp["warning"])
    warnings += lesson_warn + [d for d in defaults_used if d.startswith("Lesson skipped")]
    for ln in boq["lines"]:
        if ln["materials_amount"] < 0:
            warnings.append(f"{ln['desc']}: labor ({fmt(ln['labor_amount'], 2)}) is more than the all-in amount "
                            f"({fmt(ln['amount'], 2)}). Check the productivity rate or the unit price.")
    values = q.flat()
    values.update({k: float(v) for k, v in tot.items()})
    values.update({"labor_total": float(labor_total), "materials_total": float(tot["direct_cost"] - labor_total),
                   "furniture": float(ff["furniture"]), "fees_total": float(ff["fees_total"]),
                   "project_total": float(ff["project_total"]), "currency": pb["currency"]})
    phase_names = {p["id"]: p["name"] for p in common["phases"]}
    scope_list = _scope(boq, ff, a, tot, phase_names, template, pb["currency"])
    res = {
        "tool": "house_estimate",
        "title": f"House estimate — {pb['name']} — {template['name']}, {pb['tiers'][tier]['label']} finish",
        "country": cc, "currency": pb["currency"], "units": a["units"],
        "formula": ("Amount = round(qty × all-in unit price, 2); Direct cost = Σ amounts; then General requirements, "
                    "Overhead and profit, Contingency and Tax, each round(previous subtotal × %, 2), in that order. "
                    "Labor = round(crew-days × crew daily cost, 2); Materials = Amount − Labor. "
                    "Project total = Construction total + Furniture + Fees (final prices, tax included)."),
        "system": {"id": a["system"], "name": pb["systems"][a["system"]]["name"],
                   "notes": pb["systems"][a["system"]].get("notes", [])},
        "finish": {"level": tier, "label": pb["tiers"][tier]["label"], "includes": pb["tiers"][tier]["includes"]},
        "furnished": {"level": a.get("furnished", "none"), "text": common["furnished_levels"][a.get("furnished", "none")]},
        "assumptions": a, "entries": entries, "conversions": conv, "defaults_used": defaults_used,
        "quantities": q.public(), "values": values,
        "boq": [{k: v for k, v in ln.items() if not k.startswith("_")} | {"labor": _pub(ln["labor"])}
                for ln in boq["lines"]],
        "skipped": boq["skipped"], "missing": boq["missing"],
        "markups": {"rates": {k: a["markups"][k] for k in ("general_requirements_pct", "overhead_profit_pct",
                                                           "contingency_pct", "tax_pct")},
                    "tax_name": a["markups"].get("tax_name", pb["markups"]["tax_name"]),
                    "amounts": {k: float(v) for k, v in tot.items()}},
        "fees": [{k: v for k, v in f.items() if not k.startswith("_")} for f in ff["fees"]],
        "furniture": {"amount": float(ff["furniture"]), "how": ff["furniture_how"]},
        "labor": {"total": float(labor_total), "daily_rates": {k: float(v) for k, v in boq["daily_rates"].items()},
                  "rate_basis": pb["labor"]["rate_basis"], "hours_per_day": pb.get("hours_per_day", 8),
                  "share_pct": r3(labor_total / tot["direct_cost"] * 100) if tot["direct_cost"] else 0.0},
        "schedule": sched, "materials": mats, "ratios": ratios, "scope_checks": scope, "code_checks": codes,
        "code_note": checks.MEMBER_NOTE, "scope": scope_list,
        "lessons_applied": applied, "experience": exp, "warnings": warnings,
        "risks": pb.get("risks", []), "label": pbm.LABEL, "prices_note": pricing.SAMPLE_NOTE,
        "rounding": ROUNDING_TEXT + " Quantities are summed and priced as rounded (3 decimals); each money line "
                    "is rounded to 2 decimals, then summed.",
        "disclaimer": DISCLAIMER,
        "notes": [checks.MEMBER_NOTE, f"Prices: {pricing.SAMPLE_NOTE}.", "All assumptions are " + pbm.LABEL + "."]
                 + [x["text"] for x in applied],
    }
    return res


def _apply_lesson(ls: dict, pb: dict, price_list: dict, extra_items: list, exclude: list) -> bool:
    """Apply one price / playbook / add / remove lesson. Raises on a bad lesson (the caller skips it)."""
    k = ls["kind"]
    if k == "price":
        if ls["code"] not in price_list:
            return False
        price_list[ls["code"]] = dict(price_list[ls["code"]], unit_price=_price_text(ls["code"], ls["unit_price"]), note="lesson")
    elif k == "playbook":
        lsn.set_path(pb, ls["path"], lsn.checked_playbook_value(pb, ls["path"], ls["value"]))
    elif k == "add_item":
        it = ls["item"]
        extra_items.append({"code": it["code"], "desc": it["desc"], "unit": norm_unit(it["unit"]), "basis": "fixed",
                            "qty": it["qty"], "phase": it["phase"], "trade": it["trade"], "added_by": "lesson"})
        price_list[it["code"]] = {"code": it["code"], "description": it["desc"], "unit": norm_unit(it["unit"]),
                                  "unit_price": _price_text(it["code"], it["unit_price"]), "note": "lesson"}
    elif k == "remove_item":
        exclude.append(ls["code"])
    else:
        return False
    return True


def _pub(lab):
    return None if not lab else {k: v for k, v in lab.items() if not k.startswith("_")}


def _scope(boq, ff, a, tot, names, template, cur="") -> list[dict]:
    """Full scope from permits to turnover, in the order of work."""
    rows = {p: [] for p in names}
    rows["permits"] += [f"{f['label']}: {cur} {fmt(f['amount'], 2)}".replace(":  ", ": ") for f in ff["fees"]]
    rows["mobilization"].append(f"In General requirements ({fmt(a['markups']['general_requirements_pct'])}% = "
                                f"{cur} {fmt(float(tot['general_requirements']), 2)})")
    for ln in boq["lines"]:
        rows[ln["phase"]].append(ln["desc"] + (
            f" ({ln['door_count']} doors, about {cur} {fmt(ln['price_per_door'], 2)} per door)"
            if ln.get("price_per_door") is not None else ""))
    rows["furnishing"].append(f"Furniture: {cur} {fmt(float(ff['furniture']), 2)} ({a.get('furnished', 'none')})")
    rows["turnover"].append("Clean-up, punch list and turnover (in General requirements)")
    return [{"phase": p, "name": names[p], "items": rows[p]} for p in names if rows[p]]


__all__ = ["assumptions", "house_estimate", "normalize", "experience_status"]
