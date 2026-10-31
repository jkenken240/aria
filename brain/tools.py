"""Tools the brain can call. A plugin list: engine calc tools + library search + estimate + export.

Stage 4 (PC control) adds tools by appending to BRAIN_TOOLS.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from engine.calcs import CALC_TOOLS, ARIAError, run_tool
from engine.calcs.units import convert_value, kind_of, norm_unit
from engine.codes.profiles import get_profile, normalize_country

SUMMARY_SKIP = {"segments", "layers"}


def summarize(result: dict) -> str:
    """Compact JSON of a result for the LLM (the full result goes to the UI card)."""
    vals = {k: v for k, v in result.get("values", {}).items() if k not in SUMMARY_SKIP}
    if "lines" in vals and isinstance(vals["lines"], list) and len(vals["lines"]) > 20:
        vals["lines"] = vals["lines"][:20]
    out = {k: result.get(k) for k in ("title", "formula", "inputs", "conversions", "notes") if result.get(k)}
    # outputs as display strings (3 decimals) so the brain repeats them exactly as the card shows them
    out["outputs"] = [{"name": o["name"], "value": (f"{o['value']:,.3f}" if isinstance(o["value"], float) else o["value"]),
                       "unit": o["unit"]} for o in result.get("outputs", [])]
    out["values"] = vals
    if "batch" in result:
        out = {"batch": [json.loads(summarize(r)) for r in result["batch"]]}
    return json.dumps(out, ensure_ascii=False, default=str)


class Context:
    """What a tool can see: the chat session, the database and the country."""

    def __init__(self, session, db):
        self.session = session
        self.db = db
        self.cards: list[dict] = []
        self.kb_misses: list[str] = []
        self.kb_hits: list[dict] = []
        self.warnings: list[str] = []
        self.invalid_calls = 0
        self.failed: str | None = None
        self.retry_log: list[str] = []


# ------------------------------------------------------------------ handlers
def coerce_args(schema: dict, args: dict) -> dict:
    """Small local models often send a list or object as JSON text ("[0, 20, 40]").
    Turn such text back into a real list/object when the schema expects one. Nothing else is changed."""
    props = schema.get("properties", {})
    out = dict(args)
    for k, v in args.items():
        want = props.get(k, {}).get("type")
        if want in ("array", "object") and isinstance(v, str):
            try:
                parsed = json.loads(v)
            except ValueError:
                parsed = None
            if want == "array" and parsed is None and "," in v:
                parsed = [x.strip() for x in v.strip("[] ").split(",") if x.strip()]
            if (want == "array" and isinstance(parsed, list)) or (want == "object" and isinstance(parsed, dict)):
                out[k] = parsed
    return out


def _calc_handler(name):
    def handler(ctx: Context, args: dict):
        args = coerce_args(CALC_TOOLS[name]["schema"], dict(args or {}))
        if name == "unit_convert" and isinstance(args, dict) and args.get("from") and args.get("to"):
            try:
                same = norm_unit(str(args["from"])) == norm_unit(str(args["to"]))
            except ARIAError:
                same = False
            if same:  # a tool call that does nothing is never run
                raise ARIAError(f"no conversion needed: the value is already in {args['to']}; do not call "
                                "unit_convert, use the value as it is")
        if name not in ("unit_convert", "cost_estimate") and "units" not in args and ctx.session.units:
            args["units"] = ctx.session.units
        if name == "cost_estimate":
            args.setdefault("country", ctx.session.country or None)
        res = run_tool(name, args)
        ctx.session.add_result(res)
        ctx.cards.append({"type": "calc", "result": res})
        return res
    return handler


def build_estimate_items(ctx: Context, country: str, result_ids=None) -> tuple[list[dict], list[str]]:
    items, warns = [], []
    for res in ctx.session.results:
        if result_ids and res.get("id") not in result_ids:
            continue
        for ln in res.get("estimate_lines", []):
            p = ctx.db.price(country, ln["price_code"])
            if not p:
                warns.append(f"No unit price for {ln['price_code']} ({ln['desc']}) in {country}; line skipped. "
                             f"Add it in Unit Prices.")
                continue
            try:
                if kind_of(ln["unit"]) != kind_of(p["unit"]):
                    warns.append(f"{ln['desc']}: quantity unit {ln['unit']} cannot match price unit {p['unit']}; line skipped.")
                    continue
            except ARIAError as e:
                warns.append(f"{ln['desc']}: {e}; line skipped.")
                continue
            items.append({"desc": ln["desc"], "qty": ln["qty"], "unit": ln["unit"], "unit_price": p["unit_price_str"],
                          "price_unit": p["unit"], "price_code": p["item_code"]})
    return items, warns


def make_estimate(ctx: Context, args: dict):
    country = args.get("country") or ctx.session.country
    if not country:
        raise ARIAError("no country set; ask the user which country (PH, AU, CA, US, AE, IT)")
    country = normalize_country(country)
    items, warns = build_estimate_items(ctx, country, args.get("result_ids"))
    if not items:
        raise ARIAError("no quantities with prices in this chat yet; run some calculations first")
    prof = get_profile(country)
    inp = {"country": country, "contingency_pct": args.get("contingency_pct", 10),
           "tax_name": args.get("tax_name") or prof["tax"]["name"],
           "tax_pct": args.get("tax_pct", prof["tax"]["rate_pct"]), "items": items,
           "units": ctx.session.units or prof["default_units"]}
    res = run_tool("cost_estimate", inp)
    for w in warns:
        res["notes"].append(w)
    ctx.warnings += warns
    ctx.session.add_result(res)
    ctx.session.last_estimate = res
    ctx.cards.append({"type": "calc", "result": res})
    return res


def export_excel(ctx: Context, args: dict):
    from engine.excel import export_report
    s = ctx.session
    results = [r for r in s.results if r["tool"] != "cost_estimate"]
    if not results and not s.last_estimate:
        raise ARIAError("nothing to export yet; run a calculation first")
    project = {"name": args.get("title") or s.project_name or "ARIA chat session", "country": s.country,
               "units": s.units}
    path = export_report(project, results, s.last_estimate, brain=s.brain_name)
    card = {"type": "file", "path": str(path), "name": Path(path).name,
            "sheets": ["Summary", "Inputs", "Calculations", "Estimate", "Notes & Disclaimer"]}
    ctx.cards.append(card)
    return {"file": str(path), "sheets": card["sheets"], "has_estimate": bool(s.last_estimate)}


def search_code_library(ctx: Context, args: dict):
    from engine import kb
    country = args.get("country") or ctx.session.country
    if not country:
        raise ARIAError("no country set; ask the user which country (PH, AU, CA, US, AE, IT)")
    try:
        limit = max(1, min(10, int(args.get("limit", 4) or 4)))
    except (TypeError, ValueError):
        limit = 4
    res = kb.search(country, args.get("query", ""), limit=limit)
    if res["found"]:
        ctx.kb_hits += res["hits"]
    else:
        ctx.kb_misses.append(res["country"])
    ctx.cards.append({"type": "citations", "search": res})
    slim = copy.deepcopy(res)
    for h in slim["hits"]:
        h.pop("snippet", None)
        h["text"] = h["text"][:1200]
    return slim


def read_dxf(ctx: Context, args: dict):
    from engine.dxf_tools import read_dxf as rd
    if not args.get("path"):
        raise ARIAError("missing path of the DXF file")
    res = rd(args["path"])
    ctx.session.add_result(res)
    ctx.cards.append({"type": "calc", "result": res})
    return res


def load_cross_sections(ctx: Context, args: dict):
    from engine.csv_tools import parse_cross_sections
    p = Path(args.get("path", ""))
    if not p.is_file():
        raise ARIAError(f"CSV file not found: {p}")
    inp = parse_cross_sections(p.read_text(encoding="utf-8-sig"))
    inp.pop("labels", None)
    notes = inp.pop("notes", [])
    if ctx.session.units:
        inp["units"] = ctx.session.units
    res = run_tool("earthworks_average_end_area", inp)
    res["notes"] += notes
    ctx.session.add_result(res)
    ctx.cards.append({"type": "calc", "result": res})
    return res


BRAIN_TOOLS: dict[str, dict] = {}
for _n, _t in CALC_TOOLS.items():
    BRAIN_TOOLS[_n] = {"description": _t["description"], "schema": _t["schema"], "handler": _calc_handler(_n)}

BRAIN_TOOLS.update({
    "search_code_library": {
        "description": "Search the code/standard documents in ARIA's library for one country. Returns document, "
                       "section, page and text. Use for every code or standard question.",
        "schema": {"type": "object", "properties": {
            "query": {"type": "string", "description": "keywords, e.g. 'minimum road right-of-way subdivision'"},
            "country": {"type": "string", "enum": ["PH", "AU", "CA", "US", "AE", "IT"]}}, "required": ["query"]},
        "handler": search_code_library},
    "make_estimate": {
        "description": "Cost estimate of the quantities calculated in this chat, using the unit price list of the "
                       "country (SAMPLE prices). Converts units when they differ from the price unit.",
        "schema": {"type": "object", "properties": {
            "contingency_pct": {"type": "number"}, "tax_pct": {"type": "number"}, "tax_name": {"type": "string"},
            "country": {"type": "string", "enum": ["PH", "AU", "CA", "US", "AE", "IT"]}}},
        "handler": make_estimate},
    "export_excel": {
        "description": "Export this chat's calculations and estimate to an Excel report "
                       "(Summary, Inputs, Calculations, Estimate, Notes & Disclaimer).",
        "schema": {"type": "object", "properties": {"title": {"type": "string"}}},
        "handler": export_excel},
    "read_dxf": {
        "description": "Read a DXF drawing: lengths per layer, closed areas, points.",
        "schema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        "handler": read_dxf},
    "load_cross_sections_csv": {
        "description": "Load a cross-section CSV (station, cut area, fill area) and compute earthworks by average end area.",
        "schema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        "handler": load_cross_sections},
})


def llm_tools() -> dict:
    return {n: {"description": t["description"], "schema": t["schema"]} for n, t in BRAIN_TOOLS.items()}


def call_tool(ctx: Context, name: str, args: dict) -> tuple[str, bool]:
    """Run a tool. Returns (content for the LLM, is_error)."""
    if name not in BRAIN_TOOLS:
        return f"error: unknown tool '{name}'", True
    try:
        res = BRAIN_TOOLS[name]["handler"](ctx, args if isinstance(args, dict) else {})
    except ARIAError as e:
        ctx.cards.append({"type": "error", "tool": name, "message": f"error: {e}"})
        return f"error: {e}", True
    except Exception as e:  # noqa: BLE001 - a tool bug must not break the chat
        import logging
        logging.getLogger("aria").exception("tool %s failed", name)
        msg = f"error: the {name} tool failed ({type(e).__name__}: {e})"
        ctx.cards.append({"type": "error", "tool": name, "message": msg})
        return msg, True
    if isinstance(res, dict) and "tool" in res:
        return summarize(res), False
    return json.dumps(res, ensure_ascii=False, default=str), False


__all__ = ["BRAIN_TOOLS", "Context", "call_tool", "llm_tools", "summarize", "convert_value", "norm_unit"]
