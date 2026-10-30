"""Independent checks of the section labels in a built library index.

These checks do NOT reuse the rules that created the labels. They look at the result:
  1. the label's number must really be written on the page where the heading was found;
  2. no "Division A/B/C" page headers as labels;
  3. no impossible chapter numbers (e.g. "33.3" in a code with 12 chapters) and no doubled first digit
     that is rare in the document;
  4. no cross-reference or sentence titles (title starting with a small letter, ")" or ",", or containing a verb
     such as "shall" or "is"; a title that runs on into a sentence on the next line; a title that repeats itself);
  5. span check: a labelled part must not contain a later heading-shaped line with another number. The audit's own
     heading shapes are wider than the labeller's (glyph-coded numbers, Caltrans section lines, keyword headings,
     a number alone on a line followed by a title line).
"""
from __future__ import annotations

import re
import sqlite3
from collections import Counter

NUM = re.compile(r"^(?:§\s*|SECTION\s+|Section\s+|SEC\.\s+|Sec\.\s+|RULE\s+|Rule\s+|CHAPTER\s+|Chapter\s+|PART\s+|Part\s+|ARTICLE\s+|Article\s+)?"
                 r"([A-Z]?\d[\d.\-]*[A-Z]?(?:\([0-9a-z]{1,3}\))*|[IVXLC]+)(?![\w])")


def _number(label: str) -> str:
    m = NUM.match(label)
    return m.group(1).rstrip(".") if m else ""


def _title(label: str) -> str:
    num = _number(label)
    i = label.find(num)
    return label[i + len(num):].strip(" .") if num and i >= 0 else label


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text)


# Any line that LOOKS like a heading. These patterns belong to the audit and are deliberately WIDER than the
# labelling code's rules, so the audit can find headings the labeller missed.
HEAD_SHAPED = re.compile(
    r"^(§\s*\d+\.\d+"
    r"|(?:SECTION|Section|SEC\.|Sec\.|ARTICLE|Article|RULE|Rule|PART|Part|CHAPTER|Chapter|CAPITOLO|Capitolo)\s+"
    r"(?:\d+(?:\.\d+)*|[IVXLC]+)"
    r"|[A-Z]?\d{1,2}(?:\.\d{1,2})+)\.?\s*[-–:.]?\s+[A-ZÀ-Ý][A-Za-zÀ-ÿ]")
# Caltrans: "74 PUMPING EQUIPMENT", "74-1 GENERAL", "74-1.01 GENERAL", "83-2.01A(3) Construction"
CALTRANS = re.compile(r"^(\d{1,3}(?:-\d{1,2})?)\s+(?=[A-Z ,&'/()\-]*[A-Z]{3})[A-Z][A-Z ,&'/()\-]{3,}$"
                      r"|^(\d{1,3}-\d{1,2}\.\d{2}[A-Z]?(?:\([0-9a-z]{1,3}\))*)\s+[A-Z][A-Za-z]")
BARE_NUMBER = re.compile(r"^([A-Z]?\d{1,2}(?:\.\d{1,2})+)\.?$")  # "9.8.8.3." alone, title on the next line
# One Circolare font writes headings as glyph codes: /g5 = C, /g342../g351 = 0..9, /g495 = "."
GLYPH = {"5": "C", "495": ".", **{str(342 + i): str(i) for i in range(10)}}


def _decode_glyphs(line: str) -> str:
    out = []
    for code in re.findall(r"/g(\d+)", re.match(r"^(?:/g\d+)*", line).group(0)):
        if code not in GLYPH:
            break
        out.append(GLYPH[code])
    return "".join(out)


def _line_number(line: str, nxt: str = "", prev: str = ""):
    raw = line.strip()
    dec = _decode_glyphs(raw)
    if re.fullmatch(r"C?\d{1,2}(?:\.\d{1,2})+", dec):
        return dec  # a glyph-coded heading number
    s = re.sub(r"/g\d+", " ", raw)
    s = re.sub(r"^CC(?=\d)", "C", s)
    s = " ".join(s.split())
    if re.search(r"\bDivision\s+[A-C]\b", s):
        return None  # NBC page header
    m = HEAD_SHAPED.match(s)
    if m:
        return re.sub(r"^(§|SECTION|Section|SEC\.|Sec\.|ARTICLE|Article|RULE|Rule|PART|Part|CHAPTER|Chapter|CAPITOLO|"
                      r"Capitolo)\s*", "", m.group(1)).replace(" ", "")
    m = CALTRANS.match(s)
    if m:
        return m.group(1) or m.group(2)
    m = BARE_NUMBER.match(s)
    # a number alone on its line, a title on the next line, and the line before ends a sentence
    # (not a wrapped reference such as "... under section 68-" / "1.03.")
    if (m and not m.group(1).startswith("0") and re.match(r"^[A-ZÀ-Ý][A-Za-zÀ-ÿ]", nxt.strip())
            and len(nxt.strip()) < 90 and (not prev.strip() or prev.strip()[-1] in ".:;)")):
        return m.group(1)
    return None


def later_headings(text: str, label: str, headers: frozenset = frozenset()) -> list[str]:
    """Heading-shaped lines inside a labelled part whose number is not the label's number.
    `headers` are page-header lines (printed on many pages), which are not headings."""
    own = _number(label).replace(" ", "")
    lines = text.splitlines()
    out = []
    for i, ln in enumerate(lines):
        if " ".join(ln.split()) in headers:
            continue
        n = _line_number(ln, next((x for x in lines[i + 1:] if x.strip()), ""),
                         next((x for x in reversed(lines[:i]) if x.strip()), ""))
        if n and n != own:
            out.append(n)
    return out


def runs_on(text: str, label: str) -> bool:
    """True when the heading line of `label` continues on the next line in small letters ("1.1 This practice
    semi-qualitatively tests" / "the ..."): the "title" is the start of a sentence. Evidence taken from the stored
    text, not from the labelling rules."""
    num = _number(label)
    if not re.match(r"^[A-Z]?\d{1,2}(\.\d{1,2})+$", num):
        return False  # only decimal numbers (keyword headings such as "SECTION 8" often wrap their title)
    lines = [" ".join(ln.split()) for ln in text.splitlines() if ln.strip()]
    for i, ln in enumerate(lines[:-1]):
        flat = lambda x: re.sub(r"(?<=\d)\.(?=\D)", "", _norm(x))  # "2.1.2.4. Info" and "2.1.2.4 Info" match
        if flat(ln).startswith(flat(label.split(" (")[0])[: len(_norm(num)) + 6]):
            nxt = lines[i + 1]
            if ln.endswith("-") and not ln.endswith(" -"):
                return True  # the title is cut in the middle of a word
            return bool(re.match(r"^[a-zà-ÿ]", nxt)) and not re.match(r"^[a-z]\)|^and\b|^or\b", nxt)
    return False


def _sibling_above(parts: list, label: str):
    """The number of the previous row of the same list ("9.1" for "9.2") when it is printed within the 6 lines
    above the heading line of `label` on its page (read from the stored text); otherwise None."""
    num = _number(label)
    if not re.match(r"^\d{1,2}(\.\d{1,2})+$", num):
        return None
    lines = [" ".join(ln.split()) for _, t in parts for ln in t.splitlines() if ln.strip()]
    title = label.split(" (")[0]
    for i, ln in enumerate(lines):
        if re.sub(r"\s|\.(?=\s)", "", ln).startswith(re.sub(r"\s", "", title)[: len(num) + 6]):
            parent = num.rsplit(".", 1)[0]
            for prev in reversed(lines[max(0, i - 6):i]):
                m = re.match(r"^(\d{1,2}(?:\.\d{1,2})+)\.?\s", prev)
                if m and m.group(1) != num and m.group(1).rsplit(".", 1)[0] == parent:
                    k = lines.index(prev, max(0, i - 6))
                    for after in lines[k + 1:k + 4]:  # a wrapped title or its first Article may come first
                        if re.match(r"^\(?1\)", after) or (len(after.split()) >= 6 and sum(c.islower() for c in after) >= 15):
                            return None  # a sentence follows the row above: it is a heading too, not a table row
                    return m.group(1)
            return None
    return None


WORD = re.compile(r"[A-Za-zÀ-ÿ]+")
JOINERS = {"and", "or", "of", "for", "the", "to", "in", "on", "with", "e", "di", "del", "della", "dei", "delle", "per"}


def glued_words(title: str, page_text: str, doc_words, doc_pairs) -> list[str]:
    """Title words that are not printed on the heading page but whose two pieces are printed side by side there,
    while the document usually writes the pieces apart ("Band" for "B and", "odi" for "o di")."""
    words = [w.lower() for w in WORD.findall(page_text)]
    on_page = set(words)
    split = {a + b: (a, b) for a, b in zip(words, words[1:])}
    out = []
    for w in WORD.findall(title):
        lw = w.lower()
        if len(lw) >= 3 and lw not in on_page and lw in split:
            a, b = split[lw]
            # both pieces are common words of the document, and it usually writes them apart
            if (doc_words.get(a, 0) >= 3 and doc_words.get(b, 0) >= 3
                    and doc_pairs.get((a, b), 0) >= doc_words.get(lw, 0)):
                out.append(w)
    return out


def joined_subheading(title: str, page_text: str, num: str) -> bool:
    """An ALL-CAPS title that goes on past its own heading line although that line was complete (the next line is
    a sub-heading: "7.2.1 ... COSTRUZIONI" + "REGOLARITÀ", "7.3.6.1 ELEMENTI STRUTTURALI (ST)" + "VERIFICHE ...")."""
    t = title.split(" (")[0] if re.search(r" \((?:PD|RA|BP|Resolution|Annex|Division) [^()]+\)$", title) else title
    if not t.isupper():
        return False
    for ln in page_text.splitlines():
        s = " ".join(re.sub(r"/g\d+", " ", ln).split())
        if s.startswith(num):
            line_title = s[len(num):].strip(" .")
            if line_title and t.startswith(line_title) and len(t) > len(line_title) + 1:
                last = line_title.split()[-1]
                return not (line_title.endswith((",", "-")) or last.lower() in JOINERS)
    return False


def problems(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute("SELECT rowid, doc_id, doc_name, country, page, section, section_page FROM chunks "
                       "WHERE section != ''").fetchall()
    # span check: a labelled part must not contain a later heading with another number
    # page headers, found from the stored text: the same line printed on 3 or more pages of a document, or the
    # same first line at the top of 2 or more pages
    pages_of: dict = {}
    tops_of: dict = {}
    first_seen = set()
    by_page: dict = {}  # (doc, page) -> [(section, text)], read once
    for doc_id, page, sec, text in con.execute("SELECT doc_id, page, section, text FROM chunks ORDER BY rowid"):
        by_page.setdefault((doc_id, page), []).append((sec, text))
    for (doc_id, page), parts in by_page.items():
        for _sec, text in parts:
            lines = [" ".join(ln.split()) for ln in text.splitlines()]
            if (doc_id, page) not in first_seen:
                first_seen.add((doc_id, page))
                top = next((ln for ln in lines if ln), "")
                tops_of.setdefault((doc_id, top), set()).add(page)
            for ln in lines:
                if len(ln) > 3:
                    pages_of.setdefault((doc_id, ln), set()).add(page)
    headers: dict = {}
    for (doc_id, ln), ps in pages_of.items():
        if len(ps) >= 3 or len(tops_of.get((doc_id, ln), ())) >= 2:
            headers.setdefault(doc_id, set()).add(ln)
    headers = {d: frozenset(v) for d, v in headers.items()}
    del pages_of
    span = {}
    for doc_id, page, sec, text in con.execute("SELECT doc_id, page, section, text FROM chunks WHERE section != ''"):
        lh = later_headings(text, sec, headers.get(doc_id, frozenset()))
        if lh:
            span.setdefault((doc_id, sec), []).append((page, lh[0]))
    out = []
    # page text per (doc, page), only for pages that hold a heading
    need = {(r[1], r[6]) for r in rows if r[6]}
    page_text: dict = {}
    for doc_id, p in need:
        page_text[(doc_id, p)] = _norm(" ".join(t for (t,) in con.execute(
            "SELECT text FROM chunks WHERE doc_id=? AND page=?", (doc_id, p))))
    tops = Counter()
    for r in rows:
        n = _number(r[5])
        if re.match(r"^\d+\.\d", n):
            tops[(r[1], n.split(".")[0])] += 1
    doc_counts: dict = {}
    label_numbers: dict = {}
    for r in rows:
        label_numbers.setdefault(r[1], set()).add(_number(r[5]))
    seen = set()
    for rowid, doc_id, doc, country, page, sec, spage in rows:
        if (doc_id, sec, spage) in seen:
            continue
        seen.add((doc_id, sec, spage))
        num, title = _number(sec), _title(sec)
        why = []
        if not spage:
            why.append("no heading page recorded")
        elif num and _norm(num) not in page_text.get((doc_id, spage), ""):
            why.append(f"number {num} not found on page {spage}")
        if re.fullmatch(r"Division\s+[A-C]", title):
            why.append("page header 'Division X'")
        if re.match(r"^\d+\.\d", num):
            top = num.split(".")[0]
            if int(top) > 20 and not sec.startswith("§"):
                why.append(f"chapter {top} does not exist")
            elif len(top) == 2 and top[0] == top[1] and tops[(doc_id, top)] < 5:
                why.append(f"doubled first digit {top} (rare in this document)")
        if title and (title[0].islower() or title[0] in "),;"):
            why.append("title looks like a cross-reference or a sentence")
        elif re.search(r"\b(shall|must|should|hereby|is|are|was|were|will|may)\b", title):
            why.append("title contains a verb: it is a sentence, not a title")
        if not title:
            why.append("no title")
        if spage and any(runs_on(t, sec) for s2, t in by_page.get((doc_id, spage), []) if s2 == sec):
            why.append("the title runs on into a sentence on the next line")
        if re.search(r"(\b\w+ \w+\b) \1\b", title):
            why.append("title repeats itself (a table row printed in columns)")
        sib = _sibling_above(by_page.get((doc_id, spage), []), sec) if spage else None
        if sib and sib not in label_numbers.get(doc_id, ()):
            why.append(f"row {sib} just above it is not a heading: this is a row of the same table or list")
        if spage:
            ptext = "\n".join(t for _, t in by_page.get((doc_id, spage), []))
            if doc_id not in doc_counts:
                dw, dp = Counter(), Counter()
                for (d2, _p), parts in by_page.items():
                    if d2 == doc_id:
                        for _, t in parts:
                            ws = [w.lower() for w in WORD.findall(t)]
                            dw.update(ws)
                            dp.update(zip(ws, ws[1:]))
                doc_counts[doc_id] = (dw, dp)
            glued = glued_words(title, ptext, *doc_counts[doc_id])
            if glued:
                why.append(f"word(s) {', '.join(glued)} are printed as two words on the page")
            if num and joined_subheading(title, ptext, num):
                why.append("a sub-heading line was joined to the title")
        m = re.search(r"\(Division ([ABC])\)$", sec)
        if m and spage:
            divs = set(re.findall(r"\bDivision ([ABC])\b", " ".join(t for _, t in by_page.get((doc_id, spage), []))))
            if divs and m.group(1) not in divs:
                why.append(f"label says Division {m.group(1)} but the page shows Division {'/'.join(sorted(divs))}")
        if (doc_id, sec) in span:
            p, n = span[(doc_id, sec)][0]
            why.append(f"text on page {p} contains another heading {n} under this label")
        if why:
            out.append({"country": country, "document": doc, "page": page, "section": sec, "problems": why})
    return out


if __name__ == "__main__":  # python -m engine.kb_audit [path-to-knowledge.db]
    import sys
    from .kb import db_path
    con = sqlite3.connect(sys.argv[1] if len(sys.argv) > 1 else str(db_path()))
    labels = con.execute("SELECT count(DISTINCT doc_id || '|' || section) FROM chunks WHERE section != ''").fetchone()[0]
    bad = problems(con)
    print(f"labels checked: {labels}; labels failing an independent check: {len(bad)}")
    for b in bad[:30]:
        print(f"   {b['country']} {b['document'][:30]} p{b['page']}: {b['section'][:70]}  <- {'; '.join(b['problems'])}")
    sys.exit(1 if bad else 0)
