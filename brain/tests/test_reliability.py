"""Brain reliability (v1.0.1): every tool call is checked; a missed step is retried up to 2 times
with a corrected prompt; if it still fails ARIA shows a clear message and no unchecked numbers."""
import json

import pytest

from brain.agent import MAX_RETRIES, Agent
from brain.llm import MockLLM, Reply
from brain.tools import BRAIN_TOOLS
from brain.validate import check, check_call
from engine.db import DB

SLAB = "Compute concrete for a 6 x 4 m slab, 150 mm thick, add 5% waste."
GOOD = {"element": "slab", "length": "6 m", "width": "4 m", "thickness": "150 mm", "waste_pct": 5}


def call(name, inp):
    return Reply(text="", tool_calls=[{"id": "c1", "name": name, "input": inp}])


def explain(history):
    last_tool = [m for m in history if m["role"] == "tool"][-1]
    r = json.loads(last_tool["results"][0]["content"])
    return Reply(text="Result: " + "; ".join(f"{o['name']} = {o['value']} {o['unit']}" for o in r["outputs"]))


class Script:
    """Plays replies in order; each item is a Reply or a function(history) -> Reply. The last one repeats."""

    def __init__(self, steps):
        self.steps, self.i = steps, 0

    def __call__(self, system, history, tools):
        step = self.steps[min(self.i, len(self.steps) - 1)]
        self.i += 1
        return step(history) if callable(step) else step


def agent(tmp_env, steps):
    mock = MockLLM(Script(steps))
    a = Agent(DB(tmp_env / "data" / "t.db"), llm_factory=lambda: mock)
    a.mock = mock
    return a


# ------------------------------------------------------------------ validation of every tool call
def test_validator():
    tools = dict(BRAIN_TOOLS)
    assert check_call(tools, "concrete_volume", GOOD) == []
    assert check_call(tools, "concrete_volume", {"element": "slab", "length_m": 6, "width_m": 4, "thickness_mm": 150}) == []
    assert "missing 'element'" in check_call(tools, "concrete_volume", {"length": "6 m"})[0]
    assert "must be one of" in check_call(tools, "concrete_volume", {**GOOD, "element": "roof"})[0]
    assert "unknown name 'lenght'" in check_call(tools, "concrete_volume", {**GOOD, "lenght": "6 m"})[0]
    assert "should be integer" in check_call(tools, "concrete_volume", {**GOOD, "qty": [2]})[0]
    assert "no tool named" in check_call(tools, "volume_tool", {})[0]
    assert "must be an object" in check_call(tools, "concrete_volume", "x")[0]
    bad_bar = check_call(tools, "rebar_weight", {"bars": [{"diameter": "12 mm", "count": 1, "length": "6 m", "lap": 1}]})
    assert "unknown name 'lap' in bars[0]" in bad_bar[0]
    assert check({"type": "number"}, "6") == []  # numbers as text are allowed (the engine checks them)
    assert check({"type": "boolean"}, "yes") == ["input should be boolean, got str"]


def test_invalid_call_is_not_run_and_is_corrected(tmp_env):
    a = agent(tmp_env, [call("concrete_volume", {**GOOD, "lenght": "6 m"}),  # typo -> not run
                        call("concrete_volume", GOOD), explain])
    out = a.chat(None, SLAB)
    calcs = [c for c in out["cards"] if c["type"] == "calc"]
    assert len(calcs) == 1 and calcs[0]["result"]["values"]["volume_with_waste_m3"] == 3.78
    tool_msgs = [m for m in a.sessions[out["session_id"]].history if m["role"] == "tool"]
    assert "invalid tool call (not run)" in tool_msgs[0]["results"][0]["content"]
    assert out["check"] == "ok"


def test_invalid_calls_three_times_gives_clear_message(tmp_env):
    a = agent(tmp_env, [call("concrete_volume", {"element": "roof"})])
    out = a.chat(None, SLAB)
    assert out["check"] == "failed"
    assert out["reply"].startswith("ARIA could not finish this request")
    assert not [c for c in out["cards"] if c["type"] == "calc"]


def test_missed_tool_is_retried_then_succeeds(tmp_env):
    a = agent(tmp_env, [Reply(text="The slab needs about 3.8 m3 of concrete."),  # no tool: missed step
                        call("concrete_volume", GOOD), explain])
    out = a.chat(None, SLAB)
    assert out["retries"] == 1 and out["check"] == "ok"
    assert [c["result"]["values"]["volume_with_waste_m3"] for c in out["cards"] if c["type"] == "calc"] == [3.78]
    hist = a.sessions[out["session_id"]].history
    corr = [m for m in hist if m.get("internal")]
    assert len(corr) == 1 and "without using a calculation tool" in corr[0]["text"]
    assert "3.8" not in out["reply"]
    assert any("correct its answer 1 time" in w for w in out["warnings"])


def test_missed_tool_every_time_gives_clear_message(tmp_env):
    a = agent(tmp_env, [Reply(text="About 3.8 m3.")])
    out = a.chat(None, SLAB)
    assert len(a.mock.calls) == MAX_RETRIES + 1  # first try + 2 retries
    assert out["check"] == "failed" and out["retries"] == MAX_RETRIES
    assert out["reply"].startswith("ARIA could not get a checked answer")
    assert "3.8" not in out["reply"]  # the unchecked number is never shown


def test_question_back_is_not_a_missed_step(tmp_env):
    a = agent(tmp_env, [Reply(text="What is the slab thickness, and in which unit?")])
    out = a.chat(None, "Compute concrete for a 6 x 4 m slab")
    assert out["retries"] == 0 and out["check"] == "ok" and "thickness" in out["reply"]


def test_unverified_numbers_retried_then_clean(tmp_env):
    a = agent(tmp_env, [call("concrete_volume", GOOD),
                        Reply(text="Volume is 3.780 m3, about 31 bags of cement."),  # 31 is invented
                        explain])
    out = a.chat(None, SLAB)
    assert out["retries"] == 1 and out["unverified_numbers"] == [] and out["check"] == "ok"
    corr = [m for m in a.sessions[out["session_id"]].history if m.get("internal")]
    assert "31" in corr[0]["text"]


def test_unverified_numbers_still_there_gets_clear_warning(tmp_env):
    def liar(history):
        last = history[-1]
        if last["role"] == "tool" or last.get("internal"):
            return Reply(text="Volume is 3.780 m3, about 31 bags of cement.")
        return call("concrete_volume", GOOD)
    a = agent(tmp_env, [liar])
    out = a.chat(None, SLAB)
    assert out["retries"] == MAX_RETRIES and out["check"] == "warning"
    assert out["reply"].startswith("⚠ Some numbers in this answer could not be checked")
    assert out["unverified_numbers"] == ["31"]


def test_invented_clause_retried(tmp_env):
    a = agent(tmp_env, [Reply(text="Per Section 4.2 the slab is fine."), Reply(text="I cannot cite a section here.")])
    out = a.chat(None, "hello there", country="PH")
    assert out["retries"] == 1 and "Section 4.2" not in out["reply"]


def test_code_questions_are_not_forced_to_use_calc_tools(tmp_env, kb_docs):
    a = agent(tmp_env, [lambda h: Reply(text="See " + json.loads(h[-1]["results"][0]["content"])["hits"][0]["citation"])])
    out = a.chat(None, "What does the code say about minimum road right-of-way?", country="PH")
    assert out["retries"] == 0 and "PD957 test" in out["reply"]


def test_lists_as_text_pass_validation(tmp_env):
    steps = [call("earthworks_average_end_area", {"stations": "[0, 20, 40, 60]", "station_unit": "m",
                                                  "cut_areas": "[12.5, 15, 9.5, 0]", "fill_areas": "[0, 2, 4, 6.5]",
                                                  "area_unit": "m2"}), explain]
    out = agent(tmp_env, steps).chat(None, "Earthworks: stations 0, 20, 40, 60 m; cut 12.5, 15, 9.5, 0 m2; fill 0, 2, 4, 6.5 m2")
    assert [c["result"]["values"]["cut_volume_m3"] for c in out["cards"] if c["type"] == "calc"] == [615.0]


@pytest.mark.parametrize("text,expected", [
    (SLAB, True), ("Convert 120 m3 to yd3", True), ("slab 6 x 4 m 150 mm", True),
    ("hello", False), ("What is the minimum road right-of-way?", False),
])
def test_is_calc_request(text, expected):
    from brain.guard import is_calc_request
    assert is_calc_request(text) is expected


def test_engine_rejection_is_not_a_missed_step(tmp_env):
    bad = {**GOOD, "length": "0 m"}
    steps = [call("concrete_volume", bad),
             lambda h: Reply(text="The engine said: " + [m for m in h if m["role"] == "tool"][-1]["results"][0]["content"])]
    out = agent(tmp_env, steps).chat(None, SLAB)
    assert out["retries"] == 0 and "greater than zero" in out["reply"] and out["check"] == "ok"


@pytest.mark.parametrize("text,tool", [
    ("Curb and gutter on both sides of a 100 m road.", "curb_and_gutter"),
    ("Formwork for a 6 x 4 m slab, 150 mm thick", "formwork_area"),
    ("Rebar weight: 50 bars of 12 mm x 6 m", "rebar_weight"),
    ("Trench 50 m long with a 600 mm pipe", "trench"),
    ("Prismoidal volume, length 40 m", "earthworks_prismoidal"),
    ("Earthworks: stations 0, 20 m; cut 12.5, 15 m2", "earthworks_average_end_area"),
    ("Concrete road pavement 100 m long, 6 m wide", "pavement"),
    ("Convert 120 m3 to cubic yards.", "unit_convert"),
    ("Compute concrete for a 6 x 4 m slab", "concrete_volume"),
])
def test_retry_prompt_names_the_tool(tmp_env, text, tool):
    from brain.guard import suggest_tool
    assert suggest_tool(text)[0] == tool
    a = agent(tmp_env, [Reply(text="It is about 200.")])
    out = a.chat(None, text)
    corr = [m for m in a.sessions[out["session_id"]].history if m.get("internal")]
    assert f"Call the tool '{tool}'" in corr[0]["text"]


def test_number_plus_question_is_a_missed_step(tmp_env):
    a = agent(tmp_env, [Reply(text="It is about 3.8 m3. Anything else?"), call("concrete_volume", GOOD), explain])
    out = a.chat(None, SLAB)
    assert out["retries"] == 1 and "3.8 m3" not in out["reply"]


def test_checked_args_are_the_args_that_run(tmp_env, monkeypatch):
    from brain import agent as agent_mod
    seen = {}
    real = agent_mod.call_tool

    def spy(ctx, name, args):
        seen["args"] = args
        return real(ctx, name, args)
    monkeypatch.setattr(agent_mod, "call_tool", spy)
    steps = [call("earthworks_average_end_area", {"stations": "[0, 20]", "station_unit": "m",
                                                  "cut_areas": "[1, 1]", "area_unit": "m2"}), explain]
    agent(tmp_env, steps).chat(None, "Earthworks: stations 0, 20 m; cut 1, 1 m2")
    assert seen["args"]["stations"] == [0, 20]  # the coerced (checked) list, not the raw text
