"""The experience ladder: every level claimed in engine/playbook/experience.yaml must be proven by passing tests."""
import json
from pathlib import Path

import pytest

from brain.agent import Agent
from brain.llm import MockLLM
from engine.db import DB
from engine.house import house_estimate
from engine.house import playbook as pbm

TC = Path(__file__).resolve().parents[2] / "test_cases"
GH01 = json.loads((TC / "golden_house.json").read_text(encoding="utf-8"))
LEVELS = {c["id"]: c for c in json.loads((TC / "golden_house_levels.json").read_text(encoding="utf-8"))["cases"]}
EXP = json.loads((TC / "experience_tests.json").read_text(encoding="utf-8"))
CLAIMS = pbm.experience()["countries"]


def _golden_ok(gid, cc, level):
    if gid == "GH-01":
        assert cc == "PH" and level == 1
        r = house_estimate(GH01["input"], use_lessons=False, run_code_checks=False)
        return r["values"]["construction_total"] == GH01["expected_cost_php"]["construction_total"]
    case = LEVELS[gid]
    assert case["country"] == cc and case["level"] == level, gid
    r = house_estimate(case["input"], use_lessons=False, run_code_checks=False)
    return r["values"]["construction_total"] == case["expected_cost"]["construction_total"]


def _experience_ok(eid, cc, level, tmp_env):
    t = EXP["level_1" if level == 1 else "level_2"]
    assert eid == f"{t['id']}-{cc}"
    agent = Agent(DB(tmp_env / "data" / "x.db"), llm_factory=lambda: MockLLM(lambda *a: None))
    a = agent.chat(None, t["message"].format(name=EXP["countries"][cc]["name"]))
    b = agent.chat(a["session_id"], t["confirm"])
    return (a["cards"][0]["type"] == "house_assumptions" and b["cards"][0]["type"] == "house_estimate"
            and b["cards"][0]["result"]["country"] == cc and b["cards"][0]["result"]["assumptions"]["storeys"] == level)


@pytest.mark.parametrize("cc", pbm.SUPPORTED)
def test_claimed_levels_are_proven(tmp_env, cc):
    claim = CLAIMS[cc]
    assert 0 <= claim["level"] <= 2, "levels 3-6 have no estimator yet"
    for level in range(1, claim["level"] + 1):
        proof = claim["proof"][level]
        golden = [p for p in proof if p.startswith("GH-")]
        exp = [p for p in proof if p.startswith("EXP-")]
        assert golden and exp, (cc, level)
        for g in golden:
            assert _golden_ok(g, cc, level), (cc, g)
        for e in exp:
            assert _experience_ok(e, cc, level, tmp_env), (cc, e)


def test_ladder_has_six_levels_and_gate_is_in_order():
    lv = pbm.common()["levels"]
    assert [x["level"] for x in lv] == [1, 2, 3, 4, 5, 6]
    for cc in pbm.SUPPORTED:
        assert set(CLAIMS[cc]["proof"]) == set(range(1, CLAIMS[cc]["level"] + 1))
