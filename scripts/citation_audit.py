"""Audit section labels in a knowledge index: count labels that look wrong, and show sample citations.

Run: .venv\\Scripts\\python scripts\\citation_audit.py [path-to-knowledge.db]
"""
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
db = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "data" / "knowledge.db")
os.environ["ARIA_KB_DB"] = db

from engine.kb import search, suspicious_label  # noqa: E402

con = sqlite3.connect(db)
rows = con.execute("SELECT country, doc_name, section, page FROM chunks").fetchall()
total = len(rows)
blank = sum(1 for r in rows if not r[2])
bad = [(c, d, s, p) for c, d, s, p in rows if suspicious_label(s)]
print(f"chunks: {total}; without section (doc + page only): {blank} ({100 * blank / max(total, 1):.0f}%)")
print(f"suspicious labels: {len(bad)}")
for c, d, s, p in bad[:20]:
    print(f"   {c} {d[:25]} p{p}: {s[:80]}")
countries = {r[0] for r in rows}
QUERIES = [("PH", "parking slot hospital"), ("PH", "glossary abutment"), ("PH", "sidewalk compressive strength"),
           ("PH", "minimum level of completion"), ("PH", "minimum road right-of-way subdivision"),
           ("PH", "minimum lot area row house"), ("CA", "guard height"), ("US", "trench slope protective system"),
           ("IT", "concrete cover")]
for c, q in QUERIES:
    if c not in countries:
        continue
    r = search(c, q, 4)
    print(f"[{c}] {q}")
    for h in r["hits"]:
        print("     ", h["citation"][:120])
