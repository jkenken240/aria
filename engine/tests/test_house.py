"""House estimator: edge cases, planted mistakes, lessons log, benchmarks, code checks, units, labor split."""
import copy
import json
from decimal import Decimal
from pathlib import Path

import pytest

from engine.calcs import ARIAError
from engine.house import assumptions, house_estimate
from engine.house import benchmarks, lessons
from engine.house import playbook as pbm

TC = Path(__file__).resolve().parents[2] / "test_cases"
GH01 = json.loads((TC / "golden_house.json").read_text(encoding="utf-8"))
PH_FACTS = {"country": "PH", "length": "7 m", "width": "7 m", "height": "3 m", "finish": "premium",
            "furnished": "full", "bedrooms": 2, "toilets": 1}

# Test fixture: the exact words of the PD 1096 IRR rules ARIA checks (a test document, not the real file).
PH_RULES_DOC = """NATIONAL BUILDING CODE TEST EXTRACT (test fixture)
SECTION 805. Ceiling Heights
(a) Habitable rooms provided with artificial ventilation shall have ceiling heights not less than 2.40 meters
measured from the floor to the ceiling. Above stated rooms with a natural ventilation shall have ceiling heights not less than 2.70 meters.
SECTION 806. Sizes and Dimensions of Rooms
1. Minimum sizes of rooms and their least horizontal dimensions shall be as follows:
a. Rooms for Human Habitations - 6.00 sq. meters with a least dimension of 2.00 meters;
b. Kitchen - 3.00 sq. meters with a least dimension of 1.50 meters; and
c. Bath and toilet - 1.20 sq. meters with a least dimension of 900 millimeters.
SECTION 808. Window Openings
Every room intended for any use, not provided with artificial ventilation system, shall be provided with a window
or windows with a total free area of openings equal to at least ten percent of the floor area of room.
b. Septic Tanks
Where community sewer system is not available, sewage shall be disposed of and treated in individual septic tanks.
"""


@pytest.fixture
def ph_library(tmp_env):
    from engine import kb
    d = tmp_env / "knowledge" / "ph"
    d.mkdir(parents=True)
    (d / "PD1096_rules_test.txt").write_text(PH_RULES_DOC, encoding="utf-8")
    kb.build_index(progress=lambda m: None)
    return tmp_env


def est(facts=None, **kw):
    f = dict(PH_FACTS)
    f.update(facts or {})
    return house_estimate({"facts": f, "overrides": kw.pop("overrides", None)}, use_lessons=kw.pop("use_lessons", False), **kw)


# ---------------------------------------------------------------- bad input
@pytest.mark.parametrize("facts,msg", [
    ({"length": "0 m"}, "length must be greater than zero"),
    ({"width": "-3 m"}, "width must be greater than zero"),
    ({"height": "0 m"}, "height must be greater than zero"),
    ({"country": "XX"}, "unknown country"),
    ({"country": ""}, "missing country"),
    ({"finish": "luxury"}, "unknown finish level"),
    ({"furnished": "half"}, "unknown furnishing"),
    ({"roof_type": "dome"}, "unknown roof type"),
    ({"storeys": 3}, "1-storey and 2-storey"),
    ({"length": "seven"}, "must be a number"),
])
def test_bad_input_rejected(tmp_env, facts, msg):
    with pytest.raises(ARIAError) as e:
        est(facts)
    assert msg in str(e.value)


def test_missing_size_asks_for_length_and_width(tmp_env):
    with pytest.raises(ARIAError) as e:
        assumptions({"country": "PH", "finish": "premium"})
    assert "length and width" in str(e.value)


def test_golden_style_negative_dimension_rejected(tmp_env):
    bad = copy.deepcopy(GH01["input"])
    bad["footing"]["l_m"] = -1.2
    with pytest.raises(ARIAError):
        house_estimate(bad, use_lessons=False)


def test_unsupported_country_in_golden_style(tmp_env):
    bad = copy.deepcopy(GH01["input"])
    bad["country"] = "JP"
    with pytest.raises(ARIAError) as e:
        house_estimate(bad, use_lessons=False)
    assert "unknown country" in str(e.value)


def test_openings_larger_than_wall_rejected(tmp_env):
    with pytest.raises(ARIAError) as e:
        est(overrides={"exterior_wall.openings": 500})
    assert "openings are larger" in str(e.value)


# ---------------------------------------------------------------- experience layer behaviour
def test_missing_roof_type_assumes_gable_and_says_so(tmp_env):
    res = assumptions({"country": "PH", "length": 7, "width": 7})
    assert res["assumptions"]["roof"]["type"] == "gable"
    assert any("Roof type not given: assumed gable" in s for s in res["defaults_used"])
    roof = [e for e in res["entries"] if e["path"] == "roof.type"][0]
    assert roof["source"] == "typical" and roof["tag"] == pbm.LABEL


def test_given_values_are_not_marked_typical(tmp_env):
    res = assumptions(PH_FACTS)
    by = {e["path"]: e for e in res["entries"]}
    assert by["length"]["source"] == "given" and by["width"]["source"] == "given"
    assert by["height"]["source"] == "given"
    assert by["footing.l"]["source"] == "typical"


def test_every_country_uses_its_own_system_units_currency_tax(tmp_env):
    exp = {"PH": ("rc_frame_masonry", "PHP", "metric", "VAT", 12), "AE": ("rc_frame_masonry", "AED", "metric", "VAT", 5),
           "IT": ("rc_frame_masonry", "EUR", "metric", "IVA", 10), "US": ("wood_frame", "USD", "imperial", "Sales tax (state)", 0),
           "CA": ("wood_frame", "CAD", "metric", "HST (Ontario)", 13), "AU": ("framed_veneer", "AUD", "metric", "GST", 10)}
    for cc, (system, cur, units, tax, pct) in exp.items():
        r = house_estimate({"facts": {"country": cc, "length": "7 m", "width": "7 m", "height": "3 m",
                                      "finish": "premium", "furnished": "full"}}, use_lessons=False)
        assert r["system"]["id"] == system, cc
        assert r["currency"] == cur and r["units"] == units, cc
        assert r["markups"]["tax_name"] == tax and r["markups"]["rates"]["tax_pct"] == pct, cc
        phases = [s["phase"] for s in r["scope"]]
        assert phases[0] == "permits" and phases[-1] == "turnover", cc
        for p in ("site_prep", "structure", "roofing", "mepf", "finishes", "fixtures", "furnishing"):
            assert p in phases, (cc, p)
        assert r["values"]["labor_total"] > 0 and r["values"]["fees_total"] > 0 and r["values"]["furniture"] > 0
        assert r["schedule"]["working_days"] > 0 and r["materials"]
        assert r["finish"]["includes"], cc


def test_us_metric_input_is_converted_and_shown(tmp_env):
    r = house_estimate({"facts": {"country": "US", "length": "7 m", "width": "7 m"}}, use_lessons=False)
    assert "length: 7 m = 22.966 ft" in r["conversions"]
    assert r["units"] == "imperial"


def test_switch_units_metric_for_us_converts_quantities_to_price_units(tmp_env):
    r = house_estimate({"facts": {"country": "US", "length": "10 m", "width": "12 m", "units": "metric"}}, use_lessons=False)
    assert r["units"] == "metric"
    conv = [ln for ln in r["boq"] if ln["conversion"]]
    assert conv and any("m2 =" in ln["conversion"] and "ft2" in ln["conversion"] for ln in conv)


def test_switch_to_imperial_for_ph(tmp_env):
    r = house_estimate({"facts": {"country": "PH", "length": "23 ft", "width": "23 ft", "units": "imperial"}}, use_lessons=False)
    assert r["units"] == "imperial"
    assert "footings_yd3" in r["values"]
    assert any("ft2 =" in ln["conversion"] for ln in r["boq"] if ln["conversion"])


def test_rc_system_in_the_us(tmp_env):
    r = house_estimate({"facts": {"country": "US", "length": 30, "width": 40, "system": "rc_frame_masonry"}}, use_lessons=False)
    codes = {ln["code"] for ln in r["boq"]}
    assert {"frame_concrete", "cmu_ext", "plaster"} <= codes
    assert "wall_framing_ext" not in codes and not r["missing"]


def test_two_storey_has_stairs_and_suspended_floor(tmp_env):
    for cc, need in (("PH", {"suspended_slab", "stairs", "stair_finish"}), ("AE", {"suspended_slab", "stairs"}),
                     ("IT", {"suspended_slab", "floor_beams", "stairs"}), ("US", {"floor_framing", "stairs"}),
                     ("CA", {"floor_framing", "stairs"}), ("AU", {"floor_framing", "stairs"})):
        r = house_estimate({"facts": {"country": cc, "length": "8 m", "width": "10 m", "storeys": 2}}, use_lessons=False)
        codes = {ln["code"] for ln in r["boq"]}
        assert need <= codes, (cc, need - codes)
        assert r["values"]["floor_area_m2" if r["units"] == "metric" else "floor_area_ft2"] > 0


def test_labor_split_adds_up(tmp_env):
    r = est()
    for ln in r["boq"]:
        assert Decimal(str(ln["materials_amount"])) + Decimal(str(ln["labor_amount"])) == Decimal(str(ln["amount"]))
    assert r["values"]["materials_total"] + r["values"]["labor_total"] == pytest.approx(r["values"]["direct_cost"])
    assert r["schedule"]["trade_days"]["mason"] > 0


def test_fees_and_furniture_are_final_prices(tmp_env):
    r = est()
    v = r["values"]
    assert Decimal(str(v["project_total"])) == (Decimal(str(v["construction_total"])) + Decimal(str(v["furniture"]))
                                               + Decimal(str(v["fees_total"])))
    r2 = house_estimate({"facts": PH_FACTS}, use_lessons=False, fee_amounts={"permits": 50000}, furniture_amount=300000)
    f = {x["code"]: x for x in r2["fees"]}
    assert f["permits"]["amount"] == 50000 and "entered by user" in f["permits"]["how"]
    assert r2["values"]["furniture"] == 300000


def test_no_sewer_adds_septic_and_sewer_adds_connection(tmp_env):
    codes = {ln["code"] for ln in est({"sewer_available": False})["boq"]}
    assert "septic_tank" in codes and "sewer_connection" not in codes
    codes = {ln["code"] for ln in est({"sewer_available": True})["boq"]}
    assert "sewer_connection" in codes and "septic_tank" not in codes


def test_experience_level_warning(tmp_env):
    r = est({"storeys": 2})
    assert r["experience"]["text"].startswith("Experience level")


# ---------------------------------------------------------------- planted mistakes (10x and missing scope)
def _warn_ids(r):
    return {x["id"] for x in r["ratios"] if x["status"] == "warn"} | {x["id"] for x in r["scope_checks"]}


def test_clean_golden_has_no_ratio_warnings(tmp_env):
    r = house_estimate(GH01["input"], use_lessons=False)
    assert not [x for x in r["ratios"] if x["status"] == "warn"]
    assert not r["scope_checks"]


@pytest.mark.parametrize("path,value,expect", [
    ("slab_on_grade_t_m", 1.0, "concrete_per_floor_area"),                # slab 10x too thick
    ("openings.windows_m2", 80.0, "window_ratio_pct"),                     # window area 10x
    ("footing.l_m", 12.0, "concrete_per_floor_area"),                      # footing 10x long
    ("tie_beam.total_length_m", 420.0, "concrete_per_floor_area"),          # beam length 10x
    ("prices_php.paint_m2", 2800, "item_share_paint"),                      # paint rate 10x
    ("prices_php.windows_m2", 90000, "item_share_windows"),                 # window rate 10x
    ("prices_php.chb150_m2", 13000, "item_share_chb150"),                   # CHB rate 10x
    ("prices_php.frame_concrete_m3", 240000, "item_share_frame_concrete"),  # concrete rate 10x
    ("prices_php.kitchen_lot", 1800000, "item_share_kitchen"),              # kitchen lot 10x
])
def test_planted_10x_mistakes_are_caught(tmp_env, path, value, expect):
    bad = copy.deepcopy(GH01["input"])
    cur = bad
    keys = path.split(".")
    for k in keys[:-1]:
        cur = cur[k]
    cur[keys[-1]] = value
    r = house_estimate(bad, use_lessons=False)
    assert expect in _warn_ids(r), (path, _warn_ids(r))
    assert any("outside the typical range" in w for w in r["warnings"])


def test_planted_10x_rebar_factor_caught(tmp_env):
    r = est(overrides={"factors.rebar.columns": 1800})
    assert "rebar_columns" in _warn_ids(r)


def test_planted_10x_productivity_caught(tmp_env):
    pb_path = Path(__import__("engine.paths", fromlist=["data_dir"]).data_dir()) / "playbook"
    pb_path.mkdir(parents=True, exist_ok=True)
    src = (pbm.PLAYBOOK_DIR / "ph.yaml").read_text(encoding="utf-8")
    (pb_path / "ph.yaml").write_text(src.replace("labor: {rate: 25, crew: {painter: 1, laborer: 1}}",
                                                 "labor: {rate: 2.5, crew: {painter: 1, laborer: 1}}"), encoding="utf-8")
    r = est()
    assert "labor_paint" in _warn_ids(r)
    assert any("labor" in w and "more than the all-in amount" in w for w in r["warnings"])


@pytest.mark.parametrize("code", ["roofing", "trusses", "plumbing", "electrical", "frame_concrete", "windows"])
def test_missing_scope_item_caught(tmp_env, code):
    r = house_estimate(GH01["input"], use_lessons=False, exclude_items=[code])
    assert f"scope_{code}" in _warn_ids(r)
    assert any(w.startswith("Missing scope item") for w in r["warnings"])


def test_missing_whole_phase_caught(tmp_env):
    r = house_estimate(GH01["input"], use_lessons=False, exclude_items=["trusses", "roofing"])
    assert "phase_roofing" in _warn_ids(r)


def test_missing_price_for_required_item_caught(tmp_env):
    bad = copy.deepcopy(GH01["input"])
    r = house_estimate(bad, use_lessons=False, prices=None, exclude_items=None)
    assert not r["missing"]
    pr = Path(__import__("engine.paths", fromlist=["data_dir"]).data_dir()) / "house_prices_ph.csv"
    src = (pbm.RES / "sample_data" / "house_prices_ph_sample.csv").read_text(encoding="utf-8")
    pr.write_text("\n".join(ln for ln in src.splitlines() if not ln.startswith("standard,plumbing")), encoding="utf-8")
    r = est({"finish": "standard"})
    assert "scope_plumbing" in _warn_ids(r)


# ---------------------------------------------------------------- lessons log end to end
def test_lesson_assumption_saved_and_applied_next_time(tmp_env):
    before = est()
    ls = lessons.add({"kind": "assumption", "country": "PH", "building_type": "bungalow", "path": "footing.l",
                      "value": 1.5, "reason": "Soft clay in this area: use 1.5 m footings"})
    assert lessons.path().is_file() and str(lessons.path()).startswith(str(tmp_env))
    res = assumptions(PH_FACTS)
    e = [x for x in res["entries"] if x["path"] == "footing.l"][0]
    assert e["value"] == 1.5 and e["source"] == "lesson"
    assert res["lessons_applied"][0]["text"].startswith("Applied lesson: Soft clay")
    after = house_estimate({"facts": PH_FACTS}, use_lessons=True)
    assert after["values"]["footings_m3"] > before["values"]["footings_m3"]
    assert any(t.startswith("Applied lesson:") for t in after["notes"])
    # an edit by the user still wins over the lesson
    res2 = assumptions(PH_FACTS, overrides={"footing.l": 1.3})
    assert [x for x in res2["entries"] if x["path"] == "footing.l"][0]["value"] == 1.3
    # turn it off: no longer applied
    lessons.update(ls["id"], {"enabled": False})
    off = house_estimate({"facts": PH_FACTS}, use_lessons=True)
    assert off["values"]["footings_m3"] == before["values"]["footings_m3"]
    # other country / building type: not applied
    lessons.update(ls["id"], {"enabled": True})
    other = house_estimate({"facts": dict(PH_FACTS, storeys=2)}, use_lessons=True)
    assert not other["lessons_applied"]


def test_lesson_price_add_item_remove_item_and_playbook(tmp_env):
    lessons.add({"kind": "price", "country": "PH", "code": "chb150", "unit_price": 1500, "reason": "Supplier quote May"})
    lessons.add({"kind": "add_item", "country": "PH", "reason": "Owner always wants a perimeter fence",
                 "item": {"code": "fence", "desc": "Perimeter fence", "unit": "lot", "unit_price": 150000, "qty": 1,
                          "phase": "fixtures", "trade": "architectural"}})
    lessons.add({"kind": "remove_item", "country": "PH", "code": "shower_glass", "reason": "Owner supplies the glass"})
    lessons.add({"kind": "playbook", "country": "PH", "path": "labor.rates.mason", "value": 950, "reason": "Mason rate in Cebu"})
    r = house_estimate({"facts": PH_FACTS}, use_lessons=True)
    lines = {ln["code"]: ln for ln in r["boq"]}
    assert lines["chb150"]["unit_price"] == 1500
    assert lines["fence"]["amount"] == 150000 and lines["fence"]["added_by"] == "lesson"
    assert "shower_glass" not in lines
    assert r["labor"]["daily_rates"]["mason"] == 950
    assert len(r["lessons_applied"]) == 4
    assert all(x["text"].startswith("Applied lesson:") for x in r["lessons_applied"])


def test_lesson_validation(tmp_env):
    with pytest.raises(ARIAError):
        lessons.add({"kind": "assumption", "country": "PH", "path": "footing.l", "value": 1.5})  # no reason
    with pytest.raises(ARIAError):
        lessons.add({"kind": "wrong", "country": "PH", "reason": "x"})
    with pytest.raises(ARIAError):
        lessons.add({"kind": "price", "country": "XX", "code": "a", "unit_price": 1, "reason": "x"})
    with pytest.raises(ARIAError):
        lessons.add({"kind": "playbook", "country": "PH", "path": "code_checks.0", "value": 1, "reason": "x"})
    ls = lessons.add({"kind": "price", "country": "PH", "code": "paint", "unit_price": 300, "reason": "quote"})
    assert lessons.delete(ls["id"]) and not lessons.all_lessons()


# ---------------------------------------------------------------- benchmarks
def test_benchmarks_import_tunes_ranges_and_drops_names(tmp_env):
    csv_path = tmp_env / "past.csv"
    csv_path.write_text("country,building_type,finish,floor_area,construction_total,client_name,labor_cost,direct_cost\n"
                        "PH,bungalow,premium,50,3000000,Mr A,400000,2000000\n"
                        "PH,bungalow,premium,60,3300000,Ms B,450000,2200000\n"
                        "PH,bungalow,premium,45,2600000,Mr C,380000,1800000\n"
                        "PH,bungalow,premium,-5,100,Bad,,\n", encoding="utf-8")
    res = benchmarks.import_file(csv_path)
    assert res["imported"] == 3 and res["dropped_columns"] == ["client_name"] and res["rejected"]
    stored = benchmarks.path().read_text(encoding="utf-8")
    assert "Mr A" not in stored and str(benchmarks.path()).startswith(str(tmp_env))
    r = est()
    cpa = [x for x in r["ratios"] if x["id"] == "cost_per_floor_area"][0]
    assert cpa["tuned"] == "tuned from 3 imported projects"
    assert cpa["range"] == [round(55000 * 0.9, 2), round(60000 * 1.1, 2)]
    assert benchmarks.clear() == 3


def test_benchmarks_excel_import(tmp_env):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["country", "building_type", "finish", "floor_area", "construction_total"])
    ws.append(["AE", "bungalow", "standard", 150, 600000])
    p = tmp_env / "b.xlsx"
    wb.save(p)
    assert benchmarks.import_file(p)["imported"] == 1
    with pytest.raises(ARIAError):
        benchmarks.import_file(tmp_env / "nope.csv")


# ---------------------------------------------------------------- code checks (library only)
def test_code_checks_not_checked_without_library(tmp_env):
    r = est()
    assert r["code_checks"] and all(c["status"] == "NOT CHECKED" for c in r["code_checks"])
    assert all(c["message"] == "Not in my library for PH." for c in r["code_checks"])
    assert r["code_note"].startswith("Member sizes are typical, not designed")


def test_code_checks_pass_with_citation(ph_library):
    r = est()
    st = {c["id"]: c for c in r["code_checks"]}
    for k in ("room_area", "room_least_dim", "tb_area", "tb_least_dim", "ceiling_height", "window_area", "septic"):
        assert st[k]["status"] == "PASS", k
        assert st[k]["citation"].startswith("PD1096 rules test"), st[k]["citation"]


def test_room_too_small_fails(ph_library):
    r = est(overrides={"bedroom.l": 2.0, "bedroom.w": 2.5})
    st = {c["id"]: c for c in r["code_checks"]}
    assert st["room_area"]["status"] == "FAIL" and st["room_area"]["actual"] == "5 m2"
    assert st["room_least_dim"]["status"] == "PASS"


def test_windows_under_10pct_fail(ph_library):
    r = est(overrides={"window_pct": 8})
    st = {c["id"]: c for c in r["code_checks"]}
    assert st["window_area"]["status"] == "FAIL"


def test_low_ceiling_fails(ph_library):
    st = {c["id"]: c for c in est({"height": "2.5 m"})["code_checks"]}
    assert st["ceiling_height"]["status"] == "FAIL"


def test_countries_without_rules_never_invent(tmp_env):
    for cc in ("AU", "AE", "IT", "US"):
        r = house_estimate({"facts": {"country": cc, "length": "8 m", "width": "8 m"}}, use_lessons=False)
        for c in r["code_checks"]:
            assert c["status"] == "NOT CHECKED" and c["message"] == f"Not in my library for {cc}."
            assert c["required"] == "—" and not c["citation"]


def test_playbook_quotes_and_labels(tmp_env):
    for cc in pbm.SUPPORTED:
        pb = pbm.country(cc)
        assert pb["label"] == pbm.LABEL
        for it in pb["items"]:
            assert it["phase"] in {p["id"] for p in pbm.phases()}, (cc, it["code"])
            assert it["trade"] in ("structure", "architectural", "mepf")
        for c in pb["code_checks"]:
            assert (c["value"] is None) == (not c["quotes"]), (cc, c["id"])
    for name in ("bungalow", "two_storey", "subdivision_road", "drainage_line", "perimeter_fence"):
        assert pbm.template(name)["scope"]
    with pytest.raises(ARIAError):
        pbm.template("castle")


def test_sample_price_lists_labelled():
    for cc in pbm.SUPPORTED:
        text = (pbm.RES / "sample_data" / f"house_prices_{cc.lower()}_sample.csv").read_text(encoding="utf-8")
        rows = text.strip().splitlines()[1:]
        assert rows and all("SAMPLE - not market rates" in r for r in rows), cc
        assert {r.split(",")[0] for r in rows} == {"economy", "standard", "premium"}


def test_ph_premium_prices_are_the_golden_prices():
    from engine.house.pricing import load_prices
    pr = load_prices("PH", "premium")
    for k, v in GH01["input"]["prices_php"].items():
        code = k.rsplit("_", 1)[0]
        assert Decimal(pr[code]["unit_price"]) == Decimal(str(v)), code


def test_playbook_user_copy_wins(tmp_env):
    d = Path(__import__("engine.paths", fromlist=["data_dir"]).data_dir()) / "playbook"
    d.mkdir(parents=True, exist_ok=True)
    src = (pbm.PLAYBOOK_DIR / "ph.yaml").read_text(encoding="utf-8")
    (d / "ph.yaml").write_text(src.replace("  height: 3.0        # floor-to-ceiling, m", "  height: 2.8"), encoding="utf-8")
    assert pbm.country("PH")["defaults"]["height"] == 2.8
    (d / "ph.yaml").write_text("country: [unclosed", encoding="utf-8")
    with pytest.raises(ARIAError):
        pbm.country("PH")


def test_edit_house_price_saved_in_data_folder(tmp_env):
    from engine.house.pricing import load_prices, save_price
    save_price("PH", "premium", "paint", 300)
    assert load_prices("PH", "premium")["paint"]["unit_price"] == "300"
    assert (Path(__import__("engine.paths", fromlist=["data_dir"]).data_dir()) / "house_prices_ph.csv").is_file()
    with pytest.raises(ARIAError):
        save_price("PH", "premium", "paint", -1)
    with pytest.raises(ARIAError):
        save_price("PH", "premium", "nothing", 1)


# ---------------------------------------------------------------- review round 1 (milestone 1) fixes
@pytest.mark.parametrize("ls,msg", [
    ({"kind": "assumption", "path": "footing.l", "value": -3}, "greater than zero"),
    ({"kind": "assumption", "path": "footing.l", "value": "abc"}, "must be a number"),
    ({"kind": "assumption", "path": "no.such", "value": 1}, "is not an assumption"),
    ({"kind": "assumption", "path": "footing.count", "value": 2.5}, "whole number"),
    ({"kind": "playbook", "path": "labor.rates.mason", "value": "abc"}, "must be a number"),
    ({"kind": "playbook", "path": "no.such", "value": 1}, "playbook has no"),
    ({"kind": "playbook", "path": "labor.rates.mason", "value": -5}, "must not be negative"),
    ({"kind": "price", "code": "nothing", "unit_price": 5}, "not a work item"),
    ({"kind": "price", "code": "paint", "unit_price": -5}, "more than zero"),
])
def test_bad_lessons_are_refused_when_saved(tmp_env, ls, msg):
    with pytest.raises(ARIAError) as e:
        lessons.add(dict(ls, country="PH", reason="test"))
    assert msg in str(e.value)


def test_bad_lesson_in_file_is_skipped_with_a_warning(tmp_env):
    good = lessons.add({"kind": "price", "country": "PH", "code": "paint", "unit_price": 300, "reason": "quote"})
    items = lessons.all_lessons() + [
        {"id": "bad1", "kind": "assumption", "country": "PH", "building_type": "any", "finish": "any", "path": "footing.l",
         "value": -3, "reason": "typo", "enabled": True},
        {"id": "bad2", "kind": "playbook", "country": "PH", "building_type": "any", "finish": "any",
         "path": "labor.rates.mason", "value": "abc", "reason": "typo 2", "enabled": True}]
    lessons._save(items)
    r = house_estimate({"facts": PH_FACTS}, use_lessons=True)
    assert r["values"]["construction_total"] > 0
    assert any(w.startswith("Lesson skipped (typo)") for w in r["warnings"])
    assert any(w.startswith("Lesson skipped (typo 2)") for w in r["warnings"])
    assert [x["id"] for x in r["lessons_applied"]] == [good["id"]]
    assert r["assumptions"]["footing"]["l"] == 1.2


@pytest.mark.parametrize("path,value,msg", [
    ("prices_php.frame_concrete_m3", -24000, "must not be negative"),
    ("prices_php.paint_m2", "abc", "must be a number"),
    ("markups.vat_pct", -5, "between 0 and 100"),
    ("markups.contingency_pct", 150, "between 0 and 100"),
    ("roof.type", "dome", "unknown roof type"),
    ("footing.count", 0.5, "whole number"),
    ("column.count", 2.7, "whole number"),
    ("tb_room.l_m", 20.0, "bigger than the floor area"),
    ("tb_room.tile_height_m", 5.0, "must not be more than the floor-to-ceiling height"),
    ("tb_room.tile_height_m", 30.0, "must not be more than the floor-to-ceiling height"),
])
def test_bad_detailed_input_rejected(tmp_env, path, value, msg):
    bad = copy.deepcopy(GH01["input"])
    cur = bad
    keys = path.split(".")
    for k in keys[:-1]:
        cur = cur[k]
    cur[keys[-1]] = value
    if path == "tb_room.l_m":
        bad["tb_room"]["w_m"] = 20.0
    with pytest.raises(ARIAError) as e:
        house_estimate(bad, use_lessons=False)
    assert msg in str(e.value)


def test_negative_fee_or_furniture_rejected(tmp_env):
    with pytest.raises(ARIAError):
        house_estimate({"facts": PH_FACTS}, use_lessons=False, fee_amounts={"permits": -100000})
    with pytest.raises(ARIAError):
        house_estimate({"facts": PH_FACTS}, use_lessons=False, furniture_amount=-100000)


def test_numbers_without_units_are_read_in_default_units_and_said(tmp_env):
    r = assumptions({"country": "US", "length": 30, "width": 40})
    assert r["assumptions"]["length"] == 30.0
    assert "Length given without a unit: read as ft." in r["defaults_used"][0]
    assert "Width given without a unit: read as ft." in r["defaults_used"][0]
    r = assumptions({"country": "PH", "length": "7 m", "width": "7 m"})
    assert not any("without a unit" in d for d in r["defaults_used"])


@pytest.mark.parametrize("code", ["plaster", "chb100", "wall_tile", "lintels"])
def test_more_missing_scope_items_caught(tmp_env, code):
    r = house_estimate(GH01["input"], use_lessons=False, exclude_items=[code])
    assert f"scope_{code}" in _warn_ids(r)


def test_wall_tile_not_required_without_toilets(tmp_env):
    r = est({"toilets": 0}, exclude_items=["wall_tile"])
    assert "scope_wall_tile" not in _warn_ids(r)


def test_planted_10x_lintels_caught(tmp_env):
    bad = copy.deepcopy(GH01["input"])
    bad["lintels_m3"] = 5.0
    assert "lintels_per_wall" in _warn_ids(house_estimate(bad, use_lessons=False))


def test_planted_10x_tile_area_caught(tmp_env):
    r = est(overrides={"tb_room.l": 2.0, "tb_room.w": 2.0, "toilets": 1}, run_code_checks=False)
    assert "tile_per_toilet" not in _warn_ids(r)
    bad = est({"toilets": 1, "height": "5 m"}, overrides={"tb_room.l": 6.5, "tb_room.w": 6.5, "tb_room.tile_height": 4.9})
    assert "tile_per_toilet" in _warn_ids(bad)


def test_code_check_value_only_with_citation(tmp_env):
    r = est()
    assert all(c["required"] == "—" for c in r["code_checks"])


def test_code_check_rule_value_is_in_its_quotes():
    import re as _re
    for cc in pbm.SUPPORTED:
        for c in pbm.country(cc)["code_checks"]:
            if c["value"] is None or c["metric"] in ("septic_ok", "toilets_count"):
                continue
            text = " ".join(c["quotes"]).lower()
            words = {6.0: "6.00", 2.0: "2.00", 1.2: "1.20", 0.9: "900 millimeters", 2.7: "2.70", 10: "ten percent", 2.1: "2.1"}
            want = words.get(float(c["value"]), str(c["value"]))
            assert want in text, (cc, c["id"], want)
            assert _re.search(r"\d|percent", text), (cc, c["id"])


def test_us_code_check_shows_imperial(ph_library):
    from engine.house.checks import _show
    assert _show(12.263, "m2", "imperial") == "131.998 ft2 (12.263 m2)"
    assert _show(2.743, "m", "imperial") == "8.999 ft (2.743 m)"
    assert _show(2.743, "m", "metric") == "2.743 m"


def test_doors_priced_per_door_and_members_bigger_for_two_storeys(tmp_env):
    r1 = est({"bedrooms": 2, "toilets": 1})
    d1 = [ln for ln in r1["boq"] if ln["code"] == "doors"][0]
    assert d1["qty"] == 1 and "5 doors / 5" in d1["qty_formula"]
    r2 = est({"bedrooms": 4, "toilets": 2})
    d2 = [ln for ln in r2["boq"] if ln["code"] == "doors"][0]
    assert d2["qty"] == 1.6 and "8 doors / 5" in d2["qty_formula"]
    a1 = assumptions(dict(PH_FACTS, storeys=1))["assumptions"]
    a2 = assumptions(dict(PH_FACTS, storeys=2))["assumptions"]
    assert a2["footing"]["l"] == round(a1["footing"]["l"] + 0.2, 3) and a2["column"]["b"] == round(a1["column"]["b"] + 0.05, 3)


def test_ph_materials_have_waste(tmp_env):
    m = {x["name"]: x for x in est()["materials"]}
    chb = m["CHB 150 mm"]
    assert chb["value"] == 947 and "5% waste" in chb["formula"]   # 901 x 1.05 = 946.05 -> 947


# ---- plausibility limits (typing mistakes) ----
import pytest as _pt


@_pt.mark.parametrize("facts,over", [
    ({}, {"footing.l": 40.0}),
    ({"height": "30 m"}, {}),
    ({}, {"roof.overhang": 10.0}),
    ({"length": "200 m", "width": "200 m"}, {}),
    ({}, {"column.b": 30.0}),
])
def test_typo_values_refused(tmp_env, facts, over):
    with _pt.raises(ARIAError, match="typical limit"):
        est(facts, overrides=over)


def test_typo_limit_in_feet(tmp_env):
    with _pt.raises(ARIAError, match="typical limit"):
        est({"country": "US", "length": "24 ft", "width": "24 ft", "height": "90 ft"})


def test_zero_storeys_refused(tmp_env):
    with _pt.raises(ARIAError):
        est({"storeys": 0})


def test_level_not_proven_warning(tmp_env, monkeypatch):
    """Ken's rule: an unproven level is allowed, with a visible warning (also on the Excel Summary)."""
    monkeypatch.setattr(pbm, "experience", lambda: {"countries": {"PH": {"level": 1}}})
    r = est({"storeys": 2, "finish": "standard"})
    w = r["experience"]["warning"]
    assert "not yet proven" in w and "PH" in w
    ok = est({"storeys": 1})
    assert ok["experience"]["warning"] == ""


def test_doors_line_shows_count_and_price_per_door(tmp_env):
    r = est()
    ln = next(x for x in r["boq"] if x["code"] == "doors")
    assert ln["door_count"] >= 1 and ln["price_per_door"] > 0
    text = json.dumps(r["scope"])
    assert f"{ln['door_count']} doors" in text and "per door" in text and r["values"]["currency"] in text


def test_area_only_makes_square_footprint_and_says_so(tmp_env):
    a = assumptions({"country": "PH", "area": "40 m2"})
    assert a["assumptions"]["length"] == 6.325 == a["assumptions"]["width"]
    assert any("Only the floor area" in d for d in a["defaults_used"])
    us = assumptions({"country": "US", "area": "400 sq ft"})
    assert us["assumptions"]["length"] == 20.0
    sqm = assumptions({"country": "US", "area": "40 m2"})
    assert any("40 m2 = 430.556 ft2" in c for c in sqm["conversions"])
    with _pt.raises(ARIAError, match="typical limit"):
        assumptions({"country": "PH", "area": "100000 m2"})
    with _pt.raises(ARIAError):
        assumptions({"country": "PH", "area": "0 m2"})
    # given length and width win over an area
    b = assumptions({"country": "PH", "area": "40 m2", "length": "7 m", "width": "8 m"})
    assert b["assumptions"]["length"] == 7.0
