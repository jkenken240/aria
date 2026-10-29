"""Knowledge base: full-text search (SQLite FTS5) over code documents.

Documents live in knowledge/<country>/ (PDF, TXT, MD). Each page is split into
chunks; each chunk remembers its document, page and the nearest section heading,
so answers can cite "document + section".
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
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
  text, section, doc_name, doc_id UNINDEXED, country UNINDEXED, page UNINDEXED,
  tokenize = 'porter unicode61 remove_diacritics 2');
"""

# Lines that look like section headings in the supported documents.
HEADING_RES = [
    re.compile(r"^(§\s*\d{3,4}\.\d+[a-z]?)\s+(.{3,90})$"),                                      # OSHA § 1926.651
    re.compile(r"^((?:SECTION|Section|SEC\.|Sec\.)\s+[\dIVXLC]+(?:[\.\-]\d+)*[A-Z]?)\.?\s*[-–:.]?\s*(.{0,90})$"),
    re.compile(r"^((?:RULE|Rule|ARTICLE|Article|Art\.|CHAPTER|Chapter|CAPITOLO|Capitolo|PART|Part)\s+[\dIVXLC]+(?:\.\d+)*)\.?\s*[-–:.]?\s*(.{0,90})$"),
    re.compile(r"^(\d{1,2}(?:\.\d{1,2}){1,6})\.?\s+([A-ZÀ-Ý][^\n]{2,90})$"),                     # 4.1.6.1.3 Copriferro
    re.compile(r"^(\d{2,3}-\d+\.\d{2}[A-Z]?(?:\(\d+\))?)\s+(.{2,90})$"),                         # Caltrans 90-1.02B
    re.compile(r"^([A-Z]\d(?:\.\d+){1,4})\s+([A-Z][^\n]{2,90})$"),                               # NCC A5.2 / NBC 9.10.1
]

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


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(db_path(), check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def _heading(line: str):
    s = line.strip()
    if len(s) < 4 or len(s) > 120:
        return None
    for rx in HEADING_RES:
        m = rx.match(s)
        if m:
            label = m.group(1).strip()
            title = (m.group(2) or "").strip(" .:-–")
            if re.search(r"\.{4,}", s):  # table-of-contents line with dot leaders
                return None
            return f"{label} {title}".strip()[:120]
    return None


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


def chunk_pages(pages: list[str], max_chars: int = 1400):
    """Yield (page_no, section, text)."""
    section = ""
    for pno, page in enumerate(pages, start=1):
        if _is_toc(page):
            continue
        buf: list[str] = []
        buf_section = section
        size = 0
        for line in page.splitlines():
            h = _heading(line)
            if h and buf and "".join(buf).strip():
                yield pno, buf_section, "\n".join(buf)
                buf, size = [], 0
            if h:
                section = h
                if not buf:
                    buf_section = section
            buf.append(line)
            size += len(line) + 1
            if size >= max_chars:
                yield pno, buf_section, "\n".join(buf)
                buf, size, buf_section = [], 0, section
        if buf and "".join(buf).strip():
            yield pno, buf_section, "\n".join(buf)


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
            for pno, section, text in chunk_pages(pages):
                con.execute("INSERT INTO chunks(text, section, doc_name, doc_id, country, page) VALUES (?,?,?,?,?,?)",
                            (text, section, name, doc_id, country, pno))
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
    for c in SUPPORTED:
        folder = knowledge_dir() / c.lower()
        if not folder.is_dir():
            continue
        for f in sorted(folder.iterdir()):
            if f.suffix.lower() in (".pdf", ".txt", ".md") and not f.name.startswith("."):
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
        out.append({"doc_id": r["doc_id"], "document": r["doc_name"], "section": r["section"] or "(section not detected)",
                    "page": r["page"], "snippet": r["snip"], "text": r["text"][:1500], "source": d.get("source", ""),
                    "score": round(-r["score"], 3), "match": match,
                    "coverage": 1.0 if match == "match: all words"
                    else round(_coverage(f"{r['doc_name']} {r['section']} {r['text']}", groups), 2)})
    return {"country": country, "query": query, "terms": [t for g in groups for t in g], "found": bool(out), "hits": out,
            "documents_in_library": len(docs),
            "message": "" if out else f"Not in my library for {country}."}


if __name__ == "__main__":  # python -m engine.kb
    build_index()
