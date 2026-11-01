"""Experience tests with a mocked brain (deterministic): ARIA must answer like an experienced engineer.

Live runs with the local models: scripts/live_experience_check.py (results in TEST_REPORT.md).
"""
import json
import re
from pathlib import Path

import pytest

from brain import guard, house_flow
from brain.agent import Agent
from brain.llm import MockLLM, Reply
from engine.db import DB

EXP = json.loads((Path(__file__).resolve().parents[2] / "test_cases" / "experience_tests.json").read_text(encoding="utf-8"))


def never_called(system, history, tools):
    raise AssertionError("the free-chat brain must not be used for a whole-house estimate")


@pytest.fixture
def make_agent(tmp_env):
    def mk(script=never_called, extractor=None, noter=None):
        db = DB(tmp_env / "data" / "t.db")
        return Agent(db, llm_factory=lambda: MockLLM(script, extractor, noter))
    return mk


def run(agent, *msgs):
    sid, outs = None, []
    for m in msgs:
        o = agent.chat(sid, m)
        sid = o["session_id"]
        outs.append(o)
    return outs


@pytest.mark.parametrize("cc", list(EXP["countries"]))
def test_level1_full_scope_answer_in_every_country(make_agent, cc):
    c, t = EXP["countries"][cc], EXP["level_1"]
    a, b = run(make_agent(), t["message"].format(name=c["name"]), t["confirm"])
    # 1st answer: assumptions shown, nothing already given is asked, no pricing yet
    assert [x["type"] for x in a["cards"]] == ["house_assumptions"]
    assert "?" not in a["reply"].split("Check the assumptions card")[0]
    assert "What I assumed" in a["reply"] and a["country"] == cc
    assert "TYPICAL" in a["reply"]
    # 2nd answer: full scope, materials + labor + fees, country system, currency, tax, code checks
    assert [x["type"] for x in b["cards"]] == ["house_estimate"]
    r = b["reply"]
    for p in t["must_have_phases"]:
        assert p in r, (cc, p)
    for w in t["must_include"]:
        assert w.lower() in r.lower(), (cc, w)
    for w in t["must_not"]:
        assert w not in r, (cc, w)
    assert c["currency"] in r and c["tax"] in r
    assert any(w.lower() in r.lower() for w in c["system_words"]), cc
    est = b["cards"][0]["result"]
    assert est["values"]["labor_total"] > 0 and est["values"]["fees_total"] > 0 and est["values"]["furniture"] > 0
    assert est["finish"]["level"] == "premium" and est["furnished"]["level"] == "full"
    assert est["code_checks"] and est["experience"]["text"].startswith("Experience level")
    # every number in the reply comes from the engine result
    floats, strings = guard.allowed_numbers(est, t["message"].format(name=c["name"]))
    assert guard.unverified_numbers(r, floats, strings) == []
    if cc == "US":
        assert "ft2" in r and "7 m = 22.966 ft" in a["reply"]


@pytest.mark.parametrize("cc", list(EXP["countries"]))
def test_level2_two_storey_in_every_country(make_agent, cc):
    c, t = EXP["countries"][cc], EXP["level_2"]
    a, b = run(make_agent(), t["message"].format(name=c["name"]), t["confirm"])
    assert a["cards"][0]["result"]["assumptions"]["storeys"] == 2
    r = b["reply"]
    assert any(w in r for w in t["must_include_any"]), cc
    for group in t["must_include_one_of"]:
        assert any(w in r for w in group), cc
    for w in t["must_not"]:
        assert w not in r, (cc, w)
    est = b["cards"][0]["result"]
    assert est["template"] if "template" in est else est["title"].find("Two-storey") > 0
    # per-country words: the 2-storey answer must use THIS country's way of building (stairs and upper floor)
    for word in c["level2_words"]:
        assert word in r, (cc, word)
    assert c["currency"] in r and c["tax"] in r, cc
    assert any(x.lower() in r.lower() for x in c["system_words"]), cc
    others = {w for k, v in EXP["countries"].items() if k != cc for w in v["level2_words"]} - set(c["level2_words"])
    assert not [w for w in others if w in r], (cc, "words from another country's system")
    if cc == "US":
        assert "ft2" in r


def test_missing_roof_type_assumes_gable(make_agent):
    sp = {x["id"]: x for x in EXP["special"]}["EXP-ROOF"]
    (a,) = run(make_agent(), sp["message"])
    assert sp["expect"] in a["reply"]
    assert a["cards"][0]["result"]["assumptions"]["roof"]["type"] == "gable"


def test_asks_only_for_the_size_then_continues(make_agent):
    sp = {x["id"]: x for x in EXP["special"]}["EXP-ASK-SIZE"]
    a, b = run(make_agent(), sp["message"], sp["then"])
    assert sp["expect_ask"] in a["reply"] and "Which country" not in a["reply"]
    assert not a["cards"]
    assert b["cards"][0]["type"] == "house_assumptions"
    assert b["cards"][0]["result"]["assumptions"]["length"] == 7.0
    assert b["cards"][0]["result"]["assumptions"]["finish"] == "premium"


def test_asks_country_then_continues(make_agent):
    sp = {x["id"]: x for x in EXP["special"]}["EXP-ASK-COUNTRY"]
    a, b = run(make_agent(), sp["message"], sp["then"])
    assert sp["expect_ask"] in a["reply"] and "length and width" not in a["reply"]
    assert a["asks_country"]
    assert b["cards"][0]["result"]["assumptions"]["country"] == "PH"


def test_size_without_unit_is_asked_not_guessed(make_agent):
    a, b = run(make_agent(), "Estimate a 7x7 bungalow in PH", "metres")
    assert "metres or feet" in a["reply"] and not a["cards"]
    assert b["cards"][0]["result"]["assumptions"]["length"] == 7.0


def test_later_levels_are_refused_politely(make_agent):
    sp = {x["id"]: x for x in EXP["special"]}["EXP-LATER"]
    (a,) = run(make_agent(), sp["message"])
    assert sp["expect"] in a["reply"] and not a["cards"]


def test_edit_in_chat_then_confirm(make_agent):
    a, b, c = run(make_agent(), "Estimate a 7x7 m bungalow, premium, PH", "make it 3 bedrooms and set the footing to 1.5 m",
                  "use these assumptions")
    res = b["cards"][0]["result"]["assumptions"]
    assert res["bedrooms"] == 3 and res["footing"]["l"] == 1.5 and res["footing"]["w"] == 1.5
    assert c["cards"][0]["result"]["assumptions"]["footing"]["l"] == 1.5


def test_lesson_in_chat_is_saved_and_applied_next_time(make_agent):
    ag = make_agent()
    a, b = run(ag, "Estimate a 7x7 m bungalow, premium, PH", "remember: footing 1.5 m because the soil here is soft clay")
    assert "Saved lesson for PH bungalows" in b["reply"]
    (c,) = run(make_agent(), "Estimate a 9 x 9 m bungalow, standard, PH")
    assert "Applied lesson: the soil here is soft clay" in c["reply"]
    assert c["cards"][0]["result"]["assumptions"]["footing"]["l"] == 1.5
    (d,) = run(make_agent(), "Estimate a 9 x 9 m two-storey house, standard, PH")
    assert "Applied lesson" not in d["reply"]  # other building type


def test_lesson_needs_a_reason(make_agent):
    a, b = run(make_agent(), "Estimate a 7x7 m bungalow, PH", "remember: footing 1.5 m")
    assert "add the reason" in b["reply"]


def test_export_house_excel_from_chat(make_agent):
    a, b, c = run(make_agent(), "Estimate a 7x7 m bungalow, premium, PH", "yes", "export to excel")
    f = [x for x in c["cards"] if x["type"] == "file"][0]
    assert Path(f["path"]).is_file() and "BOQ" in f["sheets"]


def test_ai_extraction_fills_gaps_but_cannot_invent_numbers(make_agent):
    def extractor(system, text, schema):  # the model makes up a width and a country that are not in the text
        return {"country": "AU", "length": 7, "width": 9, "length_unit": "m", "height": None, "storeys": 1,
                "bedrooms": 2, "toilets": None, "roof_type": None, "finish": "premium", "furnished": None,
                "sewer_available": None}
    (a,) = run(make_agent(extractor=extractor), "Estimate a seven by seven metre bungalow with two bedrooms, premium, PH")
    res = a["cards"][0]["result"]["assumptions"]
    assert res["country"] == "PH"          # the model's AU is not in the text: rejected
    assert res["bedrooms"] == 2            # "two" is in the text: accepted
    assert res["width"] == 7.0             # the fixed reader wins; the model's 9 is not in the text
    (b,) = run(make_agent(extractor=extractor), "Estimate a premium bungalow in PH, length 7 m")
    assert not b["cards"] and "length and width" in b["reply"]  # the model's width 9 is rejected: ARIA asks


def test_ai_note_with_numbers_is_dropped_and_junk_never_shown(make_agent):
    calls = []

    def noter(system, text):
        calls.append(text)
        return 'Watch the soil. {"name": "unit_convert"} The roof costs 12,000.'
    a, b = run(make_agent(noter=noter), "Estimate a 7x7 m bungalow, PH", "ok")
    assert calls and "Engineer's note" not in b["reply"] and "{" not in b["reply"]
    a2, b2 = run(make_agent(noter=lambda s, t: "Check the soil before the footings. Get quotes before you sign."),
                 "Estimate a 7x7 m bungalow, PH", "ok")
    assert "Engineer's note (AI, no numbers): Check the soil" in b2["reply"]


def test_raw_json_and_internal_errors_never_shown():
    assert guard.clean_reply('Here: {"name": "concrete_volume", "parameters": {"length": "6 m"}} done') == "Here:  done"
    assert "Traceback" not in guard.clean_reply("Traceback (most recent call last):\nValueError: bad\nPlease retry.")
    assert guard.clean_reply('```json\n{"a": 1}\n```') == guard.SORRY
    assert guard.clean_reply("A normal answer.") == "A normal answer."


def test_no_op_unit_convert_is_never_run(make_agent):
    def script(system, history, tools):
        m = history[-1]
        if m["role"] == "user":
            return Reply(tool_calls=[{"id": "c1", "name": "unit_convert", "input": {"value": 7, "from": "m", "to": "m"}}])
        res = m["results"][-1]
        assert res["is_error"] and "no conversion needed" in res["content"]
        return Reply(text="The value is already in metres: 7 m.")
    (a,) = run(make_agent(script), "convert 7 m to m")
    assert not [c for c in a["cards"] if c["type"] == "calc"]
    assert "already in metres" in a["reply"]


def test_asking_for_given_dimension_triggers_a_retry(make_agent):
    state = {"n": 0}

    def script(system, history, tools):
        m = history[-1]
        if m["role"] == "user" and not m.get("internal"):
            state["n"] += 1
            return Reply(text="What is the length of the slab?")
        if m["role"] == "user" and m.get("internal"):
            assert "already gave" in m["text"]
            return Reply(tool_calls=[{"id": "c2", "name": "concrete_volume",
                                      "input": {"element": "slab", "length": "7 m", "width": "7 m", "thickness": "100 mm"}}])
        return Reply(text="Slab volume is 4.900 m3.")
    (a,) = run(make_agent(script), "Concrete for a slab 7 m long, 7 m wide, 100 mm thick?")
    assert a["retries"] >= 1 and "4.900" in a["reply"]
    assert "length of the slab" not in a["reply"]


def test_project_request_detection():
    assert house_flow.is_project_request("Estimate a 7x7 m bungalow, 3 m height, premium, PH")
    assert house_flow.is_project_request("How much to build a house in Italy?")
    assert not house_flow.is_project_request("Compute concrete for a 6 x 4 m slab, 150 mm thick")
    assert not house_flow.is_project_request("Make an estimate with 10% contingency")
    assert not house_flow.is_project_request("What is the minimum room size in PH?")


@pytest.mark.parametrize("text,expect", [
    ("Estimate a 7x7 m bungalow, 3 m height, premium, fully furnished, PH",
     {"length": "7 m", "width": "7 m", "height": "3 m", "storeys": 1, "finish": "premium", "furnished": "full", "country": "PH"}),
    ("2-storey house 8 by 10 meters, 3 bedrooms, 2 T&B, hip roof, economy, Australia",
     {"length": "8 m", "width": "10 m", "storeys": 2, "bedrooms": 3, "toilets": 2, "roof_type": "hip", "finish": "economy", "country": "AU"}),
    ("30 x 40 ft house, 9 ft ceiling, crawlspace, US", {"length": "30 ft", "width": "40 ft", "height": "9 ft",
                                                       "foundation": "crawlspace", "country": "US", "units": "imperial"}),
    ("Bungalow 10x12m with no sewer, closed kitchen, flat roof, UAE", {"length": "10 m", "width": "12 m",
                                                                     "sewer_available": False, "kitchen": "closed", "roof_type": "flat", "country": "AE"}),
    ("RC house 9x9 m in the US", {"system": "rc_frame_masonry", "country": "US"}),
])
def test_fixed_parser(text, expect):
    f = house_flow.extract(text)
    for k, v in expect.items():
        assert f.get(k) == v, (k, f.get(k))


def test_llm_fact_validation_rules():
    v = house_flow.validate_llm_facts({"country": "IT", "length": 12, "width": 8, "length_unit": "m", "finish": "luxury",
                                       "bedrooms": 3, "storeys": 2}, "a house twelve by 8 m in Italy, three bedrooms")
    assert v["country"] == "IT" and v["width"] == "8 m" and v["bedrooms"] == 3
    assert "length" not in v or v["length"] == "12 m"
    assert "finish" not in v and "storeys" not in v
    assert house_flow.validate_llm_facts("junk", "x") == {}


# ---- round-2 MUST FIX: storeys, negative size, bad lesson, flow routing ----
@pytest.mark.parametrize("msg", ["Estimate a 3-storey house 8x8 m PH", "estimate a four storey house 8x8 m PH",
                                 "Estimate a 5 story house, 8x8 m, PH"])
def test_three_or_more_storeys_is_a_later_level(make_agent, msg):
    (a,) = run(make_agent(), msg)
    assert "levels 1 and 2" in a["reply"] and not a["cards"]


def test_negative_size_is_refused(make_agent):
    (a,) = run(make_agent(), "Estimate a -7x7 m bungalow, PH")
    assert "cannot be negative" in a["reply"] and not a["cards"]


def test_zero_value_lesson_answers_in_plain_words(make_agent):
    a, b = run(make_agent(), "Estimate a 7x7 m bungalow, PH", "remember: footing 0 m because we always do")
    assert "did not save" in b["reply"] and "Traceback" not in b["reply"]


def test_country_alone_is_not_an_edit(make_agent):
    a, b = run(make_agent(), "Estimate a 7x7 m bungalow, PH", "PH")
    assert not b["cards"] or b["reply"] != "Updated."


def test_new_house_request_starts_fresh(make_agent):
    a, b = run(make_agent(), "Estimate a 7x7 m bungalow, premium, PH", "Estimate a 9 x 9 m bungalow, standard, AU")
    r = b["cards"][0]["result"]["assumptions"]
    assert r["country"] == "AU" and r["finish"] == "standard" and r["length"] == 9


def test_code_question_while_assumptions_wait(make_agent):
    seen = []

    def script(system, history, tools):
        seen.append(1)
        return Reply(text="ok")
    a, b = run(make_agent(script), "Estimate a 7x7 m bungalow, PH", "What is the minimum ceiling height in PH?")
    assert not any(x["type"] == "house_assumptions" for x in b["cards"])


def test_edit_after_pricing_reopens_assumptions(make_agent):
    a, b, c = run(make_agent(), "Estimate a 7x7 m bungalow, premium, PH", "use these assumptions", "set the footing to 1.5 m")
    assert c["cards"][0]["type"] == "house_assumptions"
    assert c["cards"][0]["result"]["assumptions"]["footing"]["l"] == 1.5


# ---- round-2 SHOULD FIX: price / add / remove lessons in chat, strict bare country ----
def test_price_lesson_in_chat(make_agent):
    code = json.loads((Path(__file__).resolve().parents[2] / "test_cases" / "golden_house.json").read_text(encoding="utf-8"))
    a, b = run(make_agent(), "Estimate a 7x7 m bungalow, premium, PH", "remember: price of zzz_not_an_item is 100 because test")
    assert "did not save" in b["reply"]


def test_remove_and_add_item_lessons_in_chat(make_agent):
    ag = make_agent()
    a, b = run(ag, "Estimate a 7x7 m bungalow, premium, PH", "remember: add item water_heater, Water heater, 4500 per each because the owner wants hot water in the bath")
    assert "Saved lesson for PH" in b["reply"] and "Water heater" in b["reply"]
    (c,) = run(make_agent(), "Estimate a 9 x 9 m bungalow, premium, PH", "use these assumptions")[1:]
    assert "Water heater" in json.dumps(c["cards"][0]["result"]["scope"])


def test_lesson_needs_reason_for_items(make_agent):
    a, b = run(make_agent(), "Estimate a 7x7 m bungalow, PH", "remember: remove item shower_glass")
    assert "add the reason" in b["reply"]


def test_bare_it_and_us_are_not_countries():
    assert guard.only_country("it") is None and guard.only_country("us") is None
    assert guard.only_country("IT") == "IT" and guard.only_country("US") == "US"
    assert guard.only_country("PH") == "PH"


def test_remove_unknown_code_and_huge_price_refused(make_agent):
    a, b, c, d = run(make_agent(), "Estimate a 7x7 m bungalow, premium, PH", "remember: remove item ALL because x",
                     "remember: price of chb150 is 99999999 because x", "remember: price of chb150 is 0 because x")
    assert "did not save" in b["reply"] and "did not save" in c["reply"] and "did not save" in d["reply"]


def test_followups_get_plain_words(make_agent):
    a, b, c = run(make_agent(), "Estimate a 7x7 m bungalow, premium, PH", "use these assumptions", "add swimming pool")
    assert "The house is priced" in c["reply"]
    x, y = run(make_agent(), "Estimate a bungalow 7x7 m", "banana")
    assert "country" in y["reply"].lower()


def test_absurd_bedrooms_named(make_agent):
    (a,) = run(make_agent(), "Estimate a 7x7 m bungalow, 500 bedrooms, PH")
    assert "500 bedrooms" in a["reply"]


# ---- B5: area-only input
@pytest.mark.parametrize("msg,cc,area,sq", [("Estimate a 40 m2 house in Italy", "IT", 40.0, 6.325),
                                            ("1 bedroom house, 40 sqm, PH", "PH", 40.0, 6.325),
                                            ("Estimate a 400 sq ft house, US", "US", 400.0, 20.0)])
def test_area_only_assumes_square_footprint_and_says_so(make_agent, msg, cc, area, sq):
    (a,) = run(make_agent(), msg)
    assert a["cards"] and a["cards"][0]["type"] == "house_assumptions"
    r = a["cards"][0]["result"]["assumptions"]
    assert r["country"] == cc and r["length"] == sq and r["width"] == sq
    assert "Only the floor area" in a["reply"] and "square footprint" in a["reply"]
    assert "?" not in a["reply"].split("Check the assumptions card")[0]


def test_huge_area_is_refused_in_plain_words(make_agent):
    (a,) = run(make_agent(), "Estimate a 100000 sqm house in PH")
    assert "typical limit" in a["reply"] and not a["cards"]
