"""Price the house BOQ: all-in rates, materials + labor split, markups, fees, furniture, schedule, materials list.

Money uses decimal.Decimal, ROUND_HALF_UP, 2 decimals. Each money line is rounded, then lines are summed.
Markups are applied in this order, each rounded once:
  direct cost -> general requirements -> overhead and profit -> contingency -> tax = construction total.
Furniture and fees are final prices (tax included): no markups, no extra tax.
Project total = construction total + furniture + fees.

Labor split (Ken's rule): the BOQ uses all-in rates (materials + labor). For each line:
  crew-days = quantity / productivity (3 decimals)
  labor     = crew-days × crew daily cost (2 decimals)
  materials = amount − labor
"""
from __future__ import annotations

import csv
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

from ..calcs.common import ARIAError, fmt, money, r3
from ..calcs.units import convert_value, kind_of, norm_unit
from ..paths import SAMPLE_DIR, data_dir
from .assume import AREA_UNIT, LEN_UNIT, D

SAMPLE_NOTE = "SAMPLE — not market rates"


# ---------------------------------------------------------------- price lists
def price_file(cc: str) -> Path:
    user = data_dir() / f"house_prices_{cc.lower()}.csv"
    return user if user.is_file() else SAMPLE_DIR / f"house_prices_{cc.lower()}_sample.csv"


def load_prices(cc: str, tier: str | None = None) -> dict:
    """{tier: {code: {...}}} or {code: {...}} for one tier."""
    p = price_file(cc)
    if not p.is_file():
        raise ARIAError(f"no house price list for {cc} ({p.name})")
    book: dict[str, dict] = {}
    for r in csv.DictReader(p.read_text(encoding="utf-8-sig").splitlines()):
        if not r.get("item_code"):
            continue
        book.setdefault(r["tier"].strip().lower(), {})[r["item_code"].strip()] = {
            "code": r["item_code"].strip(), "description": r["description"], "unit": norm_unit(r["unit"]),
            "unit_price": r["unit_price"].strip(), "note": r.get("note") or SAMPLE_NOTE}
    if tier is None:
        return book
    if tier not in book:
        raise ARIAError(f"the {cc} house price list has no '{tier}' prices")
    return book[tier]


def save_price(cc: str, tier: str, code: str, unit_price) -> dict:
    """Edit one house price. The edited list is saved in the data folder (the sample file is never changed)."""
    from ..calcs.common import to_decimal
    v = to_decimal(unit_price, "unit_price")
    if v < 0:
        raise ARIAError("unit price must not be negative")
    src = price_file(cc)
    rows = list(csv.DictReader(src.read_text(encoding="utf-8-sig").splitlines()))
    hit = [r for r in rows if r["tier"].lower() == tier and r["item_code"] == code]
    if not hit:
        raise ARIAError(f"no {tier} price for '{code}' in {cc}")
    hit[0]["unit_price"] = str(v)
    hit[0]["note"] = "edited by user"
    dst = data_dir() / f"house_prices_{cc.lower()}.csv"
    with dst.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return load_prices(cc, tier)[code]


# ---------------------------------------------------------------- helpers
def _daily_rates(pb: dict) -> dict:
    lab = pb["labor"]
    hrs = D(pb.get("hours_per_day", 8))
    out = {}
    for trade, rate in lab["rates"].items():
        out[trade] = money(D(rate) * hrs) if lab.get("rate_basis") == "hourly" else money(D(rate))
    return out


def _native_area(q, value: Decimal, pb: dict) -> Decimal:
    nat = AREA_UNIT[pb["units"]]
    if q.au == nat:
        return value
    return Decimal(str(r3(convert_value(float(value), q.au, nat))))


def _native(q, key: str, pb: dict) -> Decimal:
    it = q.items.get(key)
    if it is None:
        raise ARIAError(f"quantity '{key}' is not available for this construction system")
    v = it["_d"]
    unit = it["unit"]
    try:
        k = kind_of(unit)
    except ARIAError:
        return v
    nat = {"length": LEN_UNIT, "area": AREA_UNIT}.get(k)
    if nat and unit != nat[pb["units"]]:
        return Decimal(str(r3(convert_value(float(v), unit, nat[pb["units"]]))))
    return v


def item_applies(item: dict, a: dict) -> bool:
    storeys = int(a.get("storeys", 1))
    if storeys < item.get("storeys_min", 1):
        return False
    if storeys > item.get("storeys_max", 9):
        return False
    w = item.get("when")
    sewer = bool(a.get("sewer_available"))
    if w == "no_sewer" and sewer or w == "sewer" and not sewer:
        return False
    if w == "flat_roof" and a.get("roof", {}).get("type") != "flat":
        return False
    if w == "pitched_roof" and a.get("roof", {}).get("type") == "flat":
        return False
    if w and w.startswith("foundation:") and a.get("foundation") != w.split(":", 1)[1]:
        return False
    systems = item.get("systems")
    if systems and a.get("system") not in systems:
        return False
    return True


# ---------------------------------------------------------------- BOQ
def price_boq(a: dict, q, pb: dict, prices: dict, extra_items: list | None = None) -> dict:
    tier = a.get("finish", "standard")
    daily = _daily_rates(pb)
    ref = D(pb["rules"].get("lot_reference_floor_area", 0) or 0)
    fa_nat = _native_area(q, q.get("floor_area"), pb)
    lines, skipped, missing = [], [], []
    for item in list(pb["items"]) + list(extra_items or []):
        if not item_applies(item, a):
            continue
        code = item["code"]
        p = prices.get(code)
        if p is None:
            from .checks import _required
            (missing if _required(item, a) else skipped).append(
                {"code": code, "desc": item["desc"], "reason": f"no {tier} price for this item"})
            continue
        punit = norm_unit(p["unit"])
        basis = item["basis"]
        conv = ""
        if basis == "lot":
            qty, qformula = Decimal(1), "1 lot"
        elif basis == "lot_scaled":
            lot_min = D(pb["rules"].get("lot_min_qty", 1))
            scaled = Decimal(str(r3(fa_nat / ref))) if ref else Decimal(1)
            if ref and scaled > lot_min:
                qty = scaled
                qformula = (f"{fmt(float(fa_nat))} / {fmt(float(ref))} (one lot is priced for a "
                            f"{fmt(float(ref))} {AREA_UNIT[pb['units']]} house)")
            else:
                qty = lot_min
                qformula = f"{fmt(float(lot_min))} lot (minimum)" if lot_min != 1 else "1 lot"
        elif basis == "lot_per_door":
            ref_d = D(pb["rules"].get("lot_reference_doors", 1))
            lot_min = D(pb["rules"].get("lot_min_qty", 1))
            nd = q.get("doors_count")
            scaled = Decimal(str(r3(nd / ref_d)))
            qty = scaled if scaled > lot_min else lot_min
            qformula = (f"{int(nd)} doors / {fmt(float(ref_d))} (one lot is priced for {fmt(float(ref_d))} doors)"
                        if qty == scaled else (f"{fmt(float(lot_min))} lot (minimum)" if lot_min != 1 else "1 lot"))
        elif basis == "per_toilet":
            qty = Decimal(int(a.get("toilets", 1)))
            qformula = f"{int(qty)} toilet and bath(s)"
        elif basis == "fixed":
            qty, qformula = D(item["qty"]), "fixed quantity"
        else:
            it = q.items.get(basis)
            if it is None:
                skipped.append({"code": code, "desc": item["desc"], "reason": f"quantity '{basis}' not used here"})
                continue
            qty, qformula = it["_d"], f"{it['name']}"
            if it["unit"] != punit:
                try:
                    cq = r3(convert_value(float(qty), it["unit"], punit))
                except ARIAError:
                    raise ARIAError(f"{item['desc']}: quantity unit {it['unit']} cannot match price unit {punit}")
                conv = f"{fmt(float(qty))} {it['unit']} = {fmt(cq)} {punit}"
                qty = Decimal(str(cq))
        try:
            price = D(p["unit_price"])
        except Exception:  # noqa: BLE001 - a typing mistake in a price list
            raise ARIAError(f"unit price for {code} must be a number (got '{p['unit_price']}')")
        if price < 0:
            raise ARIAError(f"unit price for {code} must not be negative")
        amount = money(qty * price)
        lab = _labor(item.get("labor"), qty, q, pb, daily)
        line = {"code": code, "desc": item["desc"], "phase": item["phase"], "trade": item["trade"],
                "qty": float(qty), "unit": punit, "qty_formula": qformula, "conversion": conv,
                "unit_price": float(price), "amount": float(amount), "_amount": amount,
                "labor": lab, "added_by": item.get("added_by", "")}
        if basis == "lot_per_door" and q.get("doors_count"):
            ref_d = D(pb["rules"].get("lot_reference_doors", 1))
            line["door_count"] = int(q.get("doors_count"))
            line["price_per_door"] = float(money(price / ref_d))  # one lot is priced for ref_d doors
        lab_amt = lab["_amount"] if lab else Decimal("0.00")
        line["labor_amount"] = float(lab_amt)
        line["materials_amount"] = float(amount - lab_amt)
        line["labor_share_pct"] = r3(lab_amt / amount * 100) if amount else 0.0
        lines.append(line)
    direct = sum((ln["_amount"] for ln in lines), Decimal("0.00"))
    return {"lines": lines, "direct": direct, "skipped": skipped, "missing": missing, "daily_rates": daily}


def _labor(lab: dict | None, qty: Decimal, q, pb: dict, daily: dict) -> dict | None:
    if not lab:
        return None
    crew = lab.get("crew") or {}
    for t in crew:
        if t not in daily:
            raise ARIAError(f"labor trade '{t}' has no rate in the {pb['country']} playbook")
    cost = sum((daily[t] * int(n) for t, n in crew.items()), Decimal("0.00"))
    if "driver" in lab:
        dq = _native(q, lab["driver"], pb)
        days = Decimal(str(r3(dq / D(lab["rate"]))))
        how = f"{fmt(float(dq))} {lab['driver'].replace('_', ' ')} / {fmt(lab['rate'])} per crew-day"
    elif "crew_days" in lab:
        days = Decimal(str(r3(D(lab["crew_days"]) * qty)))
        how = f"{fmt(lab['crew_days'])} crew-days × {fmt(float(qty))}"
    else:
        days = Decimal(str(r3(qty / D(lab["rate"]))))
        how = f"{fmt(float(qty))} / {fmt(lab['rate'])} per crew-day"
    amount = money(days * cost)
    return {"crew": {t: int(n) for t, n in crew.items()}, "crew_daily_cost": float(cost), "crew_days": float(days),
            "_days": days, "formula": how, "amount": float(amount), "_amount": amount}


def markups(direct: Decimal, mk: dict) -> dict:
    gr = money(direct * D(mk["general_requirements_pct"]) / 100)
    s1 = direct + gr
    ohp = money(s1 * D(mk["overhead_profit_pct"]) / 100)
    s2 = s1 + ohp
    cont = money(s2 * D(mk["contingency_pct"]) / 100)
    s3 = s2 + cont
    tax = money(s3 * D(mk["tax_pct"]) / 100)
    return {"direct_cost": direct, "general_requirements": gr, "subtotal_after_gr": s1, "overhead_profit": ohp,
            "subtotal_after_ohp": s2, "contingency": cont, "subtotal_before_vat": s3, "vat": tax,
            "construction_total": s3 + tax}


def fees_and_furniture(pb: dict, a: dict, construction_total: Decimal, fee_amounts: dict | None = None,
                       furniture_amount=None) -> dict:
    fees = []
    for f in pb["fees"]:
        given = (fee_amounts or {}).get(f["code"])
        if given is not None:
            amt, how = money(D(given)), "entered by user (final price, tax included)"
            pct = None
        else:
            pct = D(f["default_pct"])
            amt = money(construction_total * pct / 100)
            how = f"{fmt(float(pct))}% × construction total (typical range {fmt(f['range_pct'][0])}–{fmt(f['range_pct'][1])}%)"
        fees.append({"code": f["code"], "label": f["label"], "amount": float(amt), "_amount": amt, "how": how,
                     "pct": float(pct) if pct is not None else None})
    furn = a.get("furnished", "none")
    if furniture_amount is not None:
        fa = money(D(furniture_amount))
        fhow = "entered by user (final price, tax included)"
    else:
        fa = money(D(pb["furniture"][a.get("finish", "standard")][furn]))
        fhow = f"{furn} furniture package, {a.get('finish', 'standard')} level (lot, final price, tax included)"
    fee_total = sum((x["_amount"] for x in fees), Decimal("0.00"))
    return {"fees": fees, "fees_total": fee_total, "furniture": fa, "furniture_how": fhow,
            "project_total": construction_total + fa + fee_total}


def schedule(lines: list[dict], pb: dict, phases: list[dict]) -> dict:
    sc = pb["schedule"]
    crews = sc.get("crews", {})
    by_phase: dict[str, Decimal] = {}
    by_trade: dict[str, Decimal] = {}
    for ln in lines:
        lab = ln.get("labor")
        if not lab:
            continue
        by_phase[ln["phase"]] = by_phase.get(ln["phase"], Decimal(0)) + lab["_days"]
        for t, n in lab["crew"].items():
            by_trade[t] = by_trade.get(t, Decimal(0)) + lab["_days"] * n
    rows = []
    total_days = 0
    fixed = sc.get("fixed_days", {})
    for ph in phases:
        pid = ph["id"]
        if pid in fixed:
            d = int(fixed[pid])
            rows.append({"phase": pid, "name": ph["name"], "crew_days": None, "crews": None, "working_days": d,
                         "how": "fixed (in General requirements)"})
            total_days += d
            continue
        if pid not in by_phase:
            continue
        cd = by_phase[pid]
        n = int(crews.get(pid, 1))
        d = int((cd / n).to_integral_value(rounding=ROUND_CEILING))
        rows.append({"phase": pid, "name": ph["name"], "crew_days": r3(cd), "crews": n, "working_days": d,
                     "how": f"{fmt(r3(cd))} crew-days / {n} crew(s), rounded up"})
        total_days += d
    wpw = int(pb.get("working_days_per_week", 5))
    cal = int((Decimal(total_days) * 7 / wpw).to_integral_value(rounding=ROUND_CEILING))
    weeks = int((Decimal(cal) / 7).to_integral_value(rounding=ROUND_CEILING))
    pmin, pmax = sc.get("permits_calendar_days", [0, 0])
    return {"phases": rows, "working_days": total_days, "working_days_per_week": wpw, "calendar_days": cal,
            "weeks": weeks, "permits_calendar_days": [pmin, pmax],
            "trade_days": {t: r3(v) for t, v in sorted(by_trade.items())},
            "trade_days_1dp": {t: round(float(r3(v)), 1) for t, v in sorted(by_trade.items())},
            "note": (f"Phases run one after another (a simple, safe plan). Calendar days = working days × 7 / {wpw}, "
                     f"rounded up. Permits and plans take about {pmin}–{pmax} calendar days before site work starts "
                     "(not included).")}


def materials(q, pb: dict) -> list[dict]:
    out = []
    for m in pb.get("materials", []):
        terms = m.get("terms") or [[m["basis"], m.get("factor", 1)]]
        total, parts, ok = Decimal(0), [], True
        for basis, factor in terms:
            v = q.get(basis)
            if v is None and basis.endswith("_pcs"):
                v = q.get(basis[:-4])
            if v is None:
                ok = False
                break
            total += v * D(factor)
            parts.append(f"{fmt(float(v))} × {fmt(factor)}")
        if not ok:
            continue
        if m.get("round") == "up":
            val = int(total.to_integral_value(rounding=ROUND_CEILING))
            how = " + ".join(parts) + ", rounded up"
        else:
            val = r3(total)
            how = " + ".join(parts)
        if m.get("waste_pct"):
            w = D(m["waste_pct"])
            tot2 = total * (1 + w / 100)
            val = int(tot2.to_integral_value(rounding=ROUND_CEILING)) if m.get("round") == "up" else r3(tot2)
            how += f", plus {fmt(float(w))}% waste"
        out.append({"name": m["name"], "unit": m["unit"], "value": val, "formula": how, "tag": "typical factor",
                    "waste_pct": float(m.get("waste_pct", 0))})
    return out


__all__ = ["load_prices", "save_price", "price_boq", "markups", "fees_and_furniture", "schedule", "materials",
           "item_applies", "SAMPLE_NOTE"]
