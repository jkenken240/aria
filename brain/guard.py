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
    return ONLY_MAP[m.group(1).lower()] if m else None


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
