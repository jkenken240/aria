"""Whole-house estimates in chat — the experience layer.

The engineering knowledge is in the playbook and the engine, not in the AI. For a whole-project request ARIA:
  1. reads the facts from the message (a fixed parser first; the local AI model may only fill gaps, and every
     number it gives must appear in the user's own words),
  2. never asks for something the user already gave; asks only for what has no standard default
     (country, floor length and width),
  3. builds the full scope and the typical assumptions from the country playbook, shows them and waits,
  4. prices only after the user says "use these assumptions" (or clicks the button),
  5. answers like a site engineer: assumptions, scope from permits to turnover, materials + labor + fees,
     time, checks and risks — every number from the engine, no raw JSON, no internal error text.
"""
from __future__ import annotations

import json
import re

from engine.calcs.common import ARIAError, fmt
from engine.codes.profiles import normalize_country

from . import guard

HOUSE_WORDS = re.compile(r"\b(house|houses|bungalow|bungalows|villa|home|residence|residential|dwelling|cottage|"
                         r"storey|story|stories|storeys|townhouse)\b", re.I)
ESTIMATE_WORDS = re.compile(r"\b(estimate|estimation|cost|costs|boq|bill of quantit|budget|price|quote|quotation|"
                            r"how much|takeoff|take-off|quantities|build)\b", re.I)
LATER_LEVELS = re.compile(r"\b(duplex|row ?house|apartment|condo|mid-?rise|high-?rise|commercial building|"
                          r"warehouse|office building|subdivision)\b", re.I)
CONFIRM = re.compile(r"^\s*(yes|yep|yeah|ok|okay|sure|go|go ahead|proceed|confirm(ed)?|correct|fine|good|"
                     r"use (these|those|the) assumptions|use them|price it|do it|continue|looks good)[\s.!]*$", re.I)
CONFIRM_IN = re.compile(r"\buse (these|those|the) assumptions\b|\b(price|estimate) it( now)?\b", re.I)
NUMWORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
LEN_UNITS = r"(m|meters?|metres?|metre|meter|mtrs?|ft|feet|foot|')"


def _n(s: str) -> float:
    s = s.lower()
    return float(NUMWORDS.get(s, s))


def _unit(u: str | None) -> str:
    u = (u or "").lower()
    return "ft" if u in ("ft", "feet", "foot", "'") else "m"


def is_project_request(text: str) -> bool:
    """A whole-house estimate ("Estimate a 7x7 m bungalow ..."), not a single calculation."""
    return bool(HOUSE_WORDS.search(text) and (ESTIMATE_WORDS.search(text) or SIZE.search(text) or AREA.search(text)))


STOREY_N = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty)"
                      r"[- ]?(?:storey|story|stor(?:e)?ys|stories|floors?|levels?)\b", re.I)


def storey_count(text: str):
    m = STOREY_N.search(text)
    if not m:
        return None
    w = m.group(1).lower()
    n = NUMWORDS.get(w)
    return int(n) if n is not None else int(w)


def is_later_level(text: str) -> bool:
    n = storey_count(text)
    if n is not None and n >= 3:
        return bool(ESTIMATE_WORDS.search(text) or HOUSE_WORDS.search(text))
    return bool(LATER_LEVELS.search(text)) and bool(ESTIMATE_WORDS.search(text))


def is_confirm(text: str) -> bool:
    return bool(CONFIRM.match(text) or CONFIRM_IN.search(text))


_NUM = r"(\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty)"
NUMWORDS.update({"eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20})
SIZE = re.compile(r"(?<![\d.\-−])" + _NUM + r"\s*" + LEN_UNITS + r"?\s*(?:x|×|by|\*)\s*" + _NUM + r"\s*" + LEN_UNITS + r"?", re.I)


NEG_SIZE = re.compile(r"(?<![\w.])[-−]\s*\d+(?:\.\d+)?\s*" + LEN_UNITS + r"?\s*(?:x|×|by|\*)\s*\d|"
                      r"\d\s*" + LEN_UNITS + r"?\s*(?:x|×|by|\*)\s*[-−]\s*\d", re.I)


AREA = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(m2|m²|sq\.? ?m|sqm|square met(?:er|re)s?|"
                  r"ft2|ft²|sq\.? ?ft|sqft|square f(?:ee|oo)t)\b", re.I)


def has_negative_size(text: str) -> bool:
    return bool(NEG_SIZE.search(text))


def extract(text: str) -> dict:
    """Fixed parser: every fact it can read for sure. Returns only what was found."""
    t = " " + text + " "
    f: dict = {}
    m = SIZE.search(t)
    if m:
        a, b = fmt(_n(m.group(1))), fmt(_n(m.group(3)))
    if m and (m.group(2) or m.group(4)):
        u = _unit(m.group(4) or m.group(2))
        f["length"] = f"{a} {u}"
        f["width"] = f"{b} {u}"
    elif m and HOUSE_WORDS.search(t):
        # "7x7 bungalow" without a unit: metres are not assumed silently -> ask (see missing())
        f["_size_no_unit"] = [a, b]
    if not m:
        ar = AREA.search(t)
        if ar and HOUSE_WORDS.search(t):
            f["area"] = f"{ar.group(1)} " + ("ft2" if "f" in ar.group(2).lower() else "m2")
    h = (re.search(r"(\d+(?:\.\d+)?)\s*" + LEN_UNITS + r"\s*(?:floor[- ]to[- ]ceiling\s*)?(?:height|high|tall|ceiling|ceiling height|clear height)\b", t, re.I)
         or re.search(r"\b(?:height|ceiling height|floor[- ]to[- ]ceiling|ceiling)\s*(?:of|is|=|:)?\s*(\d+(?:\.\d+)?)\s*" + LEN_UNITS, t, re.I))
    if h:
        f["height"] = f"{h.group(1)} {_unit(h.group(2))}"
    if re.search(r"\b(two|2)[- ]?(storey|story|stor(e)?ys|floors?|level)\b|\bdouble[- ]storey\b", t, re.I):
        f["storeys"] = 2
    elif re.search(r"\b(bungalow|single[- ]storey|single[- ]story|one[- ]storey|one[- ]story|1[- ]storey|1[- ]story)\b", t, re.I):
        f["storeys"] = 1
    b = re.search(r"\b(\d+|one|two|three|four|five|six)\s*(?:-\s*)?(?:bed(?:room)?s?|br)\b", t, re.I)
    if b:
        f["bedrooms"] = int(_n(b.group(1)))
    tb = re.search(r"\b(\d+|one|two|three|four)\s*(?:-\s*)?(?:t\s*&\s*b|t&bs?|toilets?(?: and bath)?|bath(?:room)?s?|cr)\b", t, re.I)
    if tb:
        f["toilets"] = int(_n(tb.group(1)))
    if re.search(r"\bclosed kitchen\b", t, re.I):
        f["kitchen"] = "closed"
    elif re.search(r"\bopen(?:-plan)? kitchen\b", t, re.I):
        f["kitchen"] = "open"
    r = re.search(r"\b(gable|hip|hipped|flat)\s*(?:-\s*)?roof\b|\broof\s*(?:type)?\s*[:=]?\s*(gable|hip|hipped|flat)\b", t, re.I)
    if r:
        f["roof_type"] = {"hipped": "hip"}.get((r.group(1) or r.group(2)).lower(), (r.group(1) or r.group(2)).lower())
    s = re.search(r"(\d+(?:\.\d+)?)\s*(?:°|deg(?:rees?)?)\b", t, re.I)
    if s:
        f["slope_deg"] = float(s.group(1))
    o = re.search(r"(\d+(?:\.\d+)?)\s*" + LEN_UNITS + r"\s*(?:overhang|eaves)", t, re.I)
    if o:
        f["overhang"] = f"{o.group(1)} {_unit(o.group(2))}"
    if re.search(r"\b(premium|luxury|high[- ]end|deluxe)\b", t, re.I):
        f["finish"] = "premium"
    elif re.search(r"\b(economy|economical|budget|low[- ]cost|basic finish|cheap)\b", t, re.I):
        f["finish"] = "economy"
    elif re.search(r"\b(standard|mid[- ]range|average|normal finish)\b", t, re.I):
        f["finish"] = "standard"
    if re.search(r"\b(fully[- ]furnished|full(?:y)? furnish(?:ed|ing)|furnished fully|turn[- ]?key furnished)\b", t, re.I):
        f["furnished"] = "full"
    elif re.search(r"\b(semi[- ]furnished|basic furniture|partly furnished|basic furnish(?:ed|ing))\b", t, re.I):
        f["furnished"] = "basic"
    elif re.search(r"\b(unfurnished|not furnished|no furniture|without furniture)\b", t, re.I):
        f["furnished"] = "none"
    elif re.search(r"\bfurnished\b", t, re.I):
        f["furnished"] = "full"
    if re.search(r"\b(no sewer|without sewer|septic|no sewer line|no sewerage)\b", t, re.I):
        f["sewer_available"] = False
    elif re.search(r"\b(sewer (?:available|line|connection)|with sewer|has sewer|city sewer|municipal sewer)\b", t, re.I):
        f["sewer_available"] = True
    if re.search(r"\b(full )?basement\b", t, re.I):
        f["foundation"] = "basement"
    elif re.search(r"\bcrawl ?space\b", t, re.I):
        f["foundation"] = "crawlspace"
    elif re.search(r"\bslab[- ]on[- ]grade\b|\bon a slab\b", t, re.I):
        f["foundation"] = "slab"
    if re.search(r"\b(rc|reinforced concrete|concrete) (frame|house|structure)\b|\bin rc\b|\bcmu\b|\bconcrete block house\b", t, re.I):
        f["system"] = "rc_frame_masonry"
    elif re.search(r"\b(wood|timber)[- ]frame(d)?\b", t, re.I):
        f["system_hint"] = "wood"
    if re.search(r"\b(imperial|feet|ft)\b", t, re.I) and "length" in f and f["length"].endswith("ft"):
        f["units"] = "imperial"
    c = re.search(r"\b(PH|AU|CA|US|AE|IT|UAE)\b", text)
    cc = guard.detect_country(text) or (c and {"UAE": "AE"}.get(c.group(1), c.group(1)))
    if cc:
        f["country"] = cc
    if re.search(r"\b(workers?|labou?r|manpower|crew)\b", t, re.I):
        f["_wants_labor"] = True
    if re.search(r"\b(professional fees?|fees|permits?)\b", t, re.I):
        f["_wants_fees"] = True
    return f


# ---------------------------------------------------------------- the local AI model may fill gaps (validated)
FACT_SCHEMA = {
    "type": "object",
    "properties": {
        "country": {"type": ["string", "null"], "enum": ["PH", "AU", "CA", "US", "AE", "IT", None]},
        "length": {"type": ["number", "null"]}, "width": {"type": ["number", "null"]},
        "length_unit": {"type": ["string", "null"], "enum": ["m", "ft", None]},
        "height": {"type": ["number", "null"]},
        "storeys": {"type": ["integer", "null"]},
        "bedrooms": {"type": ["integer", "null"]}, "toilets": {"type": ["integer", "null"]},
        "roof_type": {"type": ["string", "null"], "enum": ["gable", "hip", "flat", None]},
        "finish": {"type": ["string", "null"], "enum": ["economy", "standard", "premium", None]},
        "furnished": {"type": ["string", "null"], "enum": ["none", "basic", "full", None]},
        "sewer_available": {"type": ["boolean", "null"]},
    },
    "required": ["country", "length", "width", "length_unit", "height", "storeys", "bedrooms", "toilets",
                 "roof_type", "finish", "furnished", "sewer_available"],
}
EXTRACT_PROMPT = ("You read a request for a house cost estimate and copy the facts into JSON. Copy only what the user "
                  "wrote. If a fact is not written, use null. Never guess. Never calculate. Countries: PH, AU, CA, US, "
                  "AE (UAE), IT. finish: economy, standard or premium. furnished: none, basic or full. "
                  "storeys: 1 for a bungalow. Reply with JSON only.")


def _numbers_in(text: str) -> set[float]:
    out = set()
    for tok in re.findall(r"\d+(?:\.\d+)?", text):
        out.add(float(tok))
    for w, v in NUMWORDS.items():
        if re.search(rf"\b{w}\b", text, re.I):
            out.add(float(v))
    return out


def validate_llm_facts(raw: dict, text: str) -> dict:
    """Keep only facts that are allowed values AND whose numbers appear in the user's own words."""
    if not isinstance(raw, dict):
        return {}
    nums = _numbers_in(text)
    out = {}
    u = raw.get("length_unit") if raw.get("length_unit") in ("m", "ft") else None
    for k in ("length", "width", "height"):
        v = raw.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and float(v) in nums and v > 0:
            if u is None and k != "height":
                continue
            out[k] = f"{fmt(float(v))} {u or 'm'}"
    for k in ("storeys", "bedrooms", "toilets"):
        v = raw.get(k)
        if isinstance(v, int) and not isinstance(v, bool) and (float(v) in nums or (k == "storeys" and v == 1)):
            out[k] = v
    enums = {"roof_type": ("gable", "hip", "flat"), "finish": ("economy", "standard", "premium"),
             "furnished": ("none", "basic", "full")}
    for k, allowed in enums.items():
        v = raw.get(k)
        if isinstance(v, str) and v.lower() in allowed:
            word = {"full": "furnish", "basic": "furnish", "none": "furnish"}.get(v.lower(), v.lower())
            if word in text.lower() or (k == "finish" and v.lower() in text.lower()):
                out[k] = v.lower()
    if isinstance(raw.get("sewer_available"), bool) and re.search(r"sewer|septic", text, re.I):
        out["sewer_available"] = raw["sewer_available"]
    c = raw.get("country")
    if isinstance(c, str):
        try:
            cc = normalize_country(c)
            if guard.detect_country(text) == cc or re.search(rf"\b{cc}\b", text):
                out["country"] = cc
        except ARIAError:
            pass
    return out


def llm_extract(llm, text: str) -> tuple[dict, str]:
    """Ask the AI model to read the facts (structured output). Returns (validated facts, note)."""
    if llm is None or not hasattr(llm, "extract_json"):
        return {}, ""
    try:
        raw = llm.extract_json(EXTRACT_PROMPT, text, FACT_SCHEMA)
    except Exception as e:  # noqa: BLE001 - the fixed parser still works
        return {}, f"The AI model could not read the request ({type(e).__name__}); ARIA used its fixed reader only."
    return validate_llm_facts(raw, text), ""


def merge(regex_facts: dict, llm_facts: dict, previous: dict | None) -> dict:
    """Earlier facts, then the AI model's checked facts, then the fixed parser's facts (it wins)."""
    out = dict(previous or {})
    out.update({k: v for k, v in llm_facts.items() if k not in regex_facts})
    out.update(regex_facts)
    if out.get("length") and out.get("width"):
        out.pop("_size_no_unit", None)
    return out


# Simple edits in chat ("set the footing to 1.5 m", "remember: slab thickness 125 mm because ...")
EDITS = [
    (re.compile(r"\bfooting(?:s)?(?: size| length| width)?\s*(?:to|=|:|of|is|should be)?\s*(\d+(?:\.\d+)?)\s*(mm|m|ft)\b", re.I),
     ["footing.l", "footing.w"], "length"),
    (re.compile(r"\bfooting thickness\s*(?:to|=|:|of|is|should be)?\s*(\d+(?:\.\d+)?)\s*(mm|m|ft|in)\b", re.I), ["footing.t"], "length"),
    (re.compile(r"\bcolumns?(?: size)?\s*(?:to|=|:|of|is|should be)?\s*(\d+(?:\.\d+)?)\s*(mm|m|ft|in)\b", re.I),
     ["column.b", "column.h"], "length"),
    (re.compile(r"\bslab(?: on grade| thickness)?(?: thickness)?\s*(?:to|=|:|of|is|should be)?\s*(\d+(?:\.\d+)?)\s*(mm|m|in|ft)\b", re.I),
     ["slab_on_grade_t"], "length"),
    (re.compile(r"\bwindows?(?: area)?\s*(?:to|=|:|of|is|should be)?\s*(\d+(?:\.\d+)?)\s*(m2|sq\.? ?m|ft2|sq\.? ?ft)\b", re.I),
     ["openings.windows"], "area"),
    (re.compile(r"\binterior walls?(?: length)?\s*(?:to|=|:|of|is|should be)?\s*(\d+(?:\.\d+)?)\s*(m|ft)\b", re.I),
     ["interior_wall.length"], "length"),
]


def parse_edits(text: str, units: str) -> dict:
    from engine.calcs.units import convert_value, norm_unit
    out = {}
    for rx, paths, kind in EDITS:
        m = rx.search(text)
        if not m:
            continue
        v, u = float(m.group(1)), norm_unit(m.group(2).replace(" ", "").replace(".", "").replace("sqm", "m2").replace("sqft", "ft2"))
        base = {"length": {"metric": "m", "imperial": "ft"}, "area": {"metric": "m2", "imperial": "ft2"}}[kind][units]
        val = round(convert_value(v, u, base), 3) if u != base else v
        for p in paths:
            out[p] = val
    return out


REMEMBER = re.compile(r"^\s*(remember|lesson|correction|note for next time)\b[:,]?\s*(.*)$", re.I | re.S)


_RSN = re.compile(r"\b(?:because|since|reason:?)\b\s*(.+)$", re.I | re.S)


def parse_item_lesson(text: str) -> tuple[dict, str] | None:
    """Lessons about prices and scope items, in chat:
       "remember: price of chb150 is 1400 because ..."
       "remember: add item water_heater, Water heater, 4500 per unit because ..."
       "remember: remove item shower_glass because ..."
    Returns (lesson fields, reason) or None. The engine checks the codes and values when it saves."""
    m = REMEMBER.match(text)
    if not m:
        return None
    body = m.group(2).strip()
    r = _RSN.search(body)
    reason = r.group(1).strip().rstrip(".") if r else ""
    if r:
        body = body[: r.start()].strip().rstrip(",;")
    p = re.match(r"^price(?: of)?[ ]+([A-Za-z0-9_]+)[ ]*(?:is|to|=|:)?[ ]*(?:[A-Z]{3}[ ]*)?(-?[0-9][0-9,]*(?:[.][0-9]+)?)$", body, re.I)
    if p:
        return {"kind": "price", "code": p.group(1), "unit_price": p.group(2).replace(",", "")}, reason
    d = re.match(r"^remove(?: item)?[ ]+([A-Za-z0-9_]+)$", body, re.I)
    if d:
        return {"kind": "remove_item", "code": d.group(1)}, reason
    a = re.match(r"^add(?: item)?[ ]*:?[ ]*([A-Za-z0-9_]+)[ ]*,[ ]*([^,]+),[ ]*(?:[A-Z]{3}[ ]*)?(-?[0-9][0-9,]*(?:[.][0-9]+)?)[ ]*(?:per|/)[ ]*([A-Za-z0-9_]+)$", body, re.I)
    if a:
        return {"kind": "add_item", "item": {"code": a.group(1), "desc": a.group(2).strip(), "unit": a.group(4),
                                             "unit_price": a.group(3).replace(",", ""), "qty": 1}}, reason
    return None


def parse_lesson(text: str, units: str) -> tuple[dict, str] | None:
    """'remember: footing 1.5 m because the soil is soft' -> (edits, reason)."""
    m = REMEMBER.match(text)
    if not m:
        return None
    body = m.group(2)
    reason = ""
    r = re.search(r"\b(because|since|as|reason:?)\b\s*(.+)$", body, re.I | re.S)
    if r:
        reason = r.group(2).strip().rstrip(".")
        body = body[: r.start()]
    edits = parse_edits(body, units)
    return (edits, reason) if edits else None


def missing(f: dict) -> list[str]:
    """Only facts with no standard default."""
    need = []
    if not f.get("country"):
        need.append("country")
    if (not f.get("length") or not f.get("width")) and not f.get("area"):
        need.append("size_unit" if f.get("_size_no_unit") else "size")
    return need


def ask_text(need: list[str], f: dict) -> str:
    parts = []
    if "size_unit" in need:
        a, b = f["_size_no_unit"]
        parts.append(f"Is the {a} x {b} size in metres or feet?")
    elif "size" in need:
        parts.append("What are the floor length and width (for example 7 x 8 m)?")
    if "country" in need:
        parts.append("Which country is the house in? (PH, AU, CA, US, AE or IT — the construction system, "
                     "prices, tax and code checks depend on it.)")
    return " ".join(parts) + " I will assume the rest (typical for that country) and show it to you first."


def engine_facts(f: dict) -> dict:
    out = {k: v for k, v in f.items() if not k.startswith("_") and k != "system_hint"}
    return out


# ---------------------------------------------------------------- reply text (all numbers from the engine)
def _m(x, cur):
    return f"{cur} {x:,.2f}"


def assumptions_text(res: dict, brain_note: str = "") -> str:
    a = res["assumptions"]
    cc = a["country"]
    from engine.house import playbook as pbm
    pb = pbm.country(cc)
    lu = "m" if a["units"] == "metric" else "ft"
    lines = [f"House estimate — {pb['name']}, {fmt(a['length'])} × {fmt(a['width'])} {lu}, "
             f"{'bungalow' if a['storeys'] == 1 else '2-storey house'}, {a['finish']} finish, "
             f"furnished: {a['furnished']}.",
             f"Construction system: {pb['systems'][a['system']]['name']}."]
    if res["defaults_used"]:
        lines.append("What I assumed (TYPICAL — confirm with your engineer):")
        lines += [f"- {d}" for d in res["defaults_used"]]
    if res["conversions"]:
        lines.append("Unit conversions: " + "; ".join(res["conversions"]) + ".")
    key = []
    if "footing" in a:
        key.append(f"footings {fmt(a['footing']['l'])} × {fmt(a['footing']['w'])} × {fmt(a['footing']['t'])} {lu} "
                   f"({a['footing']['count']} pcs), columns {fmt(a['column']['b'])} × {fmt(a['column']['h'])} {lu}")
    if "strip_footing" in a:
        key.append(f"strip footings {fmt(a['strip_footing']['b'])} × {fmt(a['strip_footing']['d'])} {lu}, "
                   f"foundation: {a.get('foundation')}")
    if "raft" in a:
        key.append(f"raft slab {fmt(a['raft']['slab_t'])} {lu} with {fmt(a['raft']['edge_b'])} × "
                   f"{fmt(a['raft']['edge_d'])} {lu} edge beams")
    key.append(f"roof {a['roof']['type']}, {fmt(a['roof']['slope_deg'])}°, eaves {fmt(a['roof']['overhang'])} {lu}")
    key.append(f"{a['bedrooms']} bedroom(s), {a['toilets']} toilet and bath")
    lines.append("Key assumptions (sizes are typical, not designed): " + "; ".join(key) + ".")
    for x in res.get("lessons_applied", []):
        lines.append(x["text"])
    if res.get("experience", {}).get("warning"):
        lines.append("⚠ " + res["experience"]["warning"])
    lines.append("Check the assumptions card. Edit anything, then click \"Use these assumptions\" "
                 "(or say \"use these assumptions\"). I price it only after that.")
    if brain_note:
        lines.append(brain_note)
    return "\n".join(lines)


def estimate_text(r: dict, brain_note: str = "") -> str:
    cur, v = r["currency"], r["values"]
    au = "m2" if r["units"] == "metric" else "ft2"
    fa = v.get("floor_area_m2", v.get("floor_area_ft2"))
    out = [r["title"] + ".",
           f"System: {r['system']['name']}. Finish: {r['finish']['label']} — " + "; ".join(r["finish"]["includes"][:3]) + "."]
    a = r["assumptions"]
    out.append("What I assumed (TYPICAL — confirm with your engineer):")
    out += [f"- {d}" for d in r["defaults_used"]] or ["- Only the values you gave and the playbook's typical sizes."]
    out.append(f"- Floor area {fmt(fa)} {au}; {a['bedrooms']} bedroom(s), {a['toilets']} toilet and bath; roof "
               f"{a['roof']['type']}; member sizes typical, not designed.")
    if r["conversions"]:
        out.append("- Unit conversions: " + "; ".join(r["conversions"]) + ".")
    out += ["", "Scope, in the order of work:"]
    for i, s in enumerate(r["scope"], 1):
        out.append(f"- {s['name']}: " + "; ".join(s["items"]))
    sh = r["labor"]["share_pct"]
    out += ["", "Cost (SAMPLE prices — not market rates):",
            f"- Direct cost {_m(v['direct_cost'], cur)} = materials {_m(v['materials_total'], cur)} + labor "
            f"{_m(v['labor_total'], cur)} ({fmt(sh)}%)",
            f"- General requirements {_m(v['general_requirements'], cur)}, overhead and profit {_m(v['overhead_profit'], cur)}, "
            f"contingency {_m(v['contingency'], cur)}, {r['markups']['tax_name']} {_m(v['vat'], cur)}",
            f"- Construction total {_m(v['construction_total'], cur)}",
            f"- Furniture {_m(v['furniture'], cur)}; permits and professional fees {_m(v['fees_total'], cur)}",
            f"- PROJECT TOTAL {_m(v['project_total'], cur)}"]
    cpa = [x for x in r["ratios"] if x["id"] == "cost_per_floor_area"]
    if cpa:
        out.append(f"- About {_m(cpa[0]['money'], cur)} per {au} of floor ({fmt(fa)} {au}).")
    sc = r["schedule"]
    trades = ", ".join(f"{t.replace('_', ' ')} {fmt(d)}" for t, d in sorted(sc["trade_days_1dp"].items(), key=lambda x: -x[1])[:5])
    out += ["", f"Workers and time: about {sc['working_days']} working days (≈ {sc['calendar_days']} calendar days, "
                f"{sc['weeks']} weeks) after permits ({sc['permits_calendar_days'][0]}–{sc['permits_calendar_days'][1]} days). "
                f"Main trades (person-days): {trades}."]
    warns = [w for w in r["warnings"]]
    if warns:
        out += ["", "Check these:"] + [f"⚠ {w}" for w in warns]
    else:
        out += ["", "Benchmark checks: all ratios are inside their typical ranges."]
    cc = r["code_checks"]
    if cc:
        n = {s: sum(1 for c in cc if c["status"] == s) for s in ("PASS", "FAIL", "NOT CHECKED")}
        out.append(f"Code checks ({r['country']} library only): {n['PASS']} pass, {n['FAIL']} fail, {n['NOT CHECKED']} not checked.")
        for c in cc:
            if c["status"] == "FAIL":
                out.append(f"✗ {c['label']}: {c['actual']} — {c['citation']}")
        if n["NOT CHECKED"] and not n["PASS"] and not n["FAIL"]:
            out.append(f"Not in my library for {r['country']}.")
    out.append(r["code_note"])
    out += ["", "Risks a senior engineer would flag:"] + [f"- {x}" for x in r["risks"][:4]]
    for x in r["lessons_applied"]:
        out.append(x["text"])
    out.append("The full BOQ, materials, labor, schedule and checks are in the estimate card. Click Export Excel for the report.")
    if brain_note:
        out.append(brain_note)
    return "\n".join(out)


def card_payload(res: dict) -> dict:
    """What the app needs (no internal fields)."""
    return json.loads(json.dumps(res, default=str))


NOTE_PROMPT = ("You are a senior site engineer. In two short plain-English sentences, tell the owner what to watch "
               "most on this house. Use only the facts given. Do not write any number or digit. No lists, no JSON.")


def engineer_note(llm, r: dict) -> str:
    """Optional short explanation by the AI model. Rejected if it has any digit (the AI never gives numbers)."""
    if llm is None or not hasattr(llm, "short_text"):
        return ""
    facts = (f"Country {r['country']}. System: {r['system']['name']}. Finish: {r['finish']['label']}. "
             f"Risks: {' '.join(r['risks'][:3])} Warnings: {' '.join(r['warnings'][:3]) or 'none'}.")
    facts = re.sub(r"\d", "", facts)
    try:
        txt = (llm.short_text(NOTE_PROMPT, facts) or "").strip()
    except Exception:  # noqa: BLE001 - the note is optional
        return ""
    if not txt or re.search(r"\d", txt) or len(txt) > 450 or "{" in txt or "error" in txt.lower():
        return ""
    return "Engineer's note (AI, no numbers): " + txt


__all__ = ["parse_item_lesson", "has_negative_size", "storey_count", "is_project_request", "is_confirm", "is_later_level", "extract", "llm_extract", "validate_llm_facts",
           "merge", "missing", "ask_text", "assumptions_text", "estimate_text", "engine_facts", "FACT_SCHEMA",
           "parse_edits", "parse_lesson", "engineer_note"]
