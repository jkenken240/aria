"""Tests for reviewer round-1 items and country profiles."""
import json
from pathlib import Path

import pytest

from engine.calcs import ARIAError, CALC_TOOLS, run_tool
from engine.calcs.common import DISCLAIMER, to_bool
from engine.codes.catalog import CATALOG
from engine.codes.profiles import SUPPORTED, all_profiles, get_profile, normalize_country

SLAB = {"element": "slab", "length_m": 6, "width_m": 4, "thickness_m": 0.15}


def err(tool, inp):
    with pytest.raises(ARIAError) as e:
        run_tool(tool, inp)
    return str(e.value)


@pytest.mark.parametrize("v", ["nan", "inf", "-inf", True, None, "1e400", 1e300])
def test_unit_convert_rejects_non_finite(v):
    msg = err("unit_convert", {"value": v, "from": "m", "to": "ft"})
    assert "value" in msg


@pytest.mark.parametrize("v", ["1e400", 1e300, "nan"])
def test_dimension_rejects_huge(v):
    assert "length" in err("concrete_volume", {**SLAB, "length_m": v})


def test_number_rejects_huge():
    assert "too large" in err("concrete_volume", {**SLAB, "qty": 1e300})


def test_dimension_given_twice():
    msg = err("concrete_volume", {**SLAB, "length_ft": 20})
    assert "given more than once" in msg and "length_m" in msg and "length_ft" in msg


@pytest.mark.parametrize("val,expected", [("false", 24), ("no", 24), ("0", 24), (0, 24), ("true", 27), ("YES", 27), (1, 27)])
def test_include_edges_strings(val, expected):
    r = run_tool("formwork_area", {**SLAB, "include_edges": val})
    assert r["values"]["total_m2"] == expected


def test_include_edges_bad():
    assert "true or false" in err("formwork_area", {**SLAB, "include_edges": "maybe"})
    with pytest.raises(ARIAError):
        to_bool(2, "x", True)


def test_disclaimer_in_every_result():
    assert run_tool("concrete_volume", SLAB)["disclaimer"] == DISCLAIMER
    assert all(r["disclaimer"] == DISCLAIMER for r in run_tool("unit_convert", [{"value": 1, "from": "m", "to": "ft"}])["batch"])


def test_units_case_insensitive():
    assert run_tool("rebar_weight", {"units": "Metric", "bars": [{"diameter_mm": 12, "count": 1, "length_m": 1}]})["units"] == "metric"
    r = run_tool("earthworks_average_end_area", {"units": "METRIC", "stations": [0, 10], "station_unit": "M",
                                                 "cut_areas": [1, 1], "area_unit": "m²"})
    assert r["values"]["cut_volume_m3"] == 10
    assert "metric' or 'imperial" in err("cost_estimate", {"country": "PH", "units": "furlong",
                                                            "items": [{"desc": "a", "qty": 1, "unit": "m3", "unit_price": 1}]})


def test_count_and_lump_units():
    r = run_tool("cost_estimate", {"country": "AU", "items": [
        {"desc": "Mobilisation", "qty": 1, "unit": "LS", "unit_price": 5000},
        {"desc": "Manholes", "qty": 3, "unit": "ea", "unit_price": 2000.50}]})
    assert r["values"]["direct_cost"] == 11001.5
    assert r["values"]["money_str"]["direct_cost"] == "11001.50"
    assert "cannot convert count to volume" in err("cost_estimate", {"country": "AU", "items": [
        {"desc": "x", "qty": 1, "unit": "pcs", "unit_price": 1, "price_unit": "m3"}]})


def test_imperial_net_both_units():
    r = run_tool("earthworks_average_end_area", {"stations_ft": [0, 100], "cut_areas_ft2": [27, 27]})
    units = [o["unit"] for o in r["outputs"] if o["name"].startswith("Net")]
    assert units == ["ft³", "yd³"]


def test_rebar_structured_inputs():
    r = run_tool("rebar_weight", {"bars": [{"diameter_mm": 12, "count": 50, "length_m": 6}]})
    names = [i["name"] for i in r["inputs"]]
    assert names == ["bar 1 size", "bar 1 count", "bar 1 length"]
    assert r["inputs"][2]["unit"] == "m"


def test_asphalt_price_code_exists_for_all_countries():
    from engine.db import DB
    db = DB(Path(":memory:"))
    for c in SUPPORTED:
        assert db.price(c, "ASP-01"), c
        codes = {e["price_code"] for t in ("concrete_volume",) for e in run_tool(t, SLAB)["estimate_lines"]}
        assert all(db.price(c, code) for code in codes)


# ------------------------------------------------------------ profiles
def test_six_profiles_complete():
    profs = all_profiles()
    assert [p["code"] for p in profs] == ["PH", "AU", "CA", "US", "AE", "IT"]
    for p in profs:
        for key in ("name", "currency", "default_units", "tax", "rebar_system", "date_format", "references"):
            assert p[key], (p["code"], key)
        assert "SAMPLE" in p["tax"]["label"]
        assert p["references"], p["code"]
        for ref in p["references"]:
            assert ref["free"] in ("yes", "no", "read-only")
    assert get_profile("US")["default_units"] == "imperial"


def test_profiles_match_sample_defaults_csv():
    import csv
    rows = list(csv.DictReader((Path(__file__).resolve().parents[2] / "sample_data" / "country_defaults_sample.csv")
                               .read_text(encoding="utf-8").splitlines()))
    for r in rows:
        p = get_profile(r["country"])
        assert p["currency"] == r["currency"]
        assert p["tax"]["name"] == r["tax_name"] and p["tax"]["rate_pct"] == float(r["tax_pct"])


def test_catalog_is_single_source():
    for p in all_profiles():
        ids = [r["id"] for r in p["references"]]
        assert ids == [c["id"] for c in CATALOG if c["country"] == p["code"]]
    raw = json.loads((Path(__file__).resolve().parents[1] / "codes" / "profiles" / "ph.json").read_text(encoding="utf-8"))
    assert "references" not in raw
    # paid standards are never marked free
    for c in CATALOG:
        if c["free"] == "no":
            assert not c["url"] and "Paid" in c.get("note", "")


@pytest.mark.parametrize("name,code", [("philippines", "PH"), ("UAE", "AE"), ("Italia", "IT"), (" us ", "US")])
def test_country_names(name, code):
    assert normalize_country(name) == code


@pytest.mark.parametrize("bad", ["XX", "", None, "France"])
def test_country_bad(bad):
    with pytest.raises(ARIAError):
        normalize_country(bad)


def test_schemas_list_every_tool():
    assert set(CALC_TOOLS) == {"concrete_volume", "earthworks_average_end_area", "earthworks_prismoidal", "trench",
                               "pavement", "curb_and_gutter", "rebar_weight", "formwork_area", "unit_convert", "cost_estimate"}
