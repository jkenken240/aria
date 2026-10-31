"""Live check of the experience layer with the installed local models (Ollama). Not part of pytest.

Part A — fact extraction: each model reads 18 house requests into JSON (structured output). Scored field by field
against hand-written answers, (a) the model alone and (b) after ARIA's checks (numbers must be in the text).
Part B — experience scenarios: the 7x7 m house in all six countries (level 1) and a 2-storey house in all six
(level 2), through the real chat agent with the model. Same checks as brain/tests/test_experience.py.
Part C — explanation: the model's short "engineer's note"; a note with any digit is rejected.

Writes docs/live_experience_check.json. Run:  python scripts/live_experience_check.py [model ...]
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("ARIA_DATA_DIR", tempfile.mkdtemp(prefix="aria_live_", dir=str(ROOT / ".tmp")))

from brain import house_flow  # noqa: E402
from brain.agent import Agent  # noqa: E402
from brain.llm import OllamaLLM  # noqa: E402
from engine.db import DB  # noqa: E402

EXTRACT = [
    ("Estimate a 7x7 m bungalow, 3 m height, premium, fully furnished, PH, include workers and professional fees",
     {"country": "PH", "length": 7, "width": 7, "height": 3, "storeys": 1, "finish": "premium", "furnished": "full"}),
    ("I want to build a house of seven by eight meters in the Philippines, two bedrooms and one toilet, standard finish",
     {"country": "PH", "length": 7, "width": 8, "bedrooms": 2, "toilets": 1, "finish": "standard"}),
    ("How much for a 2-storey house 8 x 10 m in Australia, 4 bedrooms, 2 bathrooms, hip roof?",
     {"country": "AU", "length": 8, "width": 10, "storeys": 2, "bedrooms": 4, "toilets": 2, "roof_type": "hip"}),
    ("Cost of a 30 by 40 ft single storey home in the US, economy", {"country": "US", "length": 30, "width": 40, "storeys": 1, "finish": "economy"}),
    ("Budget for a villa in Dubai, 12 x 15 m, premium, fully furnished, flat roof",
     {"country": "AE", "length": 12, "width": 15, "finish": "premium", "furnished": "full", "roof_type": "flat"}),
    ("Preventivo per una casa: Italy, 10 x 10 m, one storey, standard finish, 2 bedrooms",
     {"country": "IT", "length": 10, "width": 10, "storeys": 1, "finish": "standard", "bedrooms": 2}),
    ("Estimate a Canadian bungalow 10 m by 12 m with 3 bedrooms and 2 baths, 2.4 m ceilings",
     {"country": "CA", "length": 10, "width": 12, "bedrooms": 3, "toilets": 2, "height": 2.4}),
    ("Quote for a two storey house in Italy, 8 by 9 meters, premium", {"country": "IT", "length": 8, "width": 9, "storeys": 2, "finish": "premium"}),
    ("bungalow 6x9m PH no sewer economy 2BR", {"country": "PH", "length": 6, "width": 9, "storeys": 1, "finish": "economy", "bedrooms": 2, "sewer_available": False}),
    ("Estimate a house in Australia, 15 x 12 m, gable roof, standard, semi furnished",
     {"country": "AU", "length": 15, "width": 12, "roof_type": "gable", "finish": "standard", "furnished": "basic"}),
    ("We need the cost to build a 2 story home 28 x 32 ft in the USA with 4 bedrooms and 3 bathrooms",
     {"country": "US", "length": 28, "width": 32, "storeys": 2, "bedrooms": 4, "toilets": 3}),
    ("UAE villa estimate 10x12 m two storeys premium four bedrooms",
     {"country": "AE", "length": 10, "width": 12, "storeys": 2, "finish": "premium", "bedrooms": 4}),
    ("Price a bungalow in Canada, 9 x 11 m, economy finish, unfurnished",
     {"country": "CA", "length": 9, "width": 11, "storeys": 1, "finish": "economy", "furnished": "none"}),
    ("Estimate a 7x7 m bungalow, premium", {"length": 7, "width": 7, "storeys": 1, "finish": "premium"}),
    ("Estimate a premium bungalow in the Philippines", {"country": "PH", "storeys": 1, "finish": "premium"}),
    ("Small house 5 x 6 m in PH, 2.7 m height, 1 bedroom, 1 T&B, gable roof",
     {"country": "PH", "length": 5, "width": 6, "height": 2.7, "bedrooms": 1, "toilets": 1, "roof_type": "gable"}),
    ("House in Italy 12 x 8 m with septic tank, standard", {"country": "IT", "length": 12, "width": 8, "sewer_available": False, "finish": "standard"}),
    ("2-storey house in the Philippines 8 x 8 m, 3 bedrooms, 2 toilet and baths, standard, fully furnished",
     {"country": "PH", "length": 8, "width": 8, "storeys": 2, "bedrooms": 3, "toilets": 2, "finish": "standard", "furnished": "full"}),
]


def norm(v):
    if isinstance(v, str):
        try:
            return float(v.split()[0])
        except ValueError:
            return v.lower()
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return float(v)
    return v


def score(got: dict, exp: dict) -> tuple[int, int, int]:
    """(correct, expected fields, invented fields = values not in the answer key but not null)"""
    ok = sum(1 for k, v in exp.items() if norm(got.get(k)) == norm(v))
    invented = sum(1 for k, v in got.items() if k not in exp and v not in (None, "", [], {}) and k != "length_unit")
    return ok, len(exp), invented


def part_a(model: str) -> dict:
    llm = OllamaLLM(model=model, timeout=180)
    rows, t_all = [], 0.0
    tot = {"raw_ok": 0, "checked_ok": 0, "final_ok": 0, "fields": 0, "raw_invented": 0, "json_fail": 0}
    for text, exp in EXTRACT:
        t0 = time.time()
        try:
            raw = llm.extract_json(house_flow.EXTRACT_PROMPT, text, house_flow.FACT_SCHEMA)
        except Exception as e:  # noqa: BLE001
            raw, err = {}, str(e)[:120]
            tot["json_fail"] += 1
        else:
            err = ""
        dt = time.time() - t0
        t_all += dt
        checked = house_flow.validate_llm_facts(raw, text)
        final = house_flow.merge(house_flow.extract(text), checked, None)
        r_ok, n, r_inv = score(raw, exp)
        c_ok, _, _ = score(checked, exp)
        f_ok, _, _ = score(final, exp)
        tot["raw_ok"] += r_ok
        tot["checked_ok"] += c_ok
        tot["final_ok"] += f_ok
        tot["fields"] += n
        tot["raw_invented"] += r_inv
        rows.append({"text": text, "seconds": round(dt, 1), "raw": raw, "error": err, "raw_correct": f"{r_ok}/{n}",
                     "after_checks": f"{c_ok}/{n}", "with_fixed_reader": f"{f_ok}/{n}", "raw_invented": r_inv})
    f = tot["fields"]
    return {"model": model, "cases": rows, "seconds_total": round(t_all, 1), "seconds_avg": round(t_all / len(EXTRACT), 1),
            "raw_accuracy_pct": round(tot["raw_ok"] / f * 100, 1), "checked_accuracy_pct": round(tot["checked_ok"] / f * 100, 1),
            "final_accuracy_pct": round(tot["final_ok"] / f * 100, 1), "raw_invented_fields": tot["raw_invented"],
            "json_failures": tot["json_fail"]}


def part_b(model: str) -> dict:
    exp = json.loads((ROOT / "test_cases" / "experience_tests.json").read_text(encoding="utf-8"))
    db = DB(Path(os.environ["ARIA_DATA_DIR"]) / f"live_{model.replace(':', '_')}.db")
    agent = Agent(db, llm_factory=lambda: OllamaLLM(model=model, timeout=180))
    results, notes_ok, notes_total = [], 0, 0
    for level in ("level_1", "level_2"):
        t = exp[level]
        for cc, c in exp["countries"].items():
            msg = t["message"].format(name=c["name"])
            t0 = time.time()
            fails = []
            try:
                a = agent.chat(None, msg)
                b = agent.chat(a["session_id"], t["confirm"])
            except Exception as e:  # noqa: BLE001
                results.append({"id": f"{t['id']}-{cc}", "pass": False, "fails": [f"crash: {e}"]})
                continue
            if [x["type"] for x in a["cards"]] != ["house_assumptions"]:
                fails.append("no assumptions card first")
            if "?" in a["reply"].split("Check the assumptions card")[0]:
                fails.append("asked a question")
            if not b["cards"] or b["cards"][0]["type"] != "house_estimate":
                fails.append("no estimate after confirm")
            r = b["reply"]
            for w in t.get("must_include", []):
                if w.lower() not in r.lower():
                    fails.append(f"missing '{w}'")
            for p in t.get("must_have_phases", []):
                if p not in r:
                    fails.append(f"missing phase '{p}'")
            for w in t.get("must_not", []):
                if w in r:
                    fails.append(f"has '{w}'")
            if c["currency"] not in r or c["tax"] not in r:
                fails.append("currency or tax missing")
            if level == "level_2" and "tairs" not in r:
                fails.append("no stairs")
            notes_total += 1
            if "Engineer's note (AI, no numbers)" in r:
                notes_ok += 1
            results.append({"id": f"{t['id']}-{cc}", "pass": not fails, "fails": fails, "seconds": round(time.time() - t0, 1),
                            "country_read": a["country"],
                            "note": next((ln for ln in r.splitlines() if ln.startswith("Engineer's note")), "")})
    return {"model": model, "scenarios": results, "passed": sum(1 for x in results if x["pass"]), "total": len(results),
            "notes_accepted": notes_ok, "notes_total": notes_total}


def main():
    models = sys.argv[1:] or ["llama3.1", "qwen3.5:4b"]
    out = {"date": time.strftime("%Y-%m-%d %H:%M"), "models": {}}
    for m in models:
        print(f"== {m}: part A (extraction)", flush=True)
        a = part_a(m)
        print(f"   raw {a['raw_accuracy_pct']}%  checked {a['checked_accuracy_pct']}%  with fixed reader {a['final_accuracy_pct']}%  "
              f"invented {a['raw_invented_fields']}  json fail {a['json_failures']}  avg {a['seconds_avg']} s", flush=True)
        print(f"== {m}: part B (experience scenarios)", flush=True)
        b = part_b(m)
        print(f"   {b['passed']}/{b['total']} scenarios pass; AI notes accepted {b['notes_accepted']}/{b['notes_total']}", flush=True)
        for x in b["scenarios"]:
            if not x["pass"]:
                print("   FAIL", x["id"], x["fails"], flush=True)
        out["models"][m] = {"extraction": a, "experience": b}
    p = ROOT / "docs" / "live_experience_check.json"
    p.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("wrote", p)


if __name__ == "__main__":
    main()
