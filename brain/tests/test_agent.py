"""Mocked-LLM tests for tool routing, including behavior tests BT-01..BT-06 from the golden file."""
import json
from pathlib import Path

import pytest
from openpyxl import load_workbook

from brain import guard
from brain.agent import Agent
from brain.llm import ClaudeLLM, LLMError, MockLLM, OllamaLLM, Reply
from engine.db import DB

GOLD = json.loads((Path(__file__).resolve().parents[2] / "test_cases" / "golden_tests.json").read_text(encoding="utf-8"))
BT = {b["id"]: b for b in GOLD["behavior_tests"]}



def last(history):
    return history[-1]


def tool_result(history, name=None):
    for m in reversed(history):
        if m["role"] == "tool":
            for r in m["results"]:
                if name is None or r["name"] == name:
                    return json.loads(r["content"]) if not r["is_error"] else {"error": r["content"]}
    return None


def call(name, inp):
    return Reply(text="", tool_calls=[{"id": f"c_{name}", "name": name, "input": inp}])


class Scripted:
    """A deterministic 'LLM' that routes by keywords, then explains using only tool results."""

    def __call__(self, system, history, tools):
        m = last(history)
        if m["role"] == "user":
            t = m["text"].lower()
            if "slab" in t and "convert" not in t:
                return call("concrete_volume", {"element": "slab", "length": "6 m", "width": "4 m",
                                                "thickness": "150 mm", "waste_pct": 5})
            if "convert" in t and "cubic yard" in t:
                prev = None
                for h in reversed(history):
                    if h["role"] == "tool":
                        for r in h["results"]:
                            if r["name"] == "concrete_volume":
                                prev = json.loads(r["content"])["values"]["volume_with_waste_m3"]
                                break
                    if prev:
                        break
                return call("unit_convert", {"value": prev, "from": "m3", "to": "yd3"})
            if "estimate" in t:
                return call("make_estimate", {"contingency_pct": 10, "tax_pct": 12, "tax_name": "VAT"})
            return Reply(text="Please give the dimensions with units.")
        # after a tool result: explain using the numbers from the tool, or chain the next tool
        name = m["results"][-1]["name"]
        r = json.loads(m["results"][-1]["content"]) if not m["results"][-1]["is_error"] else None
        if name == "make_estimate":
            return call("export_excel", {"title": "BT-05"})
        if name == "export_excel":
            return Reply(text=f"Estimate done and exported to Excel: {r['file']}")
        if name == "search_code_library":
            if not r["found"]:
                return Reply(text="General engineering knowledge (unverified): check the local subdivision rules.")
            h = r["hits"][0]
            return Reply(text=f"According to {h['document']}, {h['section']} (page {h['page']}): {h['text'].splitlines()[1]}")
        if r is None:
            return Reply(text="The engine rejected the input.")
        outs = "; ".join(f"{o['name']} = {o['value']} {o['unit']}" for o in r["outputs"])
        return Reply(text=f"Formula: {r['formula']}. Inputs: " +
                     ", ".join(f"{i['name']} {i['value']} {i['unit']}" for i in r["inputs"]) + f". Result: {outs}.")


@pytest.fixture
def agent(tmp_env):
    db = DB(tmp_env / "data" / "t.db")
    mock = MockLLM(Scripted())
    a = Agent(db, llm_factory=lambda: mock)
    a.mock = mock
    return a


# ------------------------------------------------------------------ BT-01
def test_bt01_concrete_from_engine(agent):
    out = agent.chat(None, BT["BT-01"]["user"])
    assert out["cards"][0]["type"] == "calc"
    res = out["cards"][0]["result"]
    assert res["tool"] == "concrete_volume" and res["values"]["volume_with_waste_m3"] == 3.78
    assert "3.78" in out["reply"] and "Formula" in out["reply"] and "thickness" in out["reply"]
    assert out["unverified_numbers"] == []
    assert agent.mock.calls[0]["tools"] and "concrete_volume" in agent.mock.calls[0]["tools"]
    assert "You never do math" in agent.mock.calls[0]["system"]


# ------------------------------------------------------------------ BT-02
def test_bt02_asks_country(agent):
    out = agent.chat(None, BT["BT-02"]["user"])
    assert out["asks_country"] and "Which country" in out["reply"]
    assert agent.mock.calls == []  # answered by rule, no LLM call, no invented answer


def test_bt02_follow_up_country_answers(agent, kb_docs):
    out = agent.chat(None, BT["BT-02"]["user"])
    out2 = agent.chat(out["session_id"], "PH")
    assert out2["country"] == "PH"
    assert out2["reply"].startswith("Country set to PH.")
    assert any(c["type"] == "citations" and c["search"]["found"] for c in out2["cards"])


# ------------------------------------------------------------------ BT-03
def test_bt03_cites_ph_library(agent, kb_docs):
    out = agent.chat(None, "What does the code say about minimum road right-of-way?", country="PH")
    cit = [c for c in out["cards"] if c["type"] == "citations"][0]["search"]
    assert cit["found"] and cit["hits"][0]["section"].startswith("SECTION 5")
    assert "PD957 test" in out["reply"] and "SECTION 5" in out["reply"]
    assert out["unverified_numbers"] == []


def test_bt03_not_in_library(agent, tmp_env):
    out = agent.chat(None, "What does the code say about minimum road right-of-way?", country="PH")
    assert out["reply"].startswith("Not in my library for PH.")
    assert "General engineering knowledge (unverified)" in out["reply"]


# ------------------------------------------------------------------ BT-04
def test_bt04_convert_previous_result(agent):
    s = agent.chat(None, BT["BT-01"]["user"])["session_id"]
    out = agent.chat(s, BT["BT-04"]["user"])
    res = out["cards"][0]["result"]
    assert res["tool"] == "unit_convert" and res["values"]["value"] == 4.944
    assert "4.944" in out["reply"]


# ------------------------------------------------------------------ BT-05
def test_bt05_estimate_and_excel(agent):
    s = agent.chat(None, BT["BT-01"]["user"], country="PH")["session_id"]
    out = agent.chat(s, BT["BT-05"]["user"])
    est = [c for c in out["cards"] if c["type"] == "calc"][0]["result"]
    assert est["tool"] == "cost_estimate"
    v = est["values"]
    assert v["contingency_pct"] == 10 and v["tax_pct"] == 12 and v["currency"] == "PHP"
    assert v["lines"][0]["amount"] == 24570.0  # 3.780 m3 × 6500
    f = [c for c in out["cards"] if c["type"] == "file"][0]
    wb = load_workbook(f["path"])
    assert wb.sheetnames == ["Summary", "Inputs", "Calculations", "Estimate", "Notes & Disclaimer"]


def test_estimate_without_country_is_rejected(agent):
    s = agent.chat(None, BT["BT-01"]["user"])["session_id"]
    out = agent.chat(s, BT["BT-05"]["user"])
    assert any(c["type"] == "error" and "no country" in c["message"] for c in out["cards"])


def test_us_project_imperial_estimate(agent):
    """US with imperial units: concrete in yd3, priced per yd3 (no conversion needed)."""
    s = agent.chat(None, BT["BT-01"]["user"], country="US", units="imperial")["session_id"]
    res = agent.sessions[s].results[0]
    assert res["units"] == "imperial" and "volume_with_waste_yd3" in res["values"]
    out = agent.chat(s, BT["BT-05"]["user"])
    est = [c for c in out["cards"] if c["type"] == "calc"][0]["result"]
    assert est["values"]["lines"][0]["unit"] == "yd3" and est["values"]["lines"][0]["conversion"] == ""


def test_us_metric_quantities_converted_to_price_unit(agent):
    s = agent.chat(None, BT["BT-01"]["user"], country="US", units="metric")["session_id"]
    out = agent.chat(s, BT["BT-05"]["user"])
    ln = [c for c in out["cards"] if c["type"] == "calc"][0]["result"]["values"]["lines"][0]
    assert ln["unit"] == "yd3" and ln["qty"] == 4.944 and "m³" in ln["conversion"]


# ------------------------------------------------------------------ BT-06
def test_bt06_italian_citation(agent, kb_docs):
    out = agent.chat(None, BT["BT-06"]["user"].split(") ", 1)[1], country="IT")
    cit = [c for c in out["cards"] if c["type"] == "citations"][0]["search"]
    assert cit["found"] and cit["hits"][0]["section"].startswith("4.1.6.1.3")
    assert "4.1.6.1.3" in out["reply"]


def test_bt06_not_indexed(agent, tmp_env):
    out = agent.chat(None, "Cite the NTC 2018 section on concrete cover.", country="IT")
    assert out["reply"].startswith("Not in my library for IT.")


# ------------------------------------------------------------------ guards
def test_invented_numbers_are_flagged(tmp_env):
    def liar(system, history, tools):
        if history[-1]["role"] == "user":
            return call("concrete_volume", {"element": "slab", "length": "6 m", "width": "4 m", "thickness": "150 mm"})
        return Reply(text="Volume is 3.6 m3, so you need about 412.5 bags of cement.")
    a = Agent(DB(tmp_env / "data" / "t.db"), llm_factory=lambda: MockLLM(liar))
    out = a.chat(None, "slab 6 x 4 m 150 mm")
    assert out["unverified_numbers"] == ["412.5"]
    assert any("unverified" in w for w in out["warnings"])


def test_tool_errors_go_back_to_llm(agent):
    def bad(system, history, tools):
        if history[-1]["role"] == "user":
            return call("concrete_volume", {"element": "slab", "length": "-6 m", "width": "4 m", "thickness": "150 mm"})
        r = history[-1]["results"][0]
        assert r["is_error"] and "greater than zero" in r["content"]
        return Reply(text="The length must be greater than zero.")
    a = Agent(agent.db, llm_factory=lambda: MockLLM(bad))
    out = a.chat(None, "slab")
    assert out["cards"][0]["type"] == "error"


def test_unknown_tool_and_step_limit(agent):
    a = Agent(agent.db, llm_factory=lambda: MockLLM(lambda s, h, t: call("nope", {})))
    out = a.chat(None, "loop forever")
    assert out["reply"].startswith("ARIA could not finish this request") and out["check"] == "failed"
    assert "no tool named 'nope'" in out["reply"]


def test_fallback_to_next_brain(agent, monkeypatch):
    def broken(system, history, tools):
        raise LLMError("network", "offline")
    first, second = MockLLM(broken), MockLLM(lambda s, h, t: Reply(text="Hello from the second brain."))
    first.name, second.name = "Claude (test)", "Ollama (test)"
    a = Agent(agent.db)
    monkeypatch.setattr(a, "brains", lambda: ([first, second], None))
    out = a.chat(None, "hello")
    assert out["brain"] == "Ollama (test)" and out["reply"] == "Hello from the second brain."
    assert any("Claude (test) failed" in w for w in out["warnings"])
    monkeypatch.setattr(a, "brains", lambda: ([first], None))
    out = a.chat(None, "hello")
    assert out["brain"] == "none" and "No other brain" in out["reply"]


def test_no_brain_message(agent, monkeypatch, kb_docs):
    a = Agent(agent.db)
    monkeypatch.setattr(a, "brains", lambda: ([], OllamaLLM(model="llama3.1")))
    out = a.chat(None, "hello")
    assert out["brain"] == "none" and "No AI brain is available" in out["reply"] and "llama3.1" in out["reply"]
    # code questions still answer from the library without a brain
    out = a.chat(None, "What is the minimum road right-of-way?", country="PH")
    assert "SECTION 5" in out["reply"]
    out = a.chat(None, "What is the minimum road right-of-way?", country="AU")
    assert out["reply"] == "Not in my library for AU."


def test_empty_message_and_sessions(agent):
    assert "Please type" in agent.chat(None, "  ")["reply"]
    s = agent.session(None, country="ca", units="imperial")
    assert (s.country, s.units) == ("CA", "imperial")
    assert agent.session(s.id, country="").country == ""
    with pytest.raises(ValueError):
        agent.session(s.id, units="cubits")


def test_status(agent, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9")  # nothing listens here
    st = agent.status()
    assert st["active"] == "none" and st["claude"]["key_present"] is False
    assert st["ollama"]["reachable"] is False


# ------------------------------------------------------------------ guard unit tests
@pytest.mark.parametrize("text,expected", [
    ("What is the minimum road right-of-way for a subdivision?", True),
    ("Cite the NTC 2018 section on concrete cover.", True),
    ("What does the code say about setbacks?", True),
    ("Compute concrete for a 6 x 4 m slab, 150 mm thick", False),
    ("Make an estimate with 10% contingency and 12% VAT", False),
    ("hello", False),
])
def test_is_code_question(text, expected):
    assert guard.is_code_question(text) is expected


@pytest.mark.parametrize("text,code", [
    ("right-of-way in the Philippines", "PH"), ("Dubai building code", "AE"), ("NTC 2018 copriferro", "IT"),
    ("OSHA trench rules", "US"), ("What about the US?", "US"), ("tell us about roads", None),
    ("Philippines or Canada?", None),
])
def test_detect_country(text, code):
    assert guard.detect_country(text) == code


def test_only_country():
    assert guard.only_country("PH") == "PH" and guard.only_country("for Italy.") == "IT"
    assert guard.only_country("PH road rules") is None


def test_unverified_numbers():
    f, s = guard.allowed_numbers("6 x 4 m slab", {"v": 3.78, "sec": "4.1.6.1.3"})
    assert guard.unverified_numbers("V = 3.780 m3 for the 6 x 4 slab; see 4.1.6.1.3", f, s) == []
    assert guard.unverified_numbers("about 99.9 m3 and 4.1.9", f, s) == ["99.9", "4.1.9"]
    assert guard.unverified_numbers("1,234.5 and 1,234.5", {1234.5}, set()) == []


# ------------------------------------------------------------------ provider adapters (no network)
def test_claude_message_conversion_and_no_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    c = ClaudeLLM(api_key="")
    assert not c.available()
    with pytest.raises(LLMError) as e:
        c.chat("sys", [], {})
    assert e.value.kind == "no_key"
    hist = [{"role": "user", "text": "hi"},
            {"role": "assistant", "text": "x", "tool_calls": [{"id": "1", "name": "t", "input": {"a": 1}}]},
            {"role": "tool", "results": [{"id": "1", "name": "t", "content": "ok", "is_error": False}]},
            {"role": "assistant", "text": "", "tool_calls": []},
            {"role": "assistant", "raw": [{"type": "text", "text": "raw"}], "raw_kind": "claude", "text": "raw"}]
    msgs = ClaudeLLM._messages(hist)
    assert msgs[1]["content"][1] == {"type": "tool_use", "id": "1", "name": "t", "input": {"a": 1}}
    assert msgs[2]["content"][0]["type"] == "tool_result" and msgs[2]["role"] == "user"
    assert msgs[3]["content"][0]["text"] == "(no text)"
    assert msgs[4]["content"] == [{"type": "text", "text": "raw"}]


class _FakeBlock:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def model_dump(self, exclude_none=True):
        return dict(self.__dict__)


def test_claude_chat_with_fake_client(monkeypatch):
    import anthropic

    class FakeMsgs:
        def __init__(self, fail=None, stop="tool_use"):
            self.fail, self.stop, self.kw = fail, stop, None

        def create(self, **kw):
            self.kw = kw
            if self.fail:
                raise self.fail
            return _FakeBlock(stop_reason=self.stop, content=[
                _FakeBlock(type="text", text="ok"), _FakeBlock(type="tool_use", id="t1", name="unit_convert", input={"value": 1})])

    holder = {}

    class FakeClient:
        def __init__(self, **kw):
            self.messages = holder["m"]
            self.beta = _FakeBlock(messages=holder.get("b", holder["m"]))

    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    holder["m"] = FakeMsgs()
    c = ClaudeLLM(api_key="k", model="claude-sonnet-5-5")
    r = c.chat("sys", [{"role": "user", "text": "hi"}], {"unit_convert": {"description": "d", "schema": {"type": "object"}}})
    assert r.text == "ok" and r.tool_calls[0]["name"] == "unit_convert"
    assert holder["m"].kw["model"] == "claude-sonnet-5-5" and holder["m"].kw["fallbacks"] == "default"
    assert holder["m"].kw["tools"][0]["input_schema"] == {"type": "object"}
    holder["m"] = FakeMsgs(stop="refusal")
    with pytest.raises(LLMError) as e:
        c.chat("s", [], {})
    assert e.value.kind == "refusal"
    import httpx
    req = httpx.Request("POST", "https://api.anthropic.com")
    for exc, kind in ((anthropic.APIConnectionError(request=req), "network"),
                      (anthropic.AuthenticationError("bad", response=httpx.Response(401, request=req), body=None), "auth"),
                      (anthropic.RateLimitError("slow", response=httpx.Response(429, request=req), body=None), "network"),
                      (anthropic.InternalServerError("x", response=httpx.Response(500, request=req), body=None), "other")):
        holder["m"] = FakeMsgs(fail=exc)
        with pytest.raises(LLMError) as e:
            c.chat("s", [], {})
        assert e.value.kind == kind
    # a 400 on the beta call retries once without fallbacks
    holder["b"] = FakeMsgs(fail=anthropic.BadRequestError("no", response=httpx.Response(400, request=req), body=None))
    holder["m"] = FakeMsgs()
    c2 = ClaudeLLM(api_key="k")
    assert c2.chat("s", [], {}).text == "ok" and c2.use_fallbacks is False


def test_ollama_adapter(monkeypatch):
    import httpx
    o = OllamaLLM(url="http://x:1", model="llama3.1")
    msgs = o._messages("sys", [{"role": "user", "text": "hi"},
                               {"role": "assistant", "text": "", "tool_calls": [{"id": "1", "name": "t", "input": {"a": 1}}]},
                               {"role": "tool", "results": [{"id": "1", "name": "t", "content": "ok"}]}])
    assert msgs[0]["role"] == "system" and msgs[2]["tool_calls"][0]["function"]["name"] == "t"
    assert msgs[3] == {"role": "tool", "content": "ok", "tool_name": "t"}

    class Resp:
        def __init__(self, code, data):
            self.status_code, self._d, self.text = code, data, json.dumps(data)

        def json(self):
            return self._d

        def raise_for_status(self):
            if self.status_code != 200:
                raise httpx.HTTPStatusError("x", request=None, response=None)

    monkeypatch.setattr(httpx, "post", lambda *a, **k: Resp(200, {"message": {"content": "", "tool_calls": [
        {"function": {"name": "unit_convert", "arguments": {"value": 1}}},
        {"function": {"name": "t2", "arguments": "{\"a\": 2}"}}, {"function": {"name": "t3", "arguments": "bad"}}]}}))
    r = o.chat("s", [], {"unit_convert": {"description": "d", "schema": {}}})
    assert [c["input"] for c in r.tool_calls] == [{"value": 1}, {"a": 2}, {}]
    monkeypatch.setattr(httpx, "post", lambda *a, **k: Resp(500, {"e": 1}))
    with pytest.raises(LLMError):
        o.chat("s", [], {})

    def boom(*a, **k):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(httpx, "post", boom)
    with pytest.raises(LLMError) as e:
        o.chat("s", [], {})
    assert e.value.kind == "network"
    monkeypatch.setattr(httpx, "get", lambda *a, **k: Resp(200, {"models": [{"name": "llama3.1:latest"}]}))
    assert o.status()["model_installed"] and o.available()
    monkeypatch.setattr(httpx, "get", lambda *a, **k: Resp(200, {"models": [{"name": "qwen"}]}))
    assert not o.available()


# ------------------------------------------------------------------ all 9 tools through chat (golden values)
NINE = {g["tool"]: g for g in GOLD["calc_tests"] if g["id"] in
        ("GT-01", "GT-04", "GT-05", "GT-06", "GT-07", "GT-08", "GT-09", "GT-10", "GT-13")}
NINE_UNIT = {"tool": "unit_convert", "input": {"value": 120, "from": "m3", "to": "yd3"}, "expected": {"value": 156.954}}


@pytest.mark.parametrize("case", list(NINE.values()) + [NINE_UNIT], ids=lambda c: c["tool"])
def test_every_tool_through_chat(tmp_env, case):
    def llm(system, history, tools):
        if history[-1]["role"] == "user":
            return call(case["tool"], case["input"])
        r = json.loads(history[-1]["results"][0]["content"])
        return Reply(text="Result: " + "; ".join(f"{o['name']} = {o['value']} {o['unit']}" for o in r["outputs"]))
    a = Agent(DB(tmp_env / "data" / "t.db"), llm_factory=lambda: MockLLM(llm))
    out = a.chat(None, f"please run {case['tool']}", country="PH")
    res = [c["result"] for c in out["cards"] if c["type"] == "calc"][0]
    assert res["tool"] == case["tool"]
    for k, v in case["expected"].items():
        if not isinstance(v, (list, dict)):
            assert res["values"][k] == v, k
    assert out["unverified_numbers"] == []


def test_coerce_list_text_from_small_models():
    from brain.tools import coerce_args
    from engine.calcs import CALC_TOOLS
    s = CALC_TOOLS["earthworks_average_end_area"]["schema"]
    out = coerce_args(s, {"stations": "[0, 20, 40]", "cut_areas": "1, 2, 3", "station_unit": "m", "fill_areas": "x"})
    assert out["stations"] == [0, 20, 40] and out["cut_areas"] == ["1", "2", "3"] and out["fill_areas"] == "x"
    r = coerce_args(CALC_TOOLS["rebar_weight"]["schema"], {"bars": '[{"diameter": "12 mm", "count": 1, "length": "6 m"}]'})
    assert r["bars"][0]["count"] == 1
