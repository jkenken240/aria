"""Audit section labels in a knowledge index with checks that are independent of the labelling rules.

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

from engine.kb import search  # noqa: E402
from engine.kb_audit import problems  # noqa: E402

con = sqlite3.connect(db)
total = con.execute("SELECT count(*) FROM chunks").fetchone()[0]
blank = con.execute("SELECT count(*) FROM chunks WHERE section=''").fetchone()[0]
labels = con.execute("SELECT count(DISTINCT doc_id || '|' || section) FROM chunks WHERE section!=''").fetchone()[0]
bad = problems(con)
print(f"text parts: {total}; cited by document + page only: {blank} ({100 * blank / max(total, 1):.0f}%)")
print(f"distinct section labels: {labels}; labels failing an independent check: {len(bad)}")
for b in bad[:30]:
    print(f"   {b['country']} {b['document'][:28]} p{b['page']}: {b['section'][:70]}  <- {'; '.join(b['problems'])}")
countries = {c for (c,) in con.execute("SELECT DISTINCT country FROM chunks")}
QUERIES = [("PH", "parking slot hospital"), ("PH", "glossary abutment"), ("PH", "minimum road right-of-way subdivision"),
           ("PH", "minimum lot area row house"), ("CA", "guard height"), ("CA", "handrail height"),
           ("US", "guardrail height"), ("US", "trench slope protective system"), ("IT", "concrete cover"),
           ("IT", "wind load"), ("IT", "snow load"), ("IT", "seismic foundation")]
for c, q in QUERIES:
    if c not in countries:
        continue
    print(f"[{c}] {q}")
    for h in search(c, q, 4)["hits"]:
        print("     ", h["citation"][-110:])
