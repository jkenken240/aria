"""Cost estimate: quantity × unit price, contingency, tax.

Money uses decimal.Decimal. Each line is rounded to 2 decimals (ROUND_HALF_UP),
then lines are summed. Contingency and tax are each rounded once.
"""
from __future__ import annotations

from decimal import Decimal

from .common import ARIAError, Result, fmt, money, norm_system, r3, to_decimal
from .units import convert_value, kind_of, label, norm_unit


def _profile(country):
    from ..codes.profiles import get_profile
    return get_profile(country)


def cost_estimate(inp: dict) -> dict:
    prof = _profile(inp.get("country"))
    code = prof["code"]
    currency = str(inp.get("currency") or prof["currency"]).upper()
    cont_pct = to_decimal(inp.get("contingency_pct", 0) or 0, "contingency_pct")
    tax_name = str(inp.get("tax_name") or prof["tax"]["name"])
    tax_pct = to_decimal(inp.get("tax_pct", prof["tax"]["rate_pct"]) if inp.get("tax_pct") is not None
                         else prof["tax"]["rate_pct"], "tax_pct")
    if cont_pct < 0 or cont_pct > 100:
        raise ARIAError("contingency_pct must be between 0 and 100")
    if tax_pct < 0 or tax_pct > 100:
        raise ARIAError("tax_pct must be between 0 and 100")
    items = inp.get("items")
    if not isinstance(items, list) or not items:
        raise ARIAError("no items to estimate")

    res = Result("cost_estimate", f"Cost estimate — {prof['name']} ({currency})")
    res.units = norm_system(inp["units"]) if inp.get("units") else prof["default_units"]
    res.formula = ("Line amount = round(qty × unit price, 2);  Direct cost = Σ lines;  "
                   "Contingency = round(direct × c%, 2);  Subtotal = direct + contingency;  "
                   f"{tax_name} = round(subtotal × t%, 2);  Total = subtotal + {tax_name}")
    res.add_input("country", code)
    res.add_input("currency", currency)
    res.add_input("contingency", float(cont_pct), "%")
    res.add_input(tax_name, float(tax_pct), "%")
    if currency != prof["currency"]:
        res.note(f"Currency {currency} differs from the {code} default ({prof['currency']}).")

    lines = []
    direct = Decimal("0.00")
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            raise ARIAError(f"item {i + 1} must be an object")
        desc = str(it.get("desc") or it.get("description") or f"Item {i + 1}")
        qty = to_decimal(it.get("qty"), f"qty of '{desc}'")
        if qty <= 0:
            raise ARIAError(f"quantity must be greater than zero: '{desc}' qty = {qty}")
        if not it.get("unit"):
            raise ARIAError(f"missing unit for '{desc}'")
        unit = norm_unit(it["unit"])
        if it.get("unit_price") is None:
            raise ARIAError(f"missing unit price for '{desc}'")
        price = to_decimal(it["unit_price"], f"unit price of '{desc}'")
        if price < 0:
            raise ARIAError(f"unit price must not be negative: '{desc}'")
        price_unit = norm_unit(it.get("price_unit") or unit)
        conv_text = ""
        q_used = qty
        if price_unit != unit:
            if kind_of(unit) != kind_of(price_unit):
                raise ARIAError(f"'{desc}': quantity unit {unit} does not match price unit {price_unit} "
                                f"(cannot convert {kind_of(unit)} to {kind_of(price_unit)})")
            q_used = Decimal(repr(r3(convert_value(float(qty), unit, price_unit))))
            conv_text = f"{fmt(float(qty))} {label(unit)} = {fmt(float(q_used))} {label(price_unit)}"
            res.conversion(f"{desc}: {conv_text}")
        amount = money(q_used * price)
        direct += amount
        lines.append({"desc": desc, "qty": float(q_used), "unit": price_unit, "unit_price": float(price),
                      "amount": float(amount), "amount_str": str(amount), "conversion": conv_text,
                      "original_qty": float(qty), "original_unit": unit,
                      "price_code": it.get("price_code", "")})
        res.step(f"{desc}: {fmt(float(q_used))} {label(price_unit)} × {fmt(price, 2)} = {fmt(amount, 2)}"
                 + (f"  (converted: {conv_text})" if conv_text else ""))

    contingency = money(direct * cont_pct / 100)
    subtotal = direct + contingency
    tax = money(subtotal * tax_pct / 100)
    total = subtotal + tax
    res.step(f"Direct cost = {fmt(direct, 2)}")
    res.step(f"Contingency = {fmt(direct, 2)} × {fmt(float(cont_pct))}% = {fmt(contingency, 2)}")
    res.step(f"Subtotal = {fmt(direct, 2)} + {fmt(contingency, 2)} = {fmt(subtotal, 2)}")
    res.step(f"{tax_name} = {fmt(subtotal, 2)} × {fmt(float(tax_pct))}% = {fmt(tax, 2)}")
    res.step(f"Total = {fmt(subtotal, 2)} + {fmt(tax, 2)} = {fmt(total, 2)} {currency}")

    res.values.update({
        "country": code, "currency": currency, "tax_name": tax_name,
        "contingency_pct": float(cont_pct), "tax_pct": float(tax_pct),
        "lines": lines,
        "line_amounts": [ln["amount"] for ln in lines],
        "direct_cost": float(direct), "contingency": float(contingency),
        "subtotal": float(subtotal), "tax": float(tax), "total": float(total),
        "money_str": {"direct_cost": str(direct), "contingency": str(contingency), "subtotal": str(subtotal),
                      "tax": str(tax), "total": str(total)},
    })
    for ln in lines:
        res.add_output(ln["desc"], f"{ln['amount']:,.2f}", currency)
    res.add_output("Direct cost", f"{direct:,.2f}", currency)
    res.add_output(f"Contingency ({fmt(float(cont_pct))}%)", f"{contingency:,.2f}", currency)
    res.add_output("Subtotal", f"{subtotal:,.2f}", currency)
    res.add_output(f"{tax_name} ({fmt(float(tax_pct))}%)", f"{tax:,.2f}", currency)
    res.add_output("TOTAL", f"{total:,.2f}", currency)
    res.note("Prices are SAMPLE values — not market rates — unless you entered your own.")
    res.note(f"Tax rate is a sample default for {code}; confirm the correct rate for your project.")
    return res.build()
