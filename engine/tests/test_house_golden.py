"""Golden house tests. These are the truth: if one fails, fix the code, never the expected answer.

GH-01 (PH, given by Ken) is in test_cases/golden_house.json.
GH-02 to GH-12 (all six countries, levels 1 and 2) are in test_cases/golden_house_levels.json, each with an
independent hand calculation (written by scripts/hand_calc_houses.py, which does not use the engine).
"""
import json
from pathlib import Path

import pytest

from engine.house import assumptions, house_estimate

TC = Path(__file__).resolve().parents[2] / "test_cases"
GH01 = json.loads((TC / "golden_house.json").read_text(encoding="utf-8"))
LEVELS = json.loads((TC / "golden_house_levels.json").read_text(encoding="utf-8"))


def _hand_calc():
    import importlib.util
    spec = importlib.util.spec_from_file_location("hand_calc", Path(__file__).resolve().parents[2] / "scripts" / "hand_calc_houses.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.calc


@pytest.fixture(autouse=True)
def _isolated(tmp_env):
    """No lessons, no edited prices, empty library: golden tests use only the shipped data."""
    yield


def test_gh01_exact():
    r = house_estimate(GH01["input"], use_lessons=False)
    v = r["values"]
    for k, e in GH01["expected_quantities"].items():
        assert v[k] == e, f"{k}: got {v[k]!r}, expected {e!r}"
    for k, e in GH01["expected_cost_php"].items():
        if k == "pricing_rule":
            continue
        assert v[k] == e, f"{k}: got {v[k]!r}, expected {e!r}"
    assert r["currency"] == "PHP"


def test_gh01_assumptions_from_short_request():
    """ARIA builds GH-01's inputs from the short request alone (the experience layer)."""
    res = assumptions({"country": "PH", "length": "7 m", "width": "7 m", "height": "3 m", "finish": "premium",
                       "furnished": "full", "bedrooms": 2, "toilets": 1, "roof_type": "gable"}, use_lessons=False)
    a, g = res["assumptions"], GH01["input"]
    assert a["footing"] == {"count": 9, "l": 1.2, "w": 1.2, "t": 0.3}
    assert a["column"] == {"count": 9, "b": 0.3, "h": 0.3, "height": 4.5}
    assert a["tie_beam"] == {"total_length": 42.0, "b": 0.25, "d": 0.3}
    assert a["roof_beam"] == {"total_length": 42.0, "b": 0.25, "d": 0.4}
    assert a["exterior_wall"] == {"perimeter": 28.0, "openings": 11.99}
    assert a["interior_wall"] == {"length": 11.0, "openings": 5.04}
    assert a["openings"]["windows"] == g["openings"]["windows_m2"]
    assert a["lintels"] == g["lintels_m3"] and a["slab_on_grade_t"] == g["slab_on_grade_t_m"]
    assert a["tb_room"] == {"l": 2.0, "w": 2.0, "tile_height": 3.0, "door": 1.68}
    r = house_estimate({"facts": {"country": "PH", "length": "7 m", "width": "7 m", "height": "3 m",
                                  "finish": "premium", "furnished": "full", "bedrooms": 2, "toilets": 1}},
                       use_lessons=False)
    assert r["values"]["construction_total"] == GH01["expected_cost_php"]["construction_total"]


@pytest.mark.parametrize("case", LEVELS["cases"], ids=lambda c: c["id"])
def test_hand_calc_steps_are_true(case):
    """Every written hand-calc step re-computes to the written value (independent small calculator)."""
    calc = _hand_calc()
    from decimal import Decimal
    for s in case["hand_calc"]:
        assert calc(s["expr"]) == Decimal(s["value"]), f"{case['id']} {s['label']}: {s['expr']} != {s['value']}"


@pytest.mark.parametrize("case", LEVELS["cases"], ids=lambda c: c["id"])
def test_every_expected_value_is_a_hand_calc_step(case):
    """The answer key cannot drift from the hand calculation: each expected number is the value of a written step."""
    from decimal import Decimal
    steps = {Decimal(s["value"]) for s in case["hand_calc"]}
    exp = list(case["expected_quantities"].values()) + list(case["expected_lines"].values()) + \
        list(case["expected_labor"].values()) + list(case["expected_cost"].values()) + \
        [case["expected_schedule"]["working_days"], case["expected_schedule"]["calendar_days"]]
    for v in exp:
        assert Decimal(str(v)) in steps, f"{case['id']}: {v} is not a hand-calc step value"


@pytest.mark.parametrize("case", LEVELS["cases"], ids=lambda c: c["id"])
def test_level_golden_exact(case):
    r = house_estimate(case["input"], use_lessons=False)
    v = r["values"]
    for k, e in case["expected_quantities"].items():
        assert v.get(k) == e, f"{case['id']} {k}: got {v.get(k)!r}, expected {e!r}"
    got_lines = {ln["code"]: ln["amount"] for ln in r["boq"]}
    assert got_lines == case["expected_lines"], f"{case['id']} BOQ lines differ"
    got_labor = {ln["code"]: ln["labor_amount"] for ln in r["boq"] if ln.get("labor")}
    assert got_labor == case["expected_labor"], f"{case['id']} labor differs"
    for k, e in case["expected_cost"].items():
        assert v[k] == e, f"{case['id']} {k}: got {v[k]!r}, expected {e!r}"
    assert r["schedule"]["working_days"] == case["expected_schedule"]["working_days"]
    assert r["schedule"]["calendar_days"] == case["expected_schedule"]["calendar_days"]


@pytest.mark.parametrize("case", LEVELS["cases"], ids=lambda c: c["id"])
def test_level_assumptions_match_hand_inputs(case):
    """The engine's typical assumptions from the short facts equal the hand-derived inputs (same estimate)."""
    f = dict(case["facts"])
    r = house_estimate({"facts": f}, use_lessons=False)
    assert r["values"]["construction_total"] == case["expected_cost"]["construction_total"], case["id"]
    assert r["values"]["project_total"] == case["expected_cost"]["project_total"], case["id"]
