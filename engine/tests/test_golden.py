"""Golden tests: every case in test_cases/golden_tests.json must pass exactly."""
import json
from pathlib import Path

import pytest

from engine.calcs import ARIAError, run_tool

GOLD = json.loads((Path(__file__).resolve().parents[2] / "test_cases" / "golden_tests.json").read_text(encoding="utf-8"))


def _match(actual, expected, path="values"):
    if isinstance(expected, dict):
        assert isinstance(actual, dict), f"{path}: expected object"
        for k, v in expected.items():
            assert k in actual, f"{path}.{k} missing"
            _match(actual[k], v, f"{path}.{k}")
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected), f"{path}: list length"
        for i, (a, e) in enumerate(zip(actual, expected)):
            _match(a, e, f"{path}[{i}]")
    else:
        assert actual == expected, f"{path}: got {actual!r}, expected {expected!r}"


@pytest.mark.parametrize("case", GOLD["calc_tests"], ids=lambda c: c["id"])
def test_golden_calc(case):
    res = run_tool(case["tool"], case["input"])
    if isinstance(case["input"], list):
        _match([r["values"] for r in res["batch"]], case["expected"])
    else:
        _match(res["values"], case["expected"])
        # every result shows formula, inputs, outputs and rounding
        assert res["formula"] and res["inputs"] and res["outputs"] and res["rounding"]


@pytest.mark.parametrize("case", GOLD["error_tests"], ids=lambda c: c["id"])
def test_golden_error(case):
    with pytest.raises(ARIAError) as ei:
        run_tool(case["tool"], case["input"])
    expected = case["expected"].removeprefix("error: ")
    assert str(ei.value).startswith(expected), f"got: {ei.value}"
