"""A deterministic test brain for end-to-end tests (ARIA_TEST_BRAIN=scripted).

It routes a few known sentences to tools and explains results using only tool output.
It is never used unless that environment variable is set.
"""
from __future__ import annotations

import json
import re

from .llm import MockLLM, Reply


def _call(name, inp):
    return Reply(text="", tool_calls=[{"id": f"t_{name}", "name": name, "input": inp}])


def _nums(text):
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]


def scripted(system, history, tools):
    m = history[-1]
    if m["role"] == "user":
        t = m["text"].lower()
        if "slab" in t and "convert" not in t:
            n = _nums(t)
            if "ft" in t or "feet" in t:
                return _call("concrete_volume", {"element": "slab", "length": f"{n[0]} ft", "width": f"{n[1]} ft",
                                                 "thickness": f"{n[2]} in", "waste_pct": n[3] if len(n) > 3 else 0})
            return _call("concrete_volume", {"element": "slab", "length": f"{n[0]} m", "width": f"{n[1]} m",
                                             "thickness": f"{n[2]} mm", "waste_pct": n[3] if len(n) > 3 else 0})
        if "convert" in t and ("cubic yard" in t or "yd3" in t):
            for h in reversed(history):
                if h["role"] == "tool":
                    for r in h["results"]:
                        if r["name"] == "concrete_volume" and not r["is_error"]:
                            v = json.loads(r["content"])["values"].get("volume_with_waste_m3")
                            if v is not None:
                                return _call("unit_convert", {"value": v, "from": "m3", "to": "yd3"})
            return Reply(text="Which value should I convert? Please run a calculation first.")
        if "rebar" in t:
            return _call("rebar_weight", {"bars": [{"diameter": "12 mm", "count": 50, "length": "6 m"},
                                                   {"diameter": "16 mm", "count": 30, "length": "6 m"}]})
        if "estimate" in t:
            n = _nums(t)
            args = {"contingency_pct": n[0] if n else 10}
            if len(n) > 1:
                args["tax_pct"] = n[1]
            return _call("make_estimate", args)
        return Reply(text="I am the test brain. Try: 'Compute concrete for a 6 x 4 m slab, 150 mm thick, add 5% waste.'")
    last = m["results"][-1]
    if last["is_error"]:
        return Reply(text=f"The engine said: {last['content']}")
    r = json.loads(last["content"])
    if last["name"] == "make_estimate":
        return _call("export_excel", {})
    if last["name"] == "export_excel":
        return Reply(text="The estimate is done and the Excel report is saved.")
    if last["name"] == "search_code_library":
        if not r["found"]:
            return Reply(text="General engineering knowledge (unverified): please check the local rules.")
        h = r["hits"][0]
        return Reply(text=f"From {h['document']}, {h['section']} (page {h['page']}).")
    outs = "; ".join(f"{o['name']} = {o['value']} {o['unit']}".strip() for o in r.get("outputs", []))
    return Reply(text=f"Formula: {r.get('formula', '')}\nResult: {outs}")


def test_brain() -> MockLLM:
    b = MockLLM(scripted)
    b.name = "Test brain (scripted)"
    return b
