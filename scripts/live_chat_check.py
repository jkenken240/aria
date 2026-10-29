"""Live check: one chat message per calculation tool through the real local brain (Ollama).

Run: .venv\\Scripts\\python scripts\\live_chat_check.py
Writes docs/live_chat_check.json. Results are recorded honestly (a small local model can miss).
"""
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import os  # noqa: E402

tmp = tempfile.mkdtemp()
os.environ["ARIA_DATA_DIR"] = tmp
os.environ["ARIA_REPORTS_DIR"] = tmp
os.environ["ARIA_KB_DB"] = str(ROOT / "data" / "knowledge.db")
os.environ.pop("ARIA_TEST_BRAIN", None)

from brain.agent import Agent  # noqa: E402
from engine.db import DB  # noqa: E402

CASES = [
    ("concrete_volume", "Compute concrete for a 6 x 4 m slab, 150 mm thick, add 5% waste.", "volume_with_waste_m3", 3.78),
    ("earthworks_average_end_area", "Earthworks by average end area: stations 0, 20, 40, 60 m; cut areas 12.5, 15, 9.5, 0 m2; fill areas 0, 2, 4, 6.5 m2.", "cut_volume_m3", 615.0),
    ("earthworks_prismoidal", "Prismoidal volume: length 40 m, end areas 12.5 m2 and 9.5 m2, mid area 15 m2.", "volume_m3", 546.667),
    ("trench", "Trench 50 m long, 0.9 m wide, 1.5 m deep with a 600 mm pipe, no bedding. Excavation and backfill?", "backfill_m3", 53.363),
    ("pavement", "Concrete road pavement 100 m long, 6 m wide, 200 mm thick on 150 mm base course.", "pavement_volume_m3", 120.0),
    ("curb_and_gutter", "Curb and gutter on both sides of a 100 m road.", "total_length_lm", 200.0),
    ("rebar_weight", "Rebar weight: 50 bars of 12 mm x 6 m and 30 bars of 16 mm x 6 m.", "total_weight_kg", 551.111),
    ("formwork_area", "Formwork for a 6 x 4 m slab, 150 mm thick, including edges.", "total_m2", 27.0),
    ("unit_convert", "Convert 120 m3 to cubic yards.", "value", 156.954),
]


def main():
    only = sys.argv[1:]
    agent = Agent(DB(Path(tmp) / "t.db"))
    st = agent.status()
    print("brain:", st["active"])
    out = {"brain": st["active"], "cases": []}
    for tool, msg, key, expected in CASES:
        if only and tool not in only:
            continue
        t = time.time()
        try:
            r = agent.chat(None, msg, country="PH", units="metric")
        except Exception as e:  # noqa: BLE001
            out["cases"].append({"tool": tool, "ok": False, "error": str(e)})
            continue
        calcs = [c["result"] for c in r["cards"] if c["type"] == "calc"]
        got = next((c["values"].get(key) for c in calcs if c["tool"] == tool), None)
        ok = got == expected
        row = {"tool": tool, "message": msg, "tools_called": [c["tool"] for c in calcs], "value": got,
               "expected": expected, "ok": ok, "seconds": round(time.time() - t, 1),
               "unverified_numbers": r["unverified_numbers"], "errors": [c["message"] for c in r["cards"] if c["type"] == "error"],
               "retries": r.get("retries"), "check": r.get("check"), "reply": r["reply"][:300]}
        out["cases"].append(row)
        print(f"{'PASS' if ok else 'MISS'} {tool:30} got={got} expected={expected} ({row['seconds']} s) {row['errors'][:1]} check={row['check']} retries={row['retries']}")
        if not ok:
            print("   reply:", " ".join(row["reply"].split())[:300])
    out["passed"] = sum(c["ok"] for c in out["cases"])
    out["total"] = len(out["cases"])
    if only:
        print(f"{out['passed']}/{len(out['cases'])} passed (partial run, file not written)")
        return
    (ROOT / "docs" / "live_chat_check.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"{out['passed']}/{len(CASES)} passed")


if __name__ == "__main__":
    main()
