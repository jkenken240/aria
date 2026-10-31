"""Checks after every estimate, like a senior estimator's instinct:

1. Benchmark ratios (cost per floor area, concrete per floor area, rebar per m3 by member, wall area per floor area,
   formwork per m3, labor share, trade shares). Ranges are TYPICAL values in the playbook (editable, and tuned by
   imported benchmarks). A ratio outside its range is a visible warning with a reason, never a silent pass.
2. Scope: a required work item that is missing (no price, removed) is a warning.
3. Code checks: PASS / FAIL / NOT CHECKED, ONLY from the library. A rule runs only when ARIA finds the quoted words
   in an indexed document; the citation is that document + section (or page). Otherwise:
   "Not in my library for <country>."
"""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal

from ..calcs.common import fmt, r3
from ..calcs.units import convert_value
from .assume import AREA_UNIT, VOL_UNIT, D

MEMBER_NOTE = "Member sizes are typical, not designed. A licensed civil engineer must design the structure."


def _rng(x):
    return [float(x[0]), float(x[1])]


def _status(v, rng):
    lo, hi = rng
    if v < lo:
        return "warn", "below"
    if v > hi:
        return "warn", "above"
    return "ok", ""


REASONS = {
    "cost_per_floor_area": {"below": "Cost per floor area is low for this finish level: a scope item or a quantity may be missing, or a price is too low.",
                            "above": "Cost per floor area is high for this finish level: check for a quantity error (for example a wrong unit or an extra zero) or a price that is too high. Very small houses also cost more per floor area (the kitchen and services do not shrink)."},
    "concrete_per_floor_area": {"below": "Too little concrete for the floor area: a structural member may be missing or too small.",
                                "above": "Too much concrete for the floor area: check member sizes and counts (possible 10× error)."},
    "walls_per_floor": {"below": "Wall area is low for the floor area: check the wall height, perimeter and interior walls.",
                        "above": "Wall area is high for the floor area: check the wall height, perimeter and interior wall length."},
    "formwork_per_concrete": {"below": "Formwork is low for the concrete volume: members look very large and squat; check sizes.",
                              "above": "Formwork is high for the concrete volume: members look very thin; check sizes."},
    "labor_share_pct": {"below": "Labor share is low: check productivity rates and crew sizes.",
                        "above": "Labor share is high: check productivity rates, crews and daily rates."},
    "trade_share_pct": {"below": "This trade is a small part of the total: a scope item may be missing.",
                        "above": "This trade is a big part of the total: check its quantities and prices."},
    "rebar": {"below": "Rebar factor is low for this member type: check the kg per m3 factor.",
              "above": "Rebar factor is high for this member type: check the kg per m3 factor (possible 10× error)."},
    "window_ratio_pct": {"below": "Window area is small for the floor area: check the window schedule (daylight and code minimum).",
                         "above": "Window area is very large for the floor area: check the window schedule (possible 10× error)."},
    "item_labor": {"below": "Labor share of this item is low: check its productivity rate.",
                   "above": "Labor share of this item is high (labor may be larger than the all-in rate): check the productivity and the rate."},
}


def ratio_checks(a: dict, q, pb: dict, boq: dict, totals: dict, ranges: dict | None = None,
                 tuned_note: str = "") -> list[dict]:
    rr = ranges or pb.get("ratios", {})
    tier = a.get("finish", "standard")
    native = pb["units"]
    au_n, vu_n = AREA_UNIT[native], VOL_UNIT[native]
    out = []

    def add(rid, label, value, unit, rng, kind=None, extra=""):
        if rng is None:
            return
        rng = _rng(rng)
        st, side = _status(value, rng)
        reason = REASONS.get(kind or rid, {}).get(side, "") if st == "warn" else ""
        out.append({"id": rid, "label": label, "value": value, "unit": unit, "range": rng, "status": st,
                    "reason": (reason + (" " + extra if extra else "")).strip(), "tuned": tuned_note})

    def nat(key):
        it = q.items.get(key)
        if it is None:
            return None
        v = float(it["_d"])
        u = it["unit"]
        tgt = {"m2": au_n, "ft2": au_n, "m3": vu_n, "yd3": vu_n}.get(u)
        return r3(convert_value(v, u, tgt)) if tgt and tgt != u else v

    fa = nat("floor_area")
    ct = float(totals["construction_total"])
    cpa = r3(Decimal(str(ct)) / Decimal(str(fa)))
    cfa = rr.get("cost_per_floor_area", {})
    crng = cfa.get(tier) if isinstance(cfa, dict) else cfa
    small = rr.get("small_house_area")
    extra = ""
    if crng and small and fa < float(small):
        crng = [float(crng[0]), r3(float(crng[1]) * 1.4)]
        extra = (f"(Range raised by 40% because the house is small: under {fmt(float(small))} {au_n}; "
                 "the kitchen, services and site costs do not shrink with the floor area.)")
    add("cost_per_floor_area", f"Cost per floor area ({tier})", cpa, f"{pb['currency']}/{au_n}", crng)
    if out and out[-1]["id"] == "cost_per_floor_area":
        out[-1]["money"] = float(Decimal(str(cpa)).quantize(Decimal("0.01"), rounding="ROUND_HALF_UP"))
    if extra and out and out[-1]["id"] == "cost_per_floor_area":
        out[-1]["note"] = extra
    conc = nat("concrete_total")
    if conc is not None:
        if native == "imperial":  # yd3 per ft2 is a tiny number: show yd3 per 100 ft2
            add("concrete_per_floor_area", "Concrete per floor area", r3(D(conc) / D(fa) * 100), f"{vu_n}/100 {au_n}",
                rr.get("concrete_per_floor_area"))
        else:
            add("concrete_per_floor_area", "Concrete per floor area", r3(D(conc) / D(fa)), f"{vu_n}/{au_n}",
                rr.get("concrete_per_floor_area"))
    lint = nat("lintels")
    if lint:
        wall = D(nat("exterior_wall_gross")) + D(nat("interior_wall_gross"))
        add("lintels_per_wall", "Lintels per wall area (gross)", float((D(lint) / wall).quantize(Decimal("0.0001"))),
            f"{vu_n}/{au_n}", rr.get("lintels_per_wall", [0.001, 0.015]))
    toil = int(a.get("toilets", 0) or 0)
    if toil and "tb_wall_tile" in q.items:
        add("tile_per_toilet", "Wall tiles per toilet and bath", r3(D(nat("tb_wall_tile")) / toil), au_n,
            rr.get("tile_per_toilet", [2, 45] if native == "metric" else [20, 480]))
    ext, intw = nat("exterior_wall"), nat("interior_wall")
    add("walls_per_floor", "Wall area (net) per floor area", r3((D(ext) + D(intw)) / D(fa)), "ratio",
        rr.get("walls_per_floor"))
    if "formwork_frame" in q.items:
        fw, frame = nat("formwork_frame"), nat("frame_concrete")
        add("formwork_per_concrete", "Formwork per frame concrete", r3(D(fw) / D(frame)), f"{au_n}/{vu_n}",
            rr.get("formwork_per_concrete"))
    direct = totals["direct_cost"]
    lab = sum((Decimal(str(ln["labor_amount"])) for ln in boq["lines"]), Decimal("0.00"))
    if direct:
        add("labor_share_pct", "Labor share of direct cost", r3(lab / direct * 100), "%", rr.get("labor_share_pct"))
        for trade, rng in (rr.get("trade_share_pct") or {}).items():
            amt = sum((ln["_amount"] for ln in boq["lines"] if ln["trade"] == trade), Decimal("0.00"))
            add(f"trade_share_{trade}", f"{trade.capitalize()} share of direct cost", r3(amt / direct * 100), "%",
                rng, kind="trade_share_pct")
    # rebar factors per member (only members that exist in this house)
    fac = a.get("factors", {}).get("rebar", {})
    mu_t = "kg" if a.get("units", "metric") == "metric" else "lb"
    mu_n = "kg" if native == "metric" else "lb"
    for mem, rng in (rr.get("rebar_kg_per_m3") or {}).items():
        if mem not in fac or mem not in q.items:
            continue
        v = float(fac[mem])
        if a.get("units", native) != native:
            v = r3(v * convert_value(1, mu_t, mu_n) / convert_value(1, VOL_UNIT[a["units"]], vu_n))
        add(f"rebar_{mem}", f"Rebar, {mem.replace('_', ' ')}", v, f"{mu_n}/{vu_n}", rng, kind="rebar")
    # window area against floor area (a 10x error in the window schedule shows here)
    add("window_ratio_pct", "Window area / floor area", q.items["window_ratio"]["value"], "%",
        rr.get("window_ratio_pct", [8, 40]))
    # no single item should take a very large part of the direct cost (a 10x error in a rate or quantity shows here)
    caps = rr.get("item_share_max_pct") or {"structure": 35, "other": 20}
    item_caps = {it["code"]: it.get("max_share_pct") for it in pb["items"]}
    if direct:
        for ln in boq["lines"]:
            share = r3(ln["_amount"] / direct * 100)
            cap = float(item_caps.get(ln["code"]) or caps.get(ln["trade"], caps.get("other", 20)))
            if share > cap:
                out.append({"id": f"item_share_{ln['code']}", "label": f"Share of direct cost, {ln['desc']}",
                            "value": share, "unit": "%", "range": [0.0, cap], "status": "warn",
                            "reason": "One item takes a very large part of the direct cost: check its quantity, "
                                      "unit and price (possible 10× error).", "tuned": ""})
    # labor share per item
    dflt = pb["labor"].get("item_share_range_pct")
    ranges_by_code = {it["code"]: it.get("labor_share_pct") for it in pb["items"]}
    for ln in boq["lines"]:
        if not ln.get("labor"):
            continue
        rng = ranges_by_code.get(ln["code"]) or dflt
        if rng is None:
            continue
        st, side = _status(ln["labor_share_pct"], _rng(rng))
        if st == "warn":
            out.append({"id": f"labor_{ln['code']}", "label": f"Labor share, {ln['desc']}",
                        "value": ln["labor_share_pct"], "unit": "%", "range": _rng(rng), "status": "warn",
                        "reason": REASONS["item_labor"][side], "tuned": ""})
    return out


def _required(it: dict, a: dict) -> bool:
    """required: true, or required_if: toilets / interior_walls (only when the house has them)."""
    cond = it.get("required_if")
    if cond == "toilets":
        return int(a.get("toilets", 0) or 0) > 0
    if cond == "interior_walls":
        return float((a.get("interior_wall") or {}).get("length", 0) or 0) > 0
    return bool(it.get("required"))


def scope_checks(a: dict, pb: dict, boq: dict, template: dict, excluded: list[str]) -> list[dict]:
    out = []
    for m in boq["missing"]:
        out.append({"id": f"scope_{m['code']}", "label": f"Missing scope item: {m['desc']}", "status": "warn",
                    "reason": f"A {template['name'].lower()} always needs this item ({m['reason']})."})
    from .pricing import item_applies
    for code in excluded:
        it = next((i for i in pb["items"] if i["code"] == code), None)
        if it and _required(it, a) and item_applies(it, a):
            out.append({"id": f"scope_{code}", "label": f"Missing scope item: {it['desc']}", "status": "warn",
                        "reason": f"This item was removed, but a {template['name'].lower()} always needs it."})
    have = {ln["phase"] for ln in boq["lines"]}
    for ph in ("site_prep", "structure", "masonry", "roofing", "mepf", "finishes", "fixtures"):
        if ph in template["scope"] and ph not in have:
            out.append({"id": f"phase_{ph}", "label": f"No work items in phase '{ph}'", "status": "warn",
                        "reason": "Every house has work in this phase. Something is missing from the BOQ."})
    return out


# ---------------------------------------------------------------- code checks (library only)
def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", "", s)


def find_rule(country: str, rule: dict) -> dict | None:
    """Search the library; return the hit whose text contains ALL quoted words (spaces ignored)."""
    from .. import kb
    try:
        res = kb.search(country, rule["query"], limit=10)
    except Exception:  # noqa: BLE001 - no library / bad query -> not checked
        return None
    quotes = [_norm(x) for x in rule["quotes"]]
    for h in res.get("hits", []):
        txt = _norm(h["text"])
        if all(qq in txt for qq in quotes):
            return h
    return None


def _metric_values(a: dict, q, boq: dict) -> dict:
    toM = 1.0 if a.get("units", "metric") == "metric" else 0.3048

    def ln(path):
        cur = a
        for p in path.split("."):
            cur = cur.get(p) if isinstance(cur, dict) else None
        return None if cur is None else float(cur) * toM
    out = {}
    if int(a.get("bedrooms", 0) or 0) > 0 and ln("bedroom.l") and ln("bedroom.w"):
        out["min_bedroom_area"] = (r3(ln("bedroom.l") * ln("bedroom.w")), "m2")
        out["min_bedroom_dim"] = (r3(min(ln("bedroom.l"), ln("bedroom.w"))), "m")
    if int(a.get("toilets", 0) or 0) > 0 and ln("tb_room.l") and ln("tb_room.w"):
        out["tb_area"] = (r3(ln("tb_room.l") * ln("tb_room.w")), "m2")
        out["tb_least_dim"] = (r3(min(ln("tb_room.l"), ln("tb_room.w"))), "m")
    out["height"] = (r3(ln("height")), "m")
    out["window_ratio_pct"] = (q.items["window_ratio"]["value"], "%")
    codes = {x["code"] for x in boq["lines"]}
    out["septic_ok"] = (1 if a.get("sewer_available") or "septic_tank" in codes else 0, "")
    out["toilets_count"] = (int(a.get("toilets", 0) or 0), "")
    return out


def _show(v, unit, units):
    """Metric value for the code check; for an imperial estimate show ft / ft2 first, metric in brackets."""
    if units == "imperial" and unit in ("m", "m2"):
        iu = {"m": "ft", "m2": "ft2"}[unit]
        return f"{fmt(r3(convert_value(float(v), unit, iu)))} {iu} ({fmt(v)} {unit})"
    return f"{fmt(v)} {unit}".strip()


OPS = {">=": lambda x, y: x >= y - 1e-9, "<=": lambda x, y: x <= y + 1e-9, "==": lambda x, y: abs(x - y) < 1e-9}
OP_TXT = {">=": "at least", "<=": "at most", "==": ""}


def code_checks(a: dict, q, pb: dict, boq: dict) -> list[dict]:
    cc = pb["country"]
    vals = _metric_values(a, q, boq)
    out = []
    for rule in pb.get("code_checks", []):
        has_rule = rule.get("value") is not None and bool(rule.get("quotes"))
        need = f"{OP_TXT[rule['op']]} {fmt(rule['value'])} {rule['unit']}".strip() if has_rule else "—"
        if not has_rule:
            pass
        elif rule["metric"] in ("septic_ok",):
            need = "septic tank (or sewer connection) included"
        elif rule["metric"] == "toilets_count":
            need = "at least 1 toilet and bath (water closet, lavatory, bath or shower)"
        # the code value is shown only together with its citation (see below)
        row = {"id": rule["id"], "label": rule["label"], "required": "—", "actual": "", "status": "NOT CHECKED",
               "citation": "", "quote": "", "message": ""}
        mv = vals.get(rule["metric"])
        if mv is None:
            row["message"] = "Not part of this house (nothing to check)."
            out.append(row)
            continue
        v, unit = mv
        if rule["metric"] == "septic_ok":
            row["actual"] = "sewer connection" if a.get("sewer_available") else {1: "septic tank included", 0: "missing"}[v]
        else:
            row["actual"] = _show(v, unit, a.get("units", "metric"))
        hit = find_rule(cc, rule) if has_rule else None
        if hit is None:
            row["message"] = f"Not in my library for {cc}."
            out.append(row)
            continue
        ok = OPS[rule["op"]](float(v), float(rule["value"]))
        row.update(status="PASS" if ok else "FAIL", citation=hit["citation"], quote=" … ".join(rule["quotes"]), required=need,
                   message="" if ok else f"Below the code value ({need}). Change the design or check with your engineer.")
        out.append(row)
    return out


__all__ = ["ratio_checks", "scope_checks", "code_checks", "find_rule", "MEMBER_NOTE"]
