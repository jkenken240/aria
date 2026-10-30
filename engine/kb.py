"""Knowledge base: full-text search (SQLite FTS5) over code documents.

Documents live in knowledge/<country>/ (PDF, TXT, MD). Each page is split into
chunks; each chunk remembers its document, page and the nearest section heading,
so answers can cite "document + section".
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import bisect
import re
import shutil
import sqlite3
import threading
from pathlib import Path

from .calcs.common import ARIAError
from .codes.profiles import SUPPORTED, normalize_country
from .paths import data_dir, knowledge_dir

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  doc_id TEXT PRIMARY KEY, country TEXT NOT NULL, name TEXT NOT NULL, file TEXT NOT NULL,
  source TEXT NOT NULL, sha256 TEXT NOT NULL, pages INTEGER NOT NULL, chunks INTEGER NOT NULL,
  indexed_at TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(
  text, section, doc_name, doc_id UNINDEXED, country UNINDEXED, page UNINDEXED, section_page UNINDEXED,
  tokenize = 'porter unicode61 remove_diacritics 2');
"""

STOP = set("""a an the of for to in on at by with and or is are be what which how does do say says about
code codes standard standards minimum maximum requirement requirements required rule rules section please
tell me show cite give from under any there this that it its as per according allowed allowable permitted
mandatory shall must should need needed""".split())

# Simple English -> Italian glossary so English questions find Italian text (NTC 2018).
IT_GLOSSARY = {
    "concrete": ["calcestruzzo"], "cover": ["copriferro"], "reinforcement": ["armatura", "armature"],
    "rebar": ["armatura", "barre"], "steel": ["acciaio"], "foundation": ["fondazioni", "fondazione"],
    "foundations": ["fondazioni"], "seismic": ["sismica", "sismiche"], "earthquake": ["sismica"],
    "load": ["carichi", "azioni"], "loads": ["carichi", "azioni"], "wind": ["vento"], "snow": ["neve"],
    "durability": ["durabilità"], "exposure": ["esposizione"], "class": ["classe"], "beam": ["travi", "trave"],
    "column": ["pilastri", "pilastro"], "slab": ["solai", "solaio"], "wall": ["pareti", "muri"],
    "masonry": ["muratura"], "timber": ["legno"], "bridge": ["ponti"], "bridges": ["ponti"],
    "safety": ["sicurezza"], "factor": ["coefficiente", "coefficienti"], "partial": ["parziali"],
    "strength": ["resistenza"], "spacing": ["interferro"], "anchorage": ["ancoraggio"], "soil": ["terreno"],
    "geotechnical": ["geotecnica"], "retaining": ["sostegno"], "testing": ["prove"], "fire": ["incendio"],
}


def db_path() -> Path:
    import os
    return Path(os.environ.get("ARIA_KB_DB") or (data_dir() / "knowledge.db"))


# Version of the section-label rules. An index made with older rules is dropped and rebuilt from the
# documents in the knowledge folder (the server starts the rebuild by itself, see server.auto_reindex).
LABEL_VERSION = 9  # 1 = v1.0.0, 2 = v1.0.1, 3 = v1.0.2, 4-5 = drafts, 6 = v1.0.3, 7-8 = drafts, 9 = v1.0.4


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(db_path(), check_same_thread=False)
    con.row_factory = sqlite3.Row
    old = con.execute("SELECT sql FROM sqlite_master WHERE name='chunks'").fetchone()
    ver = con.execute("PRAGMA user_version").fetchone()[0]
    if old and ("section_page" not in (old[0] or "") or ver < LABEL_VERSION):
        # index made by an older ARIA: its section labels are not trusted -> rebuild needed
        con.executescript("DROP TABLE chunks; DELETE FROM documents;")
    con.executescript(SCHEMA)
    if ver < LABEL_VERSION:
        con.execute(f"PRAGMA user_version = {LABEL_VERSION}")
        con.commit()
    return con


def library_files() -> list[tuple[str, Path]]:
    """(country, file) for every document in knowledge/<country>/."""
    out = []
    for c in SUPPORTED:
        folder = knowledge_dir() / c.lower()
        if folder.is_dir():
            out += [(c, f) for f in sorted(folder.iterdir())
                    if f.suffix.lower() in (".pdf", ".txt", ".md") and not f.name.startswith(".")]
    return out


def needs_index() -> bool:
    """True when the knowledge folder has documents that are not in the index (new install or upgrade)."""
    con = connect()
    with _lock:
        n = con.execute("SELECT count(*) FROM documents").fetchone()[0]
    con.close()
    return bool(library_files()) and n < len(library_files())


# Section headings. A section name is shown in a citation ONLY when ARIA is sure; otherwise the citation is
# "document, page N". Rules (v1.0.1, after review):
#   - the heading line must match a named pattern below;
#   - its title must look like a title (capital first letter, not a cross-reference such as
#     "Section 1.3 of this Rule)" or "Article 3.4.4.1 , between ...", not a table cell, no figures for numbered ones);
#   - a real sentence must follow within the next lines (a table row is followed by figures or more rows);
#   - a numbered line followed by a sibling row ("4.1 Single" then "4.2 Duplex") is a table/list, not a heading;
#   - "items" ("6. Road Right-of-Way"), ALL-CAPS lines (GLOSSARY, ANNEX ...) and Figure/Table captions only END
#     the current section (the text after them is cited by page);
#   - a section name is trusted for at most STALE_PAGES pages after its heading.
HEADINGS = [
    ("osha", re.compile(r"^(§\s*\d{3,4}\.\d+[a-z]?)\s+(.{3,90})$"), "keyword"),
    ("section", re.compile(r"^((?:SECTION|Section|SEC\.|Sec\.)\s+[\dIVXLC]+(?:[\.\-]\d+)*[A-Z]?)\.?\s*[-–:.]?\s*(.{0,90})$"),
     "keyword"),
    ("rule", re.compile(r"^((?:RULE|Rule|CHAPTER|Chapter|CAPITOLO|Capitolo|PART|Part)\s+[\dIVXLC]+(?:\.\d+)*"
                        r"|ARTICLE\s+[\dIVXLC]+|Article\s+[IVXLC]+)\.?\s*[-–:.]?\s*(.{0,90})$"), "keyword"),
    ("caltrans", re.compile(r"^(\d{1,3}-\d{1,2}\.\d{2}[A-Z]?(?:\([0-9a-z]{1,3}\))*)\s+(.{2,90})$"), "keyword"),
    ("decimal", re.compile(r"^(\d{1,2}(?:\.\d{1,2}){1,6})\.?\s+(\S[^\n]{1,90})$"), "numbered"),
    ("letter_decimal", re.compile(r"^([A-Z]\d(?:\.\d+){1,4})\.?\s+(\S[^\n]{1,90})$"), "numbered"),
    ("item", re.compile(r"^(\d{1,2})\.\s+([A-Z][^\n]{2,60})$"), "item"),
]
DECIMAL = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){1,6})\.?\s+\S")
CAPTION = re.compile(r"^(Figure|Fig\.|Table|Tabella|Tab\.|Annex|Appendix|Allegato)\s*[\dA-Z]", re.I)
CAPS_WORDS = re.compile(r"^(GLOSSARY|ANNEX(ES)?|APPENDIX|APPENDICES|CERTIFICATION|REFERENCES|INDEX|FORMS?|"
                        r"SCHEDULE|DEFINITION OF TERMS|ALLEGATO|APPENDICE)\b", re.I)
CONNECTORS = {"for", "of", "and", "or", "the", "with", "to", "in", "on", "by", "a", "an", "per", "cum", "e", "di", "as",
              "at", "from", "into", "than", "that", "which", "where", "when", "between", "under", "see", "also",
              "shall", "must", "may", "will", "is", "are", "be", "was", "does", "do", "applies", "apply", "includes",
              "include", "provides", "provide", "provided", "required", "requires", "except", "if", "not", "no"}
UNITS_START = re.compile(r"^(MPa|GPa|kPa|kN|mm|cm|m|m2|m²|m3|kg|psi|ksi|lb|ft|in|%)\b")
NUMERIC_LINE = re.compile(r"[\d\s.,:;%()\-–/x×]*(m|mm|cm|m2|m²|sq\.?\s?m|has?\.?|ha|%|kg|kn|mpa)?\.?", re.I)
STALE_PAGES = 3
HEADER_PAGES = 3  # a heading line printed on this many pages is a running page header
MIN_RUN = 5  # a numbering restart needs this many headings counting up in small steps
# A keyword and number alone on a line, with the title on the next line ("RULE I" / "MINIMUM DESIGN STANDARDS").
KEYWORD_ALONE = re.compile(r"^((?:RULE|Rule|PART|Part|CHAPTER|Chapter|ARTICLE)\s+[\dIVXLC]+)\.?$")
# NBC Article / Subsection: "9.8.8.3. Height of Guards" followed by Sentence "1) ..." or by its first Article.
NBC_STYLE = re.compile(r"^\d{1,2}(?:\.\d{1,2}){2,3}\.\s")


def _table_like(following: list[str]) -> bool:
    """True when the lines after a candidate heading are a column of figures (a table), e.g. '8 m.' '4 m.'"""
    nxt = [ln.strip() for ln in following if ln.strip()][:6]
    if not nxt:
        return False
    numeric = sum(1 for ln in nxt if re.search(r"\d", ln) and NUMERIC_LINE.fullmatch(ln))
    return numeric >= 3 or numeric / len(nxt) >= 0.5


def _is_sentence(line: str) -> bool:
    words = line.split()
    return len(words) >= 6 and sum(1 for c in line if c.islower()) >= 10 and not NUMERIC_LINE.fullmatch(line.strip())


def _body_follows(following: list[str], label: str, kind: str) -> bool:
    """A real heading is followed by text. A table row is followed by figures or by its sibling row."""
    nxt = [ln.strip() for ln in following if ln.strip()][:5]
    if _table_like(nxt):
        return False
    if any(re.search(r"\.{4,}|…{2,}", ln) for ln in nxt[:2]):
        return False  # "2.2. Objectives" then "2.2.1 . Objectives ........ 2-2": a contents list
    word = label.split()[0] if kind == "keyword" else ""
    if word.isalpha() and nxt and re.match(re.escape(word) + r"\s+[\dIVXLC]+\b", nxt[0]):
        return False  # "Part 3 Fire Protection ..." then "Part 4 Structural Design": a list of Parts
    depth = label.count(".")
    m0 = DECIMAL.match(nxt[0]) if nxt else None
    if kind == "numbered" and m0 and m0.group(1).count(".") == depth:
        return False  # "4.1 Flammable solids" then "4.2 Substances liable to ...": rows of a table
    for ln in nxt:
        m = DECIMAL.match(ln)
        if kind == "numbered" and m and m.group(1).count(".") == depth and not _is_sentence(ln):
            return False  # "4.1 Single" then "4.2 Duplex": a list or table
        if _is_sentence(ln):
            return True
    return False


def _nbc_article(line: str, label: str, following: list[str]) -> bool:
    """NBC layout: "9.10.13. Doors, Dampers and Other Closures" + "9.10.13.1. Closures", or "3.2.2.47. Group C, Any
    Height, Sprinklered" + "1) Except as ...". This layout is strong proof of a heading, so the title may contain
    commas and figures."""
    if not NBC_STYLE.match(line):
        return False
    nxt = [ln.strip() for ln in following if ln.strip() and not ln.strip().startswith("(See Note")][:1]
    return bool(nxt) and (re.match(r"^1\)\s+\S", nxt[0]) is not None
                          or re.match(re.escape(label) + r"\.\d{1,2}\.\s+[A-Z]", nxt[0]) is not None)


def _clean_title(title: str) -> str:
    # keep the title only: "Right of Way to Public Road. - The owner or developer ..." -> "Right of Way to Public Road"
    t = re.split(r"\.\s+[-–]?\s*|\s+[-–]\s+(?=[A-Z])", title, maxsplit=1)[0]
    return t.strip(" .:-–")


def _title_ok(title: str, kind: str) -> bool:
    t = title.strip()
    if not t or not (t[0].isupper() or t[0] in "ÀÈÉÌÒÙ"):
        return False  # "of this Rule)", ", between the vestibule", "provides detailed information"
    if t.count(")") > t.count("("):
        return False  # "Rule VIII )"
    if UNITS_START.match(t):
        return False  # "MPa while roads may ..."
    words = re.findall(r"[^\W\d_]+", t)
    if not words or not any(len(w) >= 3 for w in words) or len(t.split()) > 14:
        return False
    if words[0].lower() in CONNECTORS or words[-1].lower() in CONNECTORS:
        return False
    if t.endswith((",", ";", "-", "–", "(", "/")):
        return False
    if re.match(r"^(This|These|That|Those|Although|Any|Each|Every|If|When|Where|Current|It|Such)\b", t):
        return False  # a sentence that starts on the heading line
    if re.search(r"\b(can|could)\b", t) or re.search(r"\(\w*\s*$", t):
        return False
    first_words = t.split()
    if len(first_words) >= 2 and len(first_words) % 2 == 0:
        half = len(first_words) // 2
        if first_words[:half] == first_words[half:]:
            return False  # "Organic peroxides Organic peroxides": a table row printed in several columns
    if len(first_words) >= 3 and len(first_words) % 3 == 0:
        third = len(first_words) // 3
        if first_words[:third] == first_words[third:2 * third]:
            return False
    if re.search(r"\b(shall|must|should|hereby|is|are|was|were|will|may)\b", t):
        return False  # "It is hereby declared a policy of the government": a sentence, not a title
    if kind != "keyword" and re.search(r"\d", t):
        return False  # "6.5 Optional 0.5 Optional 0.5", "1.2 Division A-2 ..."
    return True


def _is_boundary(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 70:
        return False
    if CAPTION.match(s) or CAPS_WORDS.match(s):
        return True
    letters = [c for c in s if c.isalpha()]
    words = s.split()
    return (2 <= len(words) <= 8 and len(letters) >= 6 and not re.search(r"\d", s)
            and sum(c.isupper() for c in letters) / len(letters) >= 0.8)


def _heading_kind(line: str, following: list[str] | None = None):
    """Return (label, kind) for a heading line, or None. kind: keyword | numbered | item | boundary."""
    if GLYPH_START.match(line.strip()):
        # The Circolare prints some headings and captions as font glyph codes ("/g5/g345/g495..." = "C3.4...").
        # ARIA cannot read the number safely, so the line only ends the current section.
        return "", "boundary"
    s = normalize_heading_line(line)
    joined = False
    if following and s.endswith("-") and following[0].strip():  # "Fall protection systems cri-" + "teria"
        # "cri-" + "teria" is one word cut in two. In a compound ("cast-in-" + "place", "power-trans-" + "mission")
        # the hyphen may belong to the word or not: mark the join (SOFT) and let the document decide (_resolve_soft).
        keep = SOFT if s[:-1].split() and "-" in s[:-1].split()[-1] else ""
        s = s[:-1] + keep + following[0].strip().split()[0]
        following = following[1:]
        joined = True
    if len(s) < 4 or len(s) > 120 or re.search(r"\.{4,}", s):
        # too long to be a heading — but a long line that starts like one ("7.2.1. Per assicurare ...")
        # still ends the current section, so a later section's text never keeps an older label
        return ("", "boundary") if HEAD_SHAPED.match(s) else None
    if RUNNING_HEADER.match(s):
        return "", "ignore"  # NBC page header "3.4.6.6. Division B": not a heading, not a boundary
    m = KEYWORD_ALONE.match(s)
    if m and following is not None:
        rest = [ln for ln in following if ln.strip()]
        title = " ".join(rest[0].split()) if rest else ""
        if (title and len(title) <= 70 and not title.endswith((".", ":")) and _title_ok(title, "keyword")
                and not re.search(r"[\d:,;]|\bSOURCE\b|\bFR\b", title)
                and (title.isupper() or all(w[0].isupper() for w in title.split() if w.lower() not in CONNECTORS))
                and not _heading(title) and _body_follows(rest[1:], m.group(1), "keyword")):
            return f"{' '.join(m.group(1).split())} {title}", "keyword"
    for name, rx, kind in HEADINGS:
        m = rx.match(s)
        if not m:
            continue
        label = " ".join(m.group(1).split())
        title = _join_small_caps(" ".join(_clean_title(m.group(2) or "").split()))
        if kind == "item":
            ok = _title_ok(title, kind) and len(title.split()) <= 8 and not title.rstrip().endswith(".")
            if ok and (following is None or not _table_like(following)):
                return f"{label}. {title}", "item"
            return None
        raw_title = " ".join((m.group(2) or "").split()).strip(" .:-–")
        if following is not None and _join_small_caps(raw_title) == title:  # not when the line was cut at a full stop
            title, following = _join_wrapped_title(title, following)
        nbc = kind == "numbered" and following is not None and _nbc_article(s, label, following)
        # A line shaped like a heading that fails a check is NOT a heading, but it still ends the previous
        # section (otherwise the text under it would keep an older, wrong label).
        if not _title_ok(title, "keyword" if nbc else kind):
            return "", "boundary"
        if kind == "numbered" and not nbc and following is not None:
            nxt = next((ln.strip() for ln in following if ln.strip()), "")
            if joined or (re.match(r"^[a-zà-ÿ]", nxt) and not re.match(r"^([a-z]\)|and\b|or\b)", nxt)):
                return "", "boundary"  # "2.1.2.4 Information from records of employment-" + "related ...": a sentence
        if kind == "numbered" and not nbc and re.search(r"[,;—]| – ", title):
            return "", "boundary"  # "6.1.3 Place the container, several high": a procedure step, not a title
        if following is not None and not _body_follows(following, label, kind):
            return "", "boundary"
        return f"{label} {title}".strip()[:120], kind
    if _is_boundary(s) or HEAD_SHAPED.match(s) or CALTRANS_TITLE.match(s) or any(
            rx.match(s) for rx, fmt in BLOCK_TITLES if not fmt.startswith("Division")):
        # Looks like a heading but is not one we trust (too long, unusual form, a reference such as
        # "C22.2 No. 141" at the start of a line): it still ends the current section.
        return "", "boundary"
    return None


HEAD_SHAPED = re.compile(r"^(§\s*\d+\.\d+|(?:SECTION|Section|SEC\.|Sec\.)\s+\d+|[A-Z]?\d{1,2}(?:\.\d{1,2})+)\s?\.?\s+"
                         r"[A-ZÀ-Ý][A-Za-zÀ-ÿ]")
# A line made of font glyph codes at its start (3 or more codes in a row).
GLYPH_START = re.compile(r"^(?:/g\d+){3,}")
# Caltrans section title lines ("74 PUMPING EQUIPMENT AND CONTROLS", "74-1 GENERAL") and any line that starts
# with a Caltrans number ("78-3.02B(3)(c) Power Supply").
CALTRANS_TITLE = re.compile(r"^\d{1,3}(?:-\d{1,2})?\s+[A-Z][A-Z,&'/()\- ]{2,}$"
                            r"|^\d{1,3}-\d{1,2}\.\d{2}[A-Z]?(?:\([0-9a-z]{1,3}\))*\s+[A-Z]")


def normalize_heading_line(line: str) -> str:
    """Undo PDF quirks before reading a heading: the Circolare prints "C3.3/g3 AZIONI DEL VENTO" (a glyph code
    instead of a space) and "CC4.4.8.2 ..." (doubled prefix)."""
    s = re.sub(r"/g\d+", " ", line.strip())
    s = re.sub(r"^CC(?=\d)", "C", s)
    return " ".join(s.split())


def _join_small_caps(title: str) -> str:
    """Printed small capitals split the first word: "C OPRIFERRO" -> "COPRIFERRO". Only the first word, and never
    when the single letter is a word on its own (Italian/English A, E, I, O, U)."""
    t = re.sub(r"^([B-DF-HJ-NP-TV-Z]) ([A-ZÀ-Ý]{3,})\b", r"\1\2", title)
    # Vowels: "U" is never a word on its own in Italian, and no word starts with "N"/"M" + consonant, so
    # "U RTI" -> "URTI" and "I NDAGINI" -> "INDAGINI" are safe. Other cases ("I DISPOSITIVI") are left as printed.
    t = re.sub(r"^U ([A-ZÀ-Ý]{3,})\b", r"U\1", t)
    return re.sub(r"^I ([NM][B-DF-HJ-NP-TV-Z][A-ZÀ-Ý]+)\b", r"I\1", t)


RUNNING_HEADER = re.compile(r"^(\d+(\.\d+)+\.?\s+Division\s+[A-C]|Division\s+[A-C]\s+\d+(\.\d+)+\.?)\s*$")


def _seq_key(label: str):
    """Sort key used to check that section numbers follow the document's order (None = not checked)."""
    m = re.match(r"^§\s*(\d+)\.(\d+)", label)
    if m:
        return "§", (int(m.group(1)), int(m.group(2)))
    m = re.match(r"^([A-Z]?)(\d{1,2}(?:\.\d{1,2})+)\b", label)
    if m:
        return m.group(1), tuple(int(x) for x in m.group(2).split("."))
    m = re.match(r"^(?:SECTION|Section|SEC\.|Sec\.)\s+(\d+)\b", label)
    if m:
        return "SECTION", (int(m.group(1)),)
    return None


def _lis(items: list) -> list:
    """Indexes of the longest run of items whose keys never go backwards."""
    import bisect
    tails, tails_idx, parent = [], [], [None] * len(items)
    for i, (_, key) in enumerate(items):
        j = bisect.bisect_right(tails, key)
        if j == len(tails):
            tails.append(key)
            tails_idx.append(i)
        else:
            tails[j] = key
            tails_idx[j] = i
        parent[i] = tails_idx[j - 1] if j else None
    out, i = [], (tails_idx[-1] if tails_idx else None)
    while i is not None:
        out.append(i)
        i = parent[i]
    return sorted(out)


def _restart(items: list, i: int, first, top) -> bool:
    """The numbering starts again from the beginning: back to the first number of the current block (or one more),
    below the highest number so far, and the next MIN_RUN headings count up in small steps."""
    if i == 0 or items[i][1][0] > first[0] + 1 or not items[i][1] < top:
        return False
    nxt = [k for _, k in items[i:i + MIN_RUN]]
    return len(nxt) == MIN_RUN and all(b > a and b[0] - a[0] <= 3 for a, b in zip(nxt, nxt[1:]))


def _in_order(cands: list, anchors: tuple = (), blocks: dict | None = None) -> set:
    """Keep the headings whose numbers never go backwards (per numbering family).

    A misread number (NTC "33.3" for 3.3, a stray cross-reference) breaks the order and is dropped.
    Some documents repeat their numbering (an IRR followed by the full Decree; NBC Divisions A, B and C): a clear
    restart starts a new block. For SECTION numbers the restart pattern is enough; for decimal and § numbers a
    "Part N"/"Section N" heading must come just before it, on the same or the previous page (anchors), so a
    numbered table is never a restart. Blocks with fewer than MIN_RUN kept headings are dropped (for example
    numbering examples in a preface). If `blocks` is given, it receives {position: (family, block number)}."""
    from collections import Counter
    keep = set()
    fams: dict = {}
    for pos, (fam, key) in cands:
        fams.setdefault(fam, []).append((pos, key))
    for fam, items in fams.items():
        seg, first, top, keyed = 0, items[0][1], items[0][1], []
        for i, (pos, key) in enumerate(items):
            if _restart(items, i, first, top) and (fam == "SECTION" or any(
                    items[i - 1][0] < ap < pos and pos[0] - ap[0] <= 1 and n == key[0] for ap, n in anchors)):
                seg, first, top = seg + 1, key, key
            top = max(top, key)
            keyed.append((pos, (seg, key)))
        kept = _lis(keyed)
        per = Counter(keyed[i][1][0] for i in kept)
        if len(per) > 1:
            kept = [i for i in kept if per[keyed[i][1][0]] >= MIN_RUN]
        keep |= {items[i][0] for i in kept}
        if blocks is not None:
            blocks.update({items[i][0]: (fam, keyed[i][1][0]) for i in kept})
    return keep


# Title lines that name the law or Division a restarted block belongs to.
BLOCK_TITLES = [
    (re.compile(r"^PRESIDENTIAL\s+DECREE\s+NO\.\s*(\d+)$"), "PD {}"),
    (re.compile(r"^REPUBLIC\s+ACT\s+NO\.\s*(\d+)$"), "RA {}"),
    (re.compile(r"^BATAS\s+PAMBANSA\s+BLG\.\s*(\d+)$"), "BP {}"),
    (re.compile(r"^RESOLUTION\s+NO\.\s*([A-Z]?-?\d+)$"), "Resolution {}"),
    (re.compile(r"^ANNEX\s+(\d+|[A-Z])$"), "Annex {}"),
    # NBC page headers: "Division B", "9.26.2.4. Division B", "Division B 9.26.2.4.", "9-172 Division B National ..."
    (re.compile(r"^(?:[A-Z]?-?[\d.()-]+\s+)?Division\s+([ABC])(?:\s+[A-Z]?-?[\d.()-]+|\s+National Building Code.*)?$"),
     "Division {}"),
]


BLOCK_SUFFIX = re.compile(r" \((?:PD|RA|BP|Resolution|Annex|Division) [^()]+\)$")


def _block_title(pages_lines: list, pno: int, idx: int):
    """The nearest law / Division title printed before position (pno, idx), looking back at most 3 pages."""
    for p in range(pno, max(0, pno - 4), -1):
        lines = pages_lines[p - 1] if p != pno else pages_lines[p - 1][:idx]
        for ln in reversed(lines):
            t = " ".join(ln.split())
            if len(t) > 60:
                continue
            for rx, fmt in BLOCK_TITLES:
                m = rx.match(t)
                if m:
                    return fmt.format(m.group(1))
    return None


def _heading(line: str, following: list[str] | None = None):
    h = _heading_kind(line, following)
    return _resolve_soft(h[0]) if h and h[1] in ("keyword", "numbered") else None


def suspicious_label(section: str) -> bool:
    """Quality check used by the tests: a label that looks like a cross-reference or a table cell."""
    if not section:
        return False
    section = BLOCK_SUFFIX.sub("", section)  # "(RA 544)", "(Division B)": the name of the law, not the title
    parts = section.split(None, 1)
    if parts[0] in ("SECTION", "Section", "SEC.", "Sec.", "RULE", "Rule", "CHAPTER", "Chapter", "PART", "Part", "Article", "§"):
        parts = section.split(None, 2)[1:]
    title = parts[1] if len(parts) > 1 else ""
    if not title:
        return True
    return not _title_ok(title, "keyword") or ("Row house" in section)


def extract_pages(path: Path) -> list[str]:
    suf = path.suffix.lower()
    if suf == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        pages = []
        for p in reader.pages:
            try:
                pages.append(p.extract_text() or "")
            except Exception:  # noqa: BLE001 - a bad page should not stop indexing
                pages.append("")
        return pages
    if suf in (".txt", ".md"):
        text = path.read_text(encoding="utf-8", errors="replace")
        return [t for t in re.split(r"\f|\n={3,}\n", text)] or [text]
    raise ARIAError(f"unsupported file type '{suf}'; use PDF, TXT or MD")


def _is_toc(page: str) -> bool:
    """A table-of-contents page: many heading-like lines or dot leaders, little body text."""
    lines = [ln for ln in page.splitlines() if ln.strip()]
    if len(lines) < 8:
        return False
    leaders = sum(1 for ln in lines if re.search(r"\.{4,}|…{2,}", ln))
    heads = sum(1 for ln in lines if _heading(ln) or re.match(r"^\s*\d+(\.\d+)+\.?\s+\S", ln))
    return leaders >= 5 or heads / len(lines) > 0.5


def _join_wrapped_title(title: str, following: list[str]):
    """A title cut at the end of the PDF line continues on the next line: "5.4 National Institute of Occupational" +
    "Safety and Health (NIOSH)". The next line is added only when it is short, in Title Case, has no figures or
    full stops, is not a heading or page header, and the body text starts right after it."""
    idx = [i for i, ln in enumerate(following) if ln.strip()]
    if len(title) < 20 or len(idx) < 2 or title.endswith((".", ":", ")")):
        return title, following  # "... (ST)" is complete: the next line is a sub-heading, not the rest of the title
    if title.isupper() and not (title.endswith((",", "-")) or title.split()[-1].lower() in CONNECTORS
                                or title.split()[-1].lower() in ("e", "di", "del", "della", "dei", "delle", "per")):
        return title, following  # "7.2.1 ... COSTRUZIONI" + "REGOLARITÀ": a sub-heading, not a cut title
    w = " ".join(following[idx[0]].split())
    after = following[idx[1]].strip()
    words = w.split()
    if (len(w) <= 40 and re.match(r"^[A-ZÀ-Ý]", w) and not re.search(r"[\d.:;,]", w)
            and w.isupper() == title.isupper() and w.lower() not in ("reserved", "general")
            and all(t[0].isupper() or t[0] == "(" or t.lower() in CONNECTORS for t in words)
            and words[-1].lower() not in CONNECTORS
            and not _heading(w) and not CAPTION.match(w) and not CAPS_WORDS.match(w)
            and not re.match(r"^Division\s+[A-C]\b", w)
            and (re.match(r"^\(?1\)", after) or _is_sentence(after) or DECIMAL.match(after))):
        return f"{title} {w}", following[idx[0] + 1:]
    return title, following


SOFT = "\u00ad"


def _resolve_soft(label: str, vocab: dict | None = None) -> str:
    """A marked line-end join inside a compound: "trans"+"mission" -> "transmission" when the document uses that word,
    otherwise the hyphen stays ("in"+"place" -> "in-place")."""
    def one(m):
        a, b = m.group(1), m.group(2)
        return a + b if vocab and vocab.get((a + b).lower(), 0) >= 2 else f"{a}-{b}"
    return re.sub(r"([A-Za-zÀ-ÿ]*)\u00ad([A-Za-zÀ-ÿ]*)", one, label)


def _fix_split_words(label: str, vocab: dict, pairs: dict | None = None) -> str:
    """Join words split by the PDF ("CIVIL ENGINEER S" -> "CIVIL ENGINEERS", "Se cretary" -> "Secretary") only when
    the document itself writes the joined word more often than the two pieces side by side ("B and C" in the NBC
    and "o di" / "di sopra" in the NTC stay apart), and the two pieces are not both real words."""
    pairs = pairs or {}
    known = lambda w: len(w) >= 3 and vocab.get(w.lower(), 0) >= 3
    toks = label.split(" ")
    out = []
    i = 0
    while i < len(toks):
        a = toks[i]
        b = toks[i + 1] if i + 1 < len(toks) else ""
        joined = vocab.get((a + b).lower(), 0)
        if (a.isalpha() and b.isalpha() and joined >= 2 and joined > pairs.get((a.lower(), b.lower()), 0)
                and not (known(a) and known(b)) and (a.isupper() == b.isupper() or b.islower())):
            out.append(a + b)
            i += 2
        else:
            out.append(a)
            i += 1
    return " ".join(out)


def _sibling_row_above(lines: list, idx: int, pno: int, plan: dict) -> bool:
    """True when the previous number of the same list ("9.1" before "9.2") is printed just above (within 6 lines),
    was refused as a heading and has no sentence under it: then this line is the next row of the same table.
    (An NBC Article refused for its title, such as "9.23.15.1. Subflooring Required" + "1) Subflooring shall ...",
    is not a table row.)"""
    m = DECIMAL.match(normalize_heading_line(lines[idx]))
    if not m:
        return False
    parent = m.group(1).rsplit(".", 1)[0]
    for j in range(idx - 1, max(-1, idx - 7), -1):
        m2 = DECIMAL.match(normalize_heading_line(lines[j]))
        if m2 and m2.group(1) != m.group(1) and m2.group(1).rsplit(".", 1)[0] == parent:
            refused = plan.get((pno, j), ("", "boundary"))[1] not in ("keyword", "numbered")
            nxt = next((ln.strip() for ln in lines[j + 1: j + 4] if ln.strip()), "")
            if re.match(r"^\(?1\)", nxt):
                return False  # "9.36.8.3. Definitions" + "1) Reserved": an NBC Article, not a table row
            return refused and not _body_follows(lines[j + 1: j + 12], m2.group(1), "numbered")
    return False


CONTENTS_LINE = re.compile(r"^(Table of Contents|TABLE OF CONTENTS|Contents|CONTENTS|INDICE|Indice|SOMMARIO|Sommario)$")


def chunk_pages_full(pages: list[str], max_chars: int = 1400):
    """Yield (page_no, section, text, section_page).

    section is "" when ARIA is not sure; citations then show only document + page.
    Pass 1 finds headings; their numbers must follow the document's order (misread numbers are dropped).
    Pass 2 cuts the text into parts and gives each part its section.
    """
    plan: dict = {}
    cands = []
    for pno, page in enumerate(pages, start=1):
        if _is_toc(page):
            continue
        lines = page.splitlines()
        contents = any(CONTENTS_LINE.match(ln.strip()) for ln in lines)
        for idx, line in enumerate(lines):
            hk = _heading_kind(line, lines[idx + 1: idx + 12])
            if not hk:
                continue
            if contents and hk[1] in ("keyword", "numbered", "item"):
                hk = ("", "boundary")  # a contents page lists headings; it is not the text under them
            if hk[1] == "numbered" and _sibling_row_above(lines, idx, pno, plan):
                hk = ("", "boundary")  # BP 220 p.27: "9.1 Minimum Water" (a table row) ... "9.2 Fire Protection"
            plan[(pno, idx)] = hk
            if hk[1] in ("keyword", "numbered"):
                key = _seq_key(hk[0])
                if key and key[1][0] > 20 and key[0] not in ("§", "SECTION"):
                    plan[(pno, idx)] = ("", "boundary")  # no chapter 33 in these codes: a misread number
                elif key:
                    cands.append(((pno, idx), key))
    # A document numbered with dashes (Caltrans "74-1.02") has no plain decimal sections: "1.2 Job site examination"
    # there is an item of a numbered list, not a section.
    dashed = sum(1 for hk in plan.values() if hk[1] == "keyword" and re.match(r"^\d{1,3}-\d", hk[0]))
    if dashed >= 50:
        for pos, hk in list(plan.items()):
            if hk[1] == "numbered":
                plan[pos] = ("", "boundary")
        cands = [c for c in cands if plan[c[0]][1] != "boundary"]
    # A heading line printed on 3 or more pages is a page header (Caltrans "SECTION 7 LEGAL RELATIONS ..."):
    # it is ignored, neither a heading nor the end of one.
    seen_on: dict = {}
    for (pno, idx), hk in plan.items():
        if hk[1] in ("keyword", "numbered"):
            seen_on.setdefault(hk[0], set()).add(pno)
    headers = {lab for lab, ps in seen_on.items() if len(ps) >= HEADER_PAGES}
    for pos, hk in list(plan.items()):
        if hk[0] in headers:
            plan[pos] = ("", "ignore")
    cands = [c for c in cands if plan[c[0]][1] != "ignore"]
    anchors = []  # "Part N" / "Section N" headings, where decimal numbering may start again
    for (pno, idx), hk in plan.items():
        m = re.match(r"^(?:PART|Part|SECTION|Section)\s+(\d+)", hk[0])
        if m and hk[1] == "keyword":
            anchors.append(((pno, idx), int(m.group(1))))
    blocks: dict = {}
    keep = _in_order(cands, tuple(anchors), blocks)
    for pos, _ in cands:
        if pos not in keep:
            plan[pos] = ("", "boundary")
    # A block after a restart is another law (PD 1096 file: the IRR, then the Decree, RA 544, RA 9266) or another
    # NBC Division. Its section names are shown with the name printed before it ("SECTION 23 ... (RA 544)"); if no
    # name is printed, the block is cited by document + page only.
    starts: dict = {}
    for pos, blk in blocks.items():
        if blk[1] > 0:
            starts[blk] = min(starts.get(blk, pos), pos)
    names = {}
    all_lines = None
    for blk, (pno, idx) in starts.items():
        if all_lines is None:
            all_lines = [pg.splitlines() for pg in pages]
        names[blk] = _block_title(all_lines, pno, idx)
    own: dict = {}  # position -> name for every heading in a restarted block ("" = no name: page only)
    for pos, blk in blocks.items():
        if blk[1] > 0:
            # the nearest title or page header before THIS heading (NBC Part 9 is in Division B even though its
            # numbers follow Division C); if none is printed nearby, the name found at the block start
            near = _block_title(all_lines, pos[0], pos[1])
            own[pos] = near or names.get(blk) or ""
    if own:
        seq = sorted(pos for pos in blocks)
        for pos, hk in list(plan.items()):
            if hk[1] != "keyword" or pos in blocks:
                continue
            # "ARTICLE I ..." / "Part 9 ..." / "CHAPTER 1": same law as the numbered heading that follows it
            j = bisect.bisect_right(seq, pos)
            if j < len(seq) and seq[j][0] - pos[0] <= 1 and seq[j] in own:
                own[pos] = own[seq[j]]
        for pos, name in own.items():
            label, kind = plan[pos]
            plan[pos] = (f"{label} ({name})", kind) if name else ("", "boundary")

    # words split by the PDF inside section names ("PROVISIO NS"): joined when the document itself proves it
    if any(hk[0] for hk in plan.values()):
        from collections import Counter
        vocab, pairs = Counter(), Counter()
        for pg in pages:
            ws = [w.lower() for w in re.findall(r"[A-Za-zÀ-ÿ]+", pg)]
            vocab.update(ws)
            pairs.update(zip(ws, ws[1:]))
        for pos, (lab, kind) in list(plan.items()):
            if lab and kind in ("keyword", "numbered"):
                plan[pos] = (_fix_split_words(_resolve_soft(lab, vocab), vocab, pairs), kind)

    current = ("", 0)  # (label, page where its heading was found)

    def label_for(pno):
        lab, hp = current
        return (lab, hp) if lab and pno - hp <= STALE_PAGES else ("", 0)

    for pno, page in enumerate(pages, start=1):
        if _is_toc(page):
            continue
        lines = page.splitlines()
        buf: list[str] = []
        buf_section = label_for(pno)
        size = 0
        for idx, line in enumerate(lines):
            hk = plan.get((pno, idx))
            if hk and hk[1] == "ignore":
                hk = None
            if hk and hk[1] == "boundary" and not buf_section[0]:
                current = ("", pno)  # nothing to end: keep the text together (no one-line parts)
                hk = None
            if hk:
                if "".join(buf).strip():
                    yield pno, buf_section[0], "\n".join(buf), buf_section[1]
                buf, size = [], 0  # blank lines before a heading do not keep the old label alive
                current = (hk[0], pno) if hk[1] in ("keyword", "numbered") else ("", pno)
                buf_section = label_for(pno)
            buf.append(line)
            size += len(line) + 1
            if size >= max_chars:
                yield pno, buf_section[0], "\n".join(buf), buf_section[1]
                buf, size, buf_section = [], 0, label_for(pno)
        if buf and "".join(buf).strip():
            yield pno, buf_section[0], "\n".join(buf), buf_section[1]


def chunk_pages(pages: list[str], max_chars: int = 1400):
    """Yield (page_no, section, text)."""
    for pno, sec, text, _ in chunk_pages_full(pages, max_chars):
        if not _too_small(text):
            yield pno, sec, text


def _too_small(text: str) -> bool:
    """A part with only a page header/footer ("Division B 3.1.6.7.", "77.9. PONTI") is not worth citing."""
    return len(re.sub(r"\s+", "", text)) < 25


def _sources() -> dict:
    from .paths import RES
    for p in (knowledge_dir() / "sources.json", RES / "knowledge" / "sources.json"):
        if p.exists():
            try:
                return {s.get("file"): s for s in json.loads(p.read_text(encoding="utf-8"))["sources"] if s.get("file")}
            except (ValueError, KeyError):
                pass
    return {}


def index_file(path: Path, country: str, name: str | None = None, source: str = "", con=None) -> dict:
    country = normalize_country(country)
    path = Path(path)
    if not path.exists():
        raise ARIAError(f"file not found: {path}")
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    doc_id = f"{country}-{sha[:12]}"
    meta = _sources().get(path.name, {})
    name = name or meta.get("name") or path.stem.replace("_", " ")
    source = source or meta.get("url") or meta.get("page_url") or "added by user"
    own = con is None
    con = con or connect()
    with _lock:
        row = con.execute("SELECT * FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
        if row:
            return dict(row)
        pages = extract_pages(path)
        n = 0
        with con:
            con.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
            for pno, section, text, spage in chunk_pages_full(pages):
                if _too_small(text):
                    continue
                con.execute("INSERT INTO chunks(text, section, doc_name, doc_id, country, page, section_page) "
                            "VALUES (?,?,?,?,?,?,?)", (text, section, name, doc_id, country, pno, spage or None))
                n += 1
            con.execute("INSERT OR REPLACE INTO documents VALUES (?,?,?,?,?,?,?,?,?)",
                        (doc_id, country, name, str(path), source, sha, len(pages), n,
                         dt.datetime.now().isoformat(timespec="seconds")))
        doc = dict(con.execute("SELECT * FROM documents WHERE doc_id=?", (doc_id,)).fetchone())
    if own:
        con.close()
    return doc


def build_index(progress=print) -> list[dict]:
    """Index every document found in knowledge/<country>/."""
    con = connect()
    done = []
    for c, f in library_files():
        try:
            d = index_file(f, c, con=con)
            done.append(d)
            progress(f"indexed {c} {f.name}: {d['pages']} pages, {d['chunks']} chunks")
        except Exception as e:  # noqa: BLE001
            progress(f"FAILED {c} {f.name}: {e}")
    con.close()
    return done


def add_document(src: Path, country: str, name: str | None = None, source: str = "") -> dict:
    """Copy a user's document into the library and index it ('Add document' button)."""
    country = normalize_country(country)
    src = Path(src)
    if src.suffix.lower() not in (".pdf", ".txt", ".md"):
        raise ARIAError("only PDF, TXT or MD documents can be added")
    dest_dir = knowledge_dir() / country.lower()
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    if src.resolve() != dest.resolve():
        shutil.copyfile(src, dest)
    return index_file(dest, country, name=name, source=source or "added by user")


def import_folder(folder: Path, progress=lambda m: None) -> list[dict]:
    """Add every PDF/TXT/MD from <folder>/<country>/ (e.g. the project's knowledge folder)."""
    folder = Path(folder)
    if not folder.is_dir():
        raise ARIAError(f"folder not found: {folder}")
    done = []
    for c in SUPPORTED:
        sub = folder / c.lower()
        if not sub.is_dir():
            sub = folder / c
            if not sub.is_dir():
                continue
        for f in sorted(sub.iterdir()):
            if f.suffix.lower() in (".pdf", ".txt", ".md"):
                try:
                    done.append(add_document(f, c))
                    progress(f"added {c} {f.name}")
                except Exception as e:  # noqa: BLE001
                    progress(f"FAILED {c} {f.name}: {e}")
    if not done:
        raise ARIAError("no documents found; the folder needs sub-folders named ph, au, ca, us, ae, it")
    return done


def documents(country: str | None = None) -> list[dict]:
    con = connect()
    with _lock:
        if country:
            rows = con.execute("SELECT * FROM documents WHERE country=? ORDER BY name", (normalize_country(country),)).fetchall()
        else:
            rows = con.execute("SELECT * FROM documents ORDER BY country, name").fetchall()
    con.close()
    return [dict(r) for r in rows]


def remove_document(doc_id: str) -> bool:
    con = connect()
    with _lock, con:
        con.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
        n = con.execute("DELETE FROM documents WHERE doc_id=?", (doc_id,)).rowcount
    con.close()
    return n > 0


MIN_COVERAGE = 0.75  # share of query words a weak (OR) match must contain


def _fold(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


def _groups(query: str, country: str) -> list[list[str]]:
    """One group per query word: [word, translations...]. Italian translations for IT."""
    words = re.findall(r"[\wÀ-ÿ]+", query.lower())
    groups, seen = [], set()
    for w in words:
        if w in STOP or len(w) < 2 or w in seen:
            continue
        seen.add(w)
        g = [w] + (IT_GLOSSARY.get(w, []) if country == "IT" else [])
        groups.append(g)
    return groups


def _terms(query: str, country: str) -> list[str]:
    return [t for g in _groups(query, country) for t in g]


SUFFIXES = ("ations", "ation", "ingly", "edly", "ings", "ing", "ies", "ied", "ed", "es", "s", "e")


def _stem(w: str) -> str:
    """Small suffix stripper (slope ~ sloping, guards ~ guard; cover is not covenant)."""
    w = _fold(w)
    for suf in SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)]
    return w


def _coverage(text: str, groups: list[list[str]]) -> float:
    words = {_stem(x) for x in re.findall(r"[\wÀ-ÿ]+", text)}
    hit = sum(1 for g in groups if any(_stem(w) in words for w in g))
    return hit / len(groups)


def search(country, query: str, limit: int = 5) -> dict:
    """Search one country's library. Returns {"found": bool, "hits": [...]}.

    First all query words must match (AND). If nothing matches, a weaker search (OR) is tried, but a hit
    is kept only if it contains at least 75% of the query words. Otherwise: "Not in my library".
    """
    country = normalize_country(country)
    if not query or not str(query).strip():
        raise ARIAError("missing search query")
    groups = _groups(str(query), country)
    if not groups:
        raise ARIAError("search query has no useful words")
    con = connect()
    hits = []
    match = "match: all words"
    q_and = " AND ".join("(" + " OR ".join(f'"{t}"' for t in g) + ")" for g in groups)
    q_or = " OR ".join(f'"{t}"' for g in groups for t in g)
    sql = ("SELECT doc_id, doc_name, section, page, snippet(chunks, 0, '[', ']', ' … ', 40) AS snip, "
           "text, bm25(chunks, 1.0, 2.0, 0.5) AS score FROM chunks WHERE chunks MATCH ? AND country = ? "
           "ORDER BY score LIMIT ?")
    with _lock:
        hits = con.execute(sql, (q_and, country, limit)).fetchall()
        if not hits and len(groups) > 1:
            match = "match: most words"
            rows = con.execute(sql, (q_or, country, limit * 10)).fetchall()
            hits = [r for r in rows if _coverage(f"{r['doc_name']} {r['section']} {r['text']}", groups) >= MIN_COVERAGE][:limit]
        docs = {r["doc_id"]: dict(r) for r in con.execute("SELECT * FROM documents WHERE country=?", (country,))}
    con.close()
    out = []
    for r in hits:
        d = docs.get(r["doc_id"], {})
        sec = r["section"] or ""
        cite = f"{r['doc_name']}, {sec}, page {r['page']}" if sec else f"{r['doc_name']}, page {r['page']}"
        sure = bool(sec)
        out.append({"doc_id": r["doc_id"], "document": r["doc_name"], "section": sec, "citation": cite, "section_sure": sure,
                    "page": r["page"], "snippet": r["snip"], "text": r["text"][:1500], "source": d.get("source", ""),
                    "score": round(-r["score"], 3), "match": match,
                    "coverage": 1.0 if match == "match: all words"
                    else round(_coverage(f"{r['doc_name']} {r['section']} {r['text']}", groups), 2)})
    return {"country": country, "query": query, "terms": [t for g in groups for t in g], "found": bool(out), "hits": out,
            "documents_in_library": len(docs),
            "message": "" if out else f"Not in my library for {country}."}


if __name__ == "__main__":  # python -m engine.kb
    build_index()
