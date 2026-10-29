"""Independent checks of the section labels in a built library index.

These checks do NOT reuse the rules that created the labels. They look at the result:
  1. the label's number must really be written on the page where the heading was found;
  2. no "Division A/B/C" page headers as labels;
  3. no impossible chapter numbers (e.g. "33.3" in a code with 12 chapters) and no doubled first digit
     that is rare in the document;
  4. no cross-reference or sentence-fragment titles (title starting with a small letter, ")" or ",").
"""
from __future__ import annotations

import re
import sqlite3
from collections import Counter

NUM = re.compile(r"^(?:§\s*|SECTION\s+|Section\s+|SEC\.\s+|Sec\.\s+|RULE\s+|Rule\s+|CHAPTER\s+|Chapter\s+|PART\s+|Part\s+)?"
                 r"([A-Z]?\d[\d.\-]*[A-Z]?|[IVXLC]+)\b")


def _number(label: str) -> str:
    m = NUM.match(label)
    return m.group(1).rstrip(".") if m else ""


def _title(label: str) -> str:
    num = _number(label)
    i = label.find(num)
    return label[i + len(num):].strip(" .") if num and i >= 0 else label


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text)


# Any line that LOOKS like a heading (written here on purpose without the labelling code's rules).
HEAD_SHAPED = re.compile(r"^(§\s*\d+\.\d+|(?:SECTION|Section|SEC\.|Sec\.)\s+\d+|[A-Z]?\d{1,2}(?:\.\d{1,2})+)\.?\s+"
                         r"[A-ZÀ-Ý][A-Za-zÀ-ÿ]")


def _line_number(line: str):
    s = re.sub(r"/g\d+", " ", line.strip())
    s = re.sub(r"^CC(?=\d)", "C", s)
    s = " ".join(s.split())
    if re.search(r"\bDivision\s+[A-C]\b", s):
        return None  # NBC page header
    m = HEAD_SHAPED.match(s)
    if not m:
        return None
    return re.sub(r"^(§|SECTION|Section|SEC\.|Sec\.)\s*", "", m.group(1)).replace(" ", "")


def later_headings(text: str, label: str) -> list[str]:
    """Heading-shaped lines inside a labelled part whose number is not the label's number."""
    own = _number(label).replace(" ", "")
    out = []
    for ln in text.splitlines():
        n = _line_number(ln)
        if n and n != own:
            out.append(n)
    return out


def problems(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute("SELECT rowid, doc_id, doc_name, country, page, section, section_page FROM chunks "
                       "WHERE section != ''").fetchall()
    # span check: a labelled part must not contain a later heading with another number
    span = {}
    for doc_id, page, sec, text in con.execute("SELECT doc_id, page, section, text FROM chunks WHERE section != ''"):
        lh = later_headings(text, sec)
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
        if not title:
            why.append("no title")
        if (doc_id, sec) in span:
            p, n = span[(doc_id, sec)][0]
            why.append(f"text on page {p} contains another heading {n} under this label")
        if why:
            out.append({"country": country, "document": doc, "page": page, "section": sec, "problems": why})
    return out
