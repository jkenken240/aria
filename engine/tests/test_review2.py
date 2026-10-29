"""Tests for reviewer round-2 items (M2/M3)."""
import pytest
from fastapi.testclient import TestClient

from engine.calcs import ARIAError, CALC_TOOLS, run_tool

SLAB = {"element": "slab", "length_m": 6, "width_m": 4, "thickness_m": 0.15}


def err(tool, inp):
    with pytest.raises(ARIAError) as e:
        run_tool(tool, inp)
    return str(e.value)


# ------------------------------------------------------------------ unknown keys
@pytest.mark.parametrize("tool,bad", [
    ("concrete_volume", {**SLAB, "quantity": 2}),
    ("concrete_volume", {**SLAB, "wast_pct": 5}),
    ("earthworks_average_end_area", {"stations_m": [0, 10], "cut_areas_m2": [1, 1], "fill": [1, 1]}),
    ("earthworks_prismoidal", {"length_m": 1, "area_start_m2": 1, "area_mid_m2": 1, "area_end_m2": 1, "L": 3}),
    ("trench", {"length_m": 1, "width_m": 1, "depth_m": 1, "pipe_od": "600 mm"}),
    ("pavement", {"length_m": 1, "width_m": 1, "pavement_thickness_m": 0.2, "base_thk": "150 mm"}),
    ("curb_and_gutter", {"road_length_m": 100, "side": 2}),
    ("rebar_weight", {"bars": [{"diameter_mm": 12, "count": 1, "length_m": 1, "spacing": 200}]}),
    ("rebar_weight", {"bars": [{"diameter_mm": 12, "count": 1, "length_m": 1}], "lap": 1}),
    ("formwork_area", {**SLAB, "edges": False}),
    ("unit_convert", {"value": 1, "from": "m", "to": "ft", "precision": 2}),
    ("unit_convert", [{"val": 1, "from": "m", "to": "ft"}]),
    ("cost_estimate", {"country": "PH", "items": [{"desc": "a", "qty": 1, "unit": "m3", "price": 5}]}),
    ("cost_estimate", {"country": "PH", "vat": 12, "items": [{"desc": "a", "qty": 1, "unit": "m3", "unit_price": 5}]}),
])
def test_unknown_keys_rejected(tool, bad):
    msg = err(tool, bad)
    assert msg.startswith("unknown input") and "allowed:" in msg


def test_unit_suffix_keys_still_work():
    assert run_tool("concrete_volume", {"element": "slab", "length_ft": 20, "width_ft": 15, "thickness_in": 6})["units"] == "imperial"
    assert run_tool("trench", {"length_m": 10, "width_m": 1, "depth_m": 1, "pipe_diameter_mm": 300})["values"]["excavation_m3"] == 10


def test_every_schema_property_is_accepted():
    for name, t in CALC_TOOLS.items():
        for k in t["schema"]["properties"]:
            try:
                run_tool(name, {k: None})
            except ARIAError as e:
                assert not str(e).startswith("unknown input"), (name, k)


# ------------------------------------------------------------------ rebar value-with-unit strings
def test_rebar_value_unit_strings():
    r = run_tool("rebar_weight", {"bars": [{"diameter": "12 mm", "count": 50, "length": "6 m"},
                                           {"diameter": "1.6 cm", "count": 30, "length": "6000 mm"}]})
    assert r["values"]["total_weight_kg"] == 551.111
    assert "missing unit" in err("rebar_weight", {"bars": [{"diameter": "12", "count": 1, "length": "6 m"}]})
    assert "greater than zero" in err("rebar_weight", {"bars": [{"diameter": "0 mm", "count": 1, "length": "6 m"}]})
    i = run_tool("rebar_weight", {"bars": [{"bar_size": "#4", "count": 1, "length": "20 ft"}]})
    assert i["values"]["total_weight_lb"] == 13.36


# ------------------------------------------------------------------ knowledge base relevance
def test_weak_or_match_is_not_found(kb_docs):
    from engine import kb
    # "right" appears in the PH test doc, but most words do not
    r = kb.search("PH", "right swimming pool fence helicopter")
    assert not r["found"] and r["message"] == "Not in my library for PH."
    # most words present -> found, marked as a weaker match
    r = kb.search("PH", "minor roads right-of-way meters xylophone")
    assert r["found"] and r["hits"][0]["match"] == "match: most words" and r["hits"][0]["coverage"] >= 0.75


def test_stemming(kb_docs):
    from engine import kb
    assert kb.search("PH", "road")["found"]  # doc says "roads"
    assert kb.search("PH", "subdivisions")["found"]


def test_toc_pages_skipped():
    from engine.kb import _is_toc, chunk_pages
    toc = "\n".join(f"4.{i}.1 Heading number {i} ........ {i * 3}" for i in range(12))
    assert _is_toc(toc)
    assert list(chunk_pages([toc, "SECTION 1. Real\nreal body text here"]))[0][0] == 2
    assert not _is_toc("short page")


# ------------------------------------------------------------------ code question rule
@pytest.mark.parametrize("text", [
    "What is the minimum concrete cover for rebar?",
    "What slope is allowed for a trench in OSHA?",
    "What size of rebar for a column per code in Canada?",
    "Is a 1 m setback required?",
    "What is the minimum area of a lot under PD 957?",
    "What is the required weight of rebar per code?",
    "What is the maximum slope for a 1.5 m deep trench?",
    "How much cover is required for a 600 mm pipe?",
    "How many risers are allowed for a 3 m stair?",
    "What is the minimum trench width for a 600 mm pipe?",
    "How much concrete cover does a column need?",
    "How wide must a trench be?",
    "How much concrete cover for a 300 mm column?",
])
def test_more_code_questions(text):
    from brain.guard import is_code_question
    assert is_code_question(text)


@pytest.mark.parametrize("text", [
    "Compute rebar weight for 50 pcs 12 mm x 6 m",
    "Trench 50 m long, 0.9 m wide, 1.5 m deep. Excavation?",
    "Convert 120 m3 to yd3",
    "Compute concrete for a 6 x 4 m slab, 150 mm thick, add 5% waste.",
    "Make an estimate with 10% contingency and 12% VAT and export to Excel.",
    "Rebar weight: 50 pcs 12 mm x 6 m and 30 pcs 16 mm x 6 m.",
    "How much concrete for 12 footings 1.5 x 1.5 x 0.4 m?",
    "How much concrete do I need?",
    "How many bags of cement do I need for 3.78 m3?",
    "How much gravel do I need for the lot?",
    "Total width needed for 3 lanes of 3.5 m",
])
def test_calcs_are_not_code_questions(text):
    from brain.guard import is_code_question
    assert not is_code_question(text)


def test_comma_list_text_with_bad_item_is_rejected():
    from brain.tools import coerce_args
    s = CALC_TOOLS["earthworks_average_end_area"]["schema"]
    args = coerce_args(s, {"stations": "0, x, 40", "station_unit": "m", "cut_areas": "1, 2, 3", "area_unit": "m2"})
    assert "stations must be a number" in err("earthworks_average_end_area", args)


def test_coverage_stems():
    from engine.kb import _coverage, _stem
    assert _stem("sloping") == _stem("slope") and _stem("guards") == _stem("guard")
    assert _stem("cover") != _stem("covenant")
    assert _coverage("the covenant", [["cover"]]) == 0
    assert _coverage("Sloping of trenches", [["slope"], ["trench"]]) == 1


def test_scripted_test_brain(tmp_env, monkeypatch):
    """The deterministic brain used by the end-to-end tests."""
    from brain.agent import Agent
    from engine.db import DB
    monkeypatch.setenv("ARIA_TEST_BRAIN", "scripted")
    a = Agent(DB(tmp_env / "data" / "t.db"))
    assert a.status()["active"] == "Test brain (scripted)"
    s = a.chat(None, "Compute concrete for a 6 x 4 m slab, 150 mm thick, add 5% waste.", country="PH")
    assert s["cards"][0]["result"]["values"]["volume_with_waste_m3"] == 3.78
    sid = s["session_id"]
    assert a.chat(sid, "Convert that slab volume to cubic yards.")["cards"][0]["result"]["values"]["value"] == 4.944
    assert a.chat(None, "convert it to yd3")["reply"].startswith("Which value")
    assert a.chat(sid, "Rebar weight please")["cards"][0]["result"]["values"]["total_weight_kg"] == 551.111
    out = a.chat(sid, "Make an estimate with 10% contingency and 12% VAT")
    assert any(c["type"] == "file" for c in out["cards"])
    imp = a.chat(None, "Compute concrete for a 20 x 15 ft slab, 6 in thick, add 10% waste.", units="imperial")
    assert imp["cards"][0]["result"]["values"]["volume_with_waste_yd3"] == 6.111
    assert "test brain" in a.chat(None, "hello")["reply"]
    bad = a.chat(None, "Compute concrete for a 0 x 4 m slab, 150 mm thick")
    assert "engine said" in bad["reply"]


def test_clause_backstop(tmp_env):
    from brain.agent import Agent
    from brain.llm import MockLLM, Reply
    from engine.db import DB
    a = Agent(DB(tmp_env / "data" / "t.db"),
              llm_factory=lambda: MockLLM(lambda s, h, t: Reply(text="Per Section 4.2 of the code, use it.")))
    out = a.chat(None, "hello there", country="PH")
    assert out["reply"].startswith("Not in my library for PH.")
    assert any("did not come from the library" in w for w in out["warnings"])


# ------------------------------------------------------------------ tools: crash safety, formatted outputs
def test_tool_crash_is_caught(tmp_env, monkeypatch):
    from brain import tools
    from brain.agent import Session
    from engine.db import DB
    ctx = tools.Context(Session("s", "PH"), DB(tmp_env / "data" / "t.db"))
    monkeypatch.setitem(tools.BRAIN_TOOLS, "concrete_volume",
                        {**tools.BRAIN_TOOLS["concrete_volume"], "handler": lambda c, a: 1 / 0})
    content, is_err = tools.call_tool(ctx, "concrete_volume", {})
    assert is_err and "ZeroDivisionError" in content and ctx.cards[-1]["type"] == "error"
    content, is_err = tools.call_tool(ctx, "search_code_library", {"query": "roads", "limit": "abc"})
    assert not is_err


def test_summary_has_three_decimals():
    from brain.tools import summarize
    import json
    s = json.loads(summarize(run_tool("concrete_volume", {**SLAB, "waste_pct": 5})))
    assert {"name": "Volume with waste", "value": "3.780", "unit": "m³"} in s["outputs"]


def test_brain_tool_dxf_and_csv(tmp_env):
    from pathlib import Path
    from brain import tools
    from brain.agent import Session
    from engine.db import DB
    root = Path(__file__).resolve().parents[2]
    ctx = tools.Context(Session("s", "PH"), DB(tmp_env / "data" / "t.db"))
    c, e = tools.call_tool(ctx, "read_dxf", {"path": str(root / "sample_data" / "greenfield_sample.dxf")})
    assert not e and "LOTS" in c
    c, e = tools.call_tool(ctx, "read_dxf", {})
    assert e and "missing path" in c
    c, e = tools.call_tool(ctx, "load_cross_sections_csv", {"path": str(root / "sample_data" / "cross_sections_sample.csv")})
    assert not e and "757" in c
    c, e = tools.call_tool(ctx, "load_cross_sections_csv", {"path": "nope.csv"})
    assert e
    c, e = tools.call_tool(ctx, "export_excel", {})
    assert not e and ".xlsx" in c
    c, e = tools.call_tool(ctx, "nope", {})
    assert e


def test_estimate_uses_exact_price_strings(tmp_env):
    from engine.db import DB
    db = DB(tmp_env / "data" / "t.db")
    db.set_price("PH", {"item_code": "X-1", "description": "x", "unit": "m3", "unit_price": "0.1"})
    assert db.price("PH", "X-1")["unit_price_str"] == "0.1"
    r = run_tool("cost_estimate", {"country": "PH", "tax_pct": 0, "items": [
        {"desc": "x", "qty": 3, "unit": "m3", "unit_price": db.price("PH", "X-1")["unit_price_str"]}]})
    assert r["values"]["money_str"]["total"] == "0.30"


# ------------------------------------------------------------------ DXF units, CSV notes
def test_dxf_units(tmp_path):
    import ezdxf
    from engine.dxf_tools import read_dxf
    for code, ok in ((10, True), (3, True), (8, False)):
        d = ezdxf.new()
        d.header["$INSUNITS"] = code
        d.modelspace().add_line((0, 0), (1, 0))
        p = tmp_path / f"u{code}.dxf"
        d.saveas(p)
        if ok:
            assert read_dxf(p)["values"]["layers"][0]["total_length_m"] > 0
        else:
            with pytest.raises(ARIAError, match="unsupported drawing units"):
                read_dxf(p)


def test_csv_notes():
    from engine.csv_tools import parse_cross_sections
    inp = parse_cross_sections("station,cut_area_m2,fill_area_m2\n0+000,1,\n0+020,2,1\n")
    assert any("taken as metres" in n for n in inp["notes"]) and any("blank" in n for n in inp["notes"])


# ------------------------------------------------------------------ server lock-down
@pytest.fixture
def locked(tmp_env, monkeypatch):
    from engine import server
    server._state.clear()
    monkeypatch.setenv("ARIA_TOKEN", "secret-123")
    monkeypatch.delenv("ARIA_DEV_OPEN", raising=False)
    return TestClient(server.app)


def test_fails_closed_without_token(tmp_env, monkeypatch):
    from engine import server
    server._state.clear()
    monkeypatch.delenv("ARIA_TOKEN", raising=False)
    monkeypatch.delenv("ARIA_DEV_OPEN", raising=False)
    c = TestClient(server.app)
    assert c.get("/settings").status_code == 403
    assert c.get("/settings", headers={"X-ARIA-Token": server.server_token()}).status_code == 200
    assert c.get("/health").status_code == 200


def test_token_required(locked):
    assert locked.get("/health").status_code == 200  # health stays open (startup check)
    assert locked.get("/settings").status_code == 403
    assert locked.put("/settings", json={"api_key": "x"}).status_code == 403
    assert locked.post("/shutdown").status_code == 403
    assert locked.get("/settings", headers={"X-ARIA-Token": "wrong"}).status_code == 403
    assert locked.get("/settings", headers={"X-ARIA-Token": "secret-123"}).status_code == 200


def test_cors_only_electron(locked):
    r = locked.options("/settings", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "PUT"})
    assert r.headers.get("access-control-allow-origin") != "https://evil.example"
    r = locked.options("/settings", headers={"Origin": "null", "Access-Control-Request-Method": "PUT",
                                              "Access-Control-Request-Headers": "x-aria-token"})
    assert r.headers.get("access-control-allow-origin") == "null"


def test_api_key_newline_rejected(locked):
    h = {"X-ARIA-Token": "secret-123"}
    r = locked.put("/settings", json={"api_key": "sk-1\nARIA_MODEL=evil"}, headers=h)
    assert r.status_code == 400 and "line breaks" in r.json()["error"]
