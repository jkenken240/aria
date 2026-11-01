"""Safety checks around the LLM: code-question detection, country detection, number verification."""
from __future__ import annotations

import json
import re

# Strong words: the user is asking about a code/standard even if a size is mentioned ("Is a 1 m setback required?").
CODE_WORDS = re.compile(
    r"\b(code|codes|clause|clauses|section|sections|standard|standards|regulation|regulations|irr|nbc|ncc|ntc|"
    r"circolare|osha|cfr|by-?laws?|setbacks?|right[- ]of[- ]way|permit|permits|specification|specifications|"
    r"cite|citation|per code|according to|what does the law|legal|mandatory|"
    r"pd ?957|pd ?1096|bp ?220|dpwh|caltrans|austroads|opss|eurocode)\b", re.I)
# Weak words: "minimum/maximum/allowed/required".
WEAK_CODE_WORDS = re.compile(
    r"\b(require|requires|required|requirement|requirements|allowed|allowable|permitted|minimum|maximum|min\.|max\.|"
    r"need|needs|needed|must|shall|how wide|how deep|how high)", re.I)
NEED_WORDS = re.compile(r"\b(need|needs|needed)\b", re.I)
# Materials: "how much gravel do I need" is a quantity question, not a code question.
MATERIALS = re.compile(r"\b(gravel|concrete|cement|sand|paint|bags?|soil|asphalt|aggregate|fill|steel|blocks?|bricks?|"
                       r"tiles?|lumber|plywood|m3|yd3)\b", re.I)
# Topics that are code limits even when a size is given ("maximum slope for a 1.5 m deep trench").
CODE_TOPICS = re.compile(
    r"\b(slope|sloping|shoring|benching|cover|spacing|clearance|setback|headroom|lot|frontage|easement|width|"
    r"right[- ]of[- ]way|guard|railing|riser|tread|ramp)", re.I)
# Strong action verbs: the user wants a calculation, not a code answer.
ACTION_WORDS = re.compile(
    r"\b(compute|calculate|calc|takeoff|take-off|estimate|convert|conversion|export|excel|dxf|csv)\b", re.I)
# Question phrases that usually ask for a quantity ("how much concrete") but can also ask about a limit.
QUANTITY_PHRASES = re.compile(r"\b(how much|how many)\b", re.I)
CALC_WORDS = ACTION_WORDS  # kept for older imports
CLAUSE_LIKE = re.compile(r"\b(Section|Sec\.|SEC\.|Clause|Article|Art\.|Rule|Table|Paragraph|Para\.)\s*[\dIVXLC]+[\d.\-A-Za-z]*|§\s*\d", re.I)
DIM_WITH_UNIT = re.compile(r"\d+(?:\.\d+)?\s*(?:m|mm|cm|ft|in|m2|m3|ft2|ft3|yd3|kg|lb)\b", re.I)

COUNTRY_PATTERNS = [
    ("PH", r"\b(philippines?|philippine|filipino|pd ?957|pd ?1096|bp ?220|dpwh)\b"),
    ("AU", r"\b(australia|australian|ncc|austroads|nsw)\b"),
    ("CA", r"\b(canada|canadian|nbc canada|ontario|opss)\b"),
    ("US", r"\b(united states|usa|u\.s\.|american|osha|caltrans|fhwa)\b|\bUS\b"),
    ("AE", r"\b(uae|u\.a\.e\.|emirates|dubai|abu dhabi)\b"),
    ("IT", r"\b(italy|italia|italian|ntc|circolare)\b"),
]
ONLY_COUNTRY = re.compile(r"^\s*(?:it'?s\s+|for\s+|in\s+|the\s+)?(ph|au|ca|us|ae|it|uae|philippines|australia|canada|"
                          r"united states|usa|italy|dubai|emirates)\s*[.!]?\s*$", re.I)
ONLY_MAP = {"ph": "PH", "au": "AU", "ca": "CA", "us": "US", "ae": "AE", "it": "IT", "uae": "AE", "philippines": "PH",
            "australia": "AU", "canada": "CA", "united states": "US", "usa": "US", "italy": "IT", "dubai": "AE",
            "emirates": "AE"}


def is_code_question(text: str) -> bool:
    """True when the message asks what a code / standard says.

    Order: strong code words win (unless the user clearly asks for a calculation with sizes);
    then 'minimum/maximum/required' questions about a code topic; then other 'minimum/maximum'
    questions without sizes. Plain calculations are never code questions.
    """
    action = bool(ACTION_WORDS.search(text))
    dims = bool(DIM_WITH_UNIT.search(text))
    if CODE_WORDS.search(text):
        return not (action and dims)
    if action:
        return False
    qty = QUANTITY_PHRASES.search(text)
    # "how much (concrete) cover ..." -> asking about a code limit
    if qty and re.search(r"\b(how much|how many)\s+(\w+\s+){0,2}" + CODE_TOPICS.pattern[2:], text, re.I):
        return True
    material = MATERIALS.search(re.sub(r"concrete cover", "cover", text, flags=re.I))
    if (qty or NEED_WORDS.search(text)) and material:
        return False  # "how much gravel do I need"
    if WEAK_CODE_WORDS.search(text):
        if NEED_WORDS.search(text) and not WEAK_CODE_WORDS.search(NEED_WORDS.sub("", text)) and dims:
            return False  # "total width needed for 3 lanes of 3.5 m"
        if CODE_TOPICS.search(text):  # "how much cover is required", "minimum trench width"
            return True
        return not dims and not qty  # "how much concrete do I need" is a calculation
    return False


TOOL_HINTS = [  # (pattern, tool, example input) used to make the retry prompt precise
    (r"\bcurbs?\b|\bkerbs?\b|\bgutter", "curb_and_gutter", '{"road_length": "100 m", "sides": 2}'),
    (r"\bformwork|\bshuttering", "formwork_area",
     '{"element": "slab", "length": "6 m", "width": "4 m", "thickness": "150 mm", "include_edges": true}'),
    (r"\brebar|\breinforc|\bbars?\b", "rebar_weight",
     '{"bars": [{"diameter": "12 mm", "count": 50, "length": "6 m"}]}'),
    (r"\btrench|\bpipe\b|\bbackfill", "trench",
     '{"length": "50 m", "width": "0.9 m", "depth": "1.5 m", "pipe_outer_diameter": "600 mm"}'),
    (r"\bprismoidal", "earthworks_prismoidal",
     '{"length": "40 m", "area_start": "12.5 m2", "area_mid": "15 m2", "area_end": "9.5 m2"}'),
    (r"\bearthwork|\bcut\b|\bfill\b|\bstations?\b|\bcross[- ]section", "earthworks_average_end_area",
     '{"stations": [0, 20], "station_unit": "m", "cut_areas": [12.5, 15], "fill_areas": [0, 2], "area_unit": "m2"}'),
    (r"\bpavement|\basphalt|\bbase course|\broad\b", "pavement",
     '{"material": "concrete", "length": "100 m", "width": "6 m", "pavement_thickness": "200 mm", "base_course_thickness": "150 mm"}'),
    (r"\bconvert|\bconversion|\bcubic yards?|\bto (ft|m|yd|lb|kg)", "unit_convert", '{"value": 120, "from": "m3", "to": "yd3"}'),
    (r"\bestimate|\bcost\b|\bprice", "make_estimate", '{"contingency_pct": 10}'),
    (r"\bconcrete|\bslab|\bfooting|\bcolumn|\bbeam|\bwall", "concrete_volume",
     '{"element": "slab", "length": "6 m", "width": "4 m", "thickness": "150 mm", "waste_pct": 5}'),
]


def suggest_tool(text: str):
    """Best guess of the tool for a calculation request: (tool name, example input) or None."""
    for pat, tool, example in TOOL_HINTS:
        if re.search(pat, text, re.I):
            return tool, example
    return None


def is_calc_request(text: str) -> bool:
    """The user wants a number: an action verb, or a size with a unit (and it is not a code question)."""
    if is_code_question(text):
        return False
    return bool(ACTION_WORDS.search(text) or DIM_WITH_UNIT.search(text))


def detect_country(text: str) -> str | None:
    found = []
    for code, pat in COUNTRY_PATTERNS:
        flags = 0 if code == "US" else re.I
        if code == "US":
            if re.search(r"\b(united states|usa|u\.s\.|american|osha|caltrans|fhwa)\b", text, re.I) or re.search(r"\bUS\b", text):
                found.append(code)
        elif re.search(pat, text, flags):
            found.append(code)
    return found[0] if len(found) == 1 else None


def only_country(text: str) -> str | None:
    m = ONLY_COUNTRY.match(text)
    if not m:
        return None
    word = m.group(1)
    if word.lower() in ("it", "us") and (word != word.upper() or text.strip().strip(".!").lower() != word.lower()):
        return None  # "it" and "us" are common words: only the capitals "IT" / "US" alone count as a country
    return ONLY_MAP[word.lower()]


# ------------------------------------------------------------------ numbers
NUM = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)*")


def _tokens(text: str) -> list[str]:
    return [m.group(0).rstrip(".,") for m in NUM.finditer(text)]


def _as_float(tok: str):
    t = tok.replace(",", "")
    if t.count(".") > 1:
        return None
    try:
        return float(t)
    except ValueError:
        return None


def allowed_numbers(*sources) -> tuple[set[float], set[str]]:
    floats, strings = set(), set()
    for s in sources:
        text = s if isinstance(s, str) else json.dumps(s, ensure_ascii=False, default=str)
        for t in _tokens(text):
            strings.add(t)
            f = _as_float(t)
            if f is not None:
                floats.add(round(f, 6))
    return floats, strings


def unverified_numbers(reply: str, floats: set[float], strings: set[str]) -> list[str]:
    """Numbers in the reply that are not in the user message, tool inputs/outputs or citations."""
    bad = []
    for t in _tokens(reply):
        if t in strings:
            continue
        f = _as_float(t)
        if f is None:  # section-like 4.1.6.1.3 not found in sources
            bad.append(t)
            continue
        if f.is_integer() and f < 10:  # list markers, "2 sides", "1 item" etc.
            continue
        if any(abs(f - a) < 1e-9 or (a != 0 and abs(f - a) / abs(a) < 1e-9) for a in floats):
            continue
        # 3.78 vs 3.780 etc. is covered by float compare; a percentage of an allowed number is not allowed.
        bad.append(t)
    seen, out = set(), []
    for b in bad:
        if b not in seen:
            seen.add(b)
            out.append(b)
    return out


# ------------------------------------------------------------------ senior-engineer answer rules
JSON_BLOCK = re.compile(r"```(?:json)?\s*[\[{].*?```", re.S)
TOOL_JSON = re.compile(r"\{\s*\"(?:name|function|tool|tool_calls|parameters|arguments)\"\s*:.*?\}(?:\s*\})*", re.S)
INTERNAL = re.compile(r"(Traceback \(most recent call last\)|\b[A-Z][a-zA-Z]+Error: |<tool_call>|</tool_call>|"
                      r"\bpython_tag\b|<\|[a-z_]+\|>)")
SORRY = "Something went wrong inside ARIA while answering. Please try again, or use the Calculators page."


def clean_reply(text: str) -> str:
    """Never show raw tool calls, JSON or internal error text to the user."""
    if not text:
        return text
    t = JSON_BLOCK.sub("", text)
    t = TOOL_JSON.sub("", t)
    if INTERNAL.search(t):
        lines = [ln for ln in t.splitlines() if not INTERNAL.search(ln) and not ln.strip().startswith('File "')]
        t = "\n".join(lines).strip()
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t or SORRY


ASK_WORDS = ("length", "width", "height", "thickness", "depth", "diameter")


def asks_for_given(user_text: str, reply: str) -> str:
    """The reply asks (with '?') for a size the user already gave with a number and unit -> that word, else ''."""
    if "?" not in reply:
        return ""
    q = " ".join(s for s in re.split(r"(?<=[.!?])\s+", reply) if s.strip().endswith("?")).lower()
    syn = {"length": "length|long", "width": "width|wide", "height": "height|high|tall", "thickness": "thickness|thick",
           "depth": "depth|deep", "diameter": "diameter|dia"}
    for w in ASK_WORDS:
        if re.search(rf"\b{w}\b", q):
            ws = syn[w]
            if re.search(rf"\b({ws})\b[^.?!]{{0,25}}\d|\d[^.?!]{{0,12}}\b(m|mm|cm|ft|in)\b[^.?!]{{0,12}}\b({ws})\b", user_text, re.I):
                return w
            if w in ("length", "width") and re.search(r"\d+(?:\.\d+)?\s*(?:m|ft)?\s*(?:x|×|by)\s*\d+(?:\.\d+)?\s*(m|ft)", user_text, re.I):
                return w
    return ""
