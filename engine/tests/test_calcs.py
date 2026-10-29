"""Unit tests for every calculation tool, including edge cases and bad inputs."""
import math
from decimal import Decimal

import pytest

from engine.calcs import ARIAError, CALC_TOOLS, run_tool
from engine.calcs.common import fmt, money, number, r3, to_decimal
from engine.calcs.units import convert_value, norm_unit, unit_convert


def err(tool, inp):
    with pytest.raises(ARIAError) as e:
        run_tool(tool, inp)
    return str(e.value)


# ------------------------------------------------------------ rounding helpers
class TestRounding:
    def test_half_up(self):
        assert r3(2.0005) == 2.001
        assert r3(0.0005) == 0.001
        assert r3(-1.2345) == -1.235
        assert r3(-0.0001) == 0.0

    def test_money(self):
        assert money(Decimal("35822.215")) == Decimal("35822.22")
        assert money(0.125) == Decimal("0.13")
        assert money("10") == Decimal("10.00")

    def test_to_decimal_bad(self):
        for bad in (None, True, "abc", float("inf")):
            with pytest.raises(ARIAError):
                to_decimal(bad, "x")

    def test_number(self):
        assert number({}, "q", 5) == 5
        with pytest.raises(ARIAError):
            number({}, "q", required=True)
        with pytest.raises(ARIAError):
            number({"q": "x"}, "q")
        with pytest.raises(ARIAError):
            number({"q": True}, "q")
        with pytest.raises(ARIAError):
            number({"q": 1.5}, "q", integer=True)
        with pytest.raises(ARIAError):
            number({"q": 0}, "q", minimum=1)
        with pytest.raises(ARIAError):
            number({"q": float("nan")}, "q")

    def test_fmt(self):
        assert fmt(6.0) == "6"
        assert fmt(0.15) == "0.15"
        assert fmt(1234.5, 2) == "1,234.50"
        assert fmt(Decimal("5")) == "5.00"
        assert fmt("x") == "x"


# ------------------------------------------------------------ units
class TestUnits:
    def test_basic(self):
        assert r3(convert_value(1, "ft", "m")) == 0.305
        assert convert_value(1, "in", "mm") == pytest.approx(25.4)
        assert convert_value(1, "lb", "kg") == pytest.approx(0.45359237)
        assert convert_value(27, "ft3", "yd3") == pytest.approx(1)
        assert convert_value(1, "m2", "ft2") == pytest.approx(10.7639104)
        assert convert_value(1, "kg/m", "lb/ft") == pytest.approx(0.671969, rel=1e-6)

    def test_aliases(self):
        assert norm_unit("m³") == "m3"
        assert norm_unit("cu yd") == "yd3"
        assert norm_unit("Feet") == "ft"
        assert norm_unit("M") == "m"

    def test_bad_units(self):
        with pytest.raises(ARIAError, match="unknown unit"):
            norm_unit("furlong")
        with pytest.raises(ARIAError, match="missing unit"):
            norm_unit("")
        with pytest.raises(ARIAError, match="cannot convert length to area"):
            convert_value(1, "m", "m2")

    def test_tool(self):
        r = unit_convert({"value": 3.78, "from": "m3", "to": "yd3"})
        assert r["values"]["value"] == 4.944  # BT-04
        assert r["formula"] and r["steps"]
        assert unit_convert({"conversions": [{"value": 1, "from": "m", "to": "ft"}]})["batch"][0]["values"]["value"] == 3.281

    def test_tool_errors(self):
        assert "missing value" in err("unit_convert", {"from": "m", "to": "ft"})
        assert "must be a number" in err("unit_convert", {"value": "x", "from": "m", "to": "ft"})
        assert "cannot convert mass to length" in err("unit_convert", {"value": 1, "from": "kg", "to": "m"})
        with pytest.raises(ARIAError):
            unit_convert("bad")


# ------------------------------------------------------------ concrete
class TestConcrete:
    def test_beam_and_wall(self):
        b = run_tool("concrete_volume", {"element": "beam", "length_m": 5, "width_mm": 300, "depth_mm": 500, "qty": 2})
        assert b["values"]["net_volume_m3"] == 1.5
        assert any("mm" in c for c in b["conversions"])
        w = run_tool("concrete_volume", {"element": "walls", "length": "10 m", "height": "3 m", "thickness": "200 mm"})
        assert w["values"]["net_volume_m3"] == 6.0

    def test_circular_column(self):
        c = run_tool("concrete_volume", {"element": "column", "diameter": "0.5 m", "height_m": 3})
        assert c["values"]["net_volume_m3"] == r3(math.pi / 4 * 0.25 * 3)

    def test_value_unit_object(self):
        r = run_tool("concrete_volume", {"element": "slab", "length": {"value": 6, "unit": "m"},
                                         "width": "4 m", "thickness": "150 mm", "waste_pct": 5})
        assert r["values"]["volume_with_waste_m3"] == 3.78

    def test_mixed_units_metric(self):
        r = run_tool("concrete_volume", {"element": "slab", "length_ft": 10, "width_m": 3, "thickness_mm": 100})
        assert r["units"] == "metric"
        assert r["values"]["net_volume_m3"] == r3(3.048 * 3 * 0.1)

    def test_force_imperial(self):
        r = run_tool("concrete_volume", {"element": "slab", "units": "imperial", "length_m": 3, "width_m": 3, "thickness_mm": 100})
        assert r["units"] == "imperial"
        assert "net_volume_yd3" in r["values"]

    def test_estimate_line(self):
        r = run_tool("concrete_volume", {"element": "slab", "length_m": 6, "width_m": 4, "thickness_m": 0.15, "waste_pct": 5})
        assert r["estimate_lines"][0] == {"desc": "Concrete (slab)", "qty": 3.78, "unit": "m3", "price_code": "CON-01"}

    @pytest.mark.parametrize("inp,msg", [
        ({"element": "dome", "length_m": 1}, "unknown element"),
        ({"element": "slab", "length_m": 6, "width_m": 4}, "missing thickness"),
        ({"element": "slab", "length": 6, "width_m": 4, "thickness_m": 0.1}, "missing unit for length"),
        ({"element": "slab", "length": "6", "width_m": 4, "thickness_m": 0.1}, "missing unit for length"),
        ({"element": "slab", "length": "abc m", "width_m": 4, "thickness_m": 0.1}, "must be a number with a unit"),
        ({"element": "slab", "length": {"value": 6}, "width_m": 4, "thickness_m": 0.1}, "missing unit for length"),
        ({"element": "slab", "length": {"unit": "m"}, "width_m": 4, "thickness_m": 0.1}, "missing value"),
        ({"element": "slab", "length": "6 kg", "width_m": 4, "thickness_m": 0.1}, "needs a length unit"),
        ({"element": "slab", "length": "6 furlong", "width_m": 4, "thickness_m": 0.1}, "unknown unit"),
        ({"element": "slab", "length": "6 m2", "width_m": 4, "thickness_m": 0.1}, "needs a length unit"),
        ({"element": "slab", "length_m": 6, "width_m": 4, "thickness_m": 0.1, "qty": 0}, "qty must be at least 1"),
        ({"element": "slab", "length_m": 6, "width_m": 4, "thickness_m": 0.1, "waste_pct": -1}, "waste_pct"),
        ({"element": "slab", "length_m": 6, "width_m": 4, "thickness_m": 0.1, "waste_pct": 150}, "100 or less"),
        ({"element": "slab", "length_m": 6, "width_m": 4, "thickness_m": 0.1, "units": "cubits"}, "metric' or 'imperial"),
        ({"element": "slab", "length_m": "x", "width_m": 4, "thickness_m": 0.1}, "must be a number"),
    ])
    def test_errors(self, inp, msg):
        assert msg in err("concrete_volume", inp)


# ------------------------------------------------------------ earthworks
class TestEarthworks:
    def test_sample_csv_sections(self):
        r = run_tool("earthworks_average_end_area", {
            "stations": [0, 20, 40, 60, 80, 100], "station_unit": "m",
            "cut_areas": [12.5, 15.0, 9.5, 0.0, 3.2, 7.8], "fill_areas": [0.0, 2.0, 4.0, 6.5, 4.1, 1.0], "area_unit": "m2"})
        v = r["values"]
        assert v["cut_volume_m3"] == 615 + 32 + 110
        assert v["fill_volume_m3"] == 185 + 106 + 51
        assert v["net_type"] == "cut"
        assert len(v["segments"]) == 5

    def test_fill_only_and_net_fill(self):
        r = run_tool("earthworks_average_end_area", {"stations_m": [0, 10], "fill_areas_m2": [2, 4]})
        assert r["values"]["fill_volume_m3"] == 30 and r["values"]["net_type"] == "fill"
        assert r["values"]["net_m3"] == 30

    def test_balanced(self):
        r = run_tool("earthworks_average_end_area", {"stations_m": [0, 10], "cut_areas_m2": [1, 1], "fill_areas_m2": [1, 1]})
        assert r["values"]["net_type"] == "balanced"
        assert r["estimate_lines"] and all(e["qty"] > 0 for e in r["estimate_lines"])

    def test_imperial(self):
        r = run_tool("earthworks_average_end_area", {"stations_ft": [0, 100], "cut_areas_ft2": [27, 27]})
        assert r["values"]["cut_volume_yd3"] == 100
        assert r["units"] == "imperial"

    def test_converted(self):
        r = run_tool("earthworks_average_end_area", {"units": "metric", "stations_ft": [0, 100], "cut_areas_ft2": [10, 10]})
        assert r["conversions"]
        assert r["values"]["cut_volume_m3"] == r3(100 * 0.3048 * 10 * 0.3048 ** 2)
        r2 = run_tool("earthworks_average_end_area", {"units": "imperial", "stations_m": [0, 10], "cut_areas_m2": [1, 1], "fill_areas_m2": [1, 2]})
        assert len(r2["conversions"]) == 3

    @pytest.mark.parametrize("inp,msg", [
        ({"cut_areas_m2": [1, 2]}, "missing stations"),
        ({"stations_m": [0, 10]}, "missing cut_areas and fill_areas"),
        ({"stations_m": [0], "cut_areas_m2": [1]}, "at least 2 stations"),
        ({"stations": [0, 10], "cut_areas_m2": [1, 2]}, "missing unit for stations"),
        ({"stations": [0, 10], "station_unit": "km", "cut_areas_m2": [1, 2]}, "must be one of"),
        ({"stations_m": [0, 10], "cut_areas_m2": [1, -2]}, "must not be negative"),
        ({"stations_m": "0,10", "cut_areas_m2": [1, 2]}, "list of numbers"),
        ({"stations_m": [0, 10], "cut_areas_m2": [1, 2], "units": "x"}, "metric' or 'imperial"),
        ({"stations_m": [0, 10], "fill_areas_m2": [1, 2, 3]}, "count do not match"),
    ])
    def test_errors(self, inp, msg):
        assert msg in err("earthworks_average_end_area", inp)

    def test_prismoidal(self):
        r = run_tool("earthworks_prismoidal", {"length": "40 m", "area_start": "12.5 m2", "area_mid": "15 m2", "area_end": "0 m2"})
        assert r["values"]["volume_m3"] == r3(40 / 6 * (12.5 + 60))
        ri = run_tool("earthworks_prismoidal", {"length_ft": 60, "area_start_ft2": 27, "area_mid_ft2": 27, "area_end_ft2": 27})
        assert ri["values"]["volume_yd3"] == 60
        assert "missing area_mid" in err("earthworks_prismoidal", {"length_m": 1, "area_start_m2": 1, "area_end_m2": 1})
        assert "negative" in err("earthworks_prismoidal", {"length_m": 1, "area_start_m2": -1, "area_mid_m2": 1, "area_end_m2": 1})


# ------------------------------------------------------------ trench
class TestTrench:
    def test_bedding(self):
        r = run_tool("trench", {"length_m": 50, "width_m": 0.9, "depth_m": 1.5, "pipe_outer_diameter_mm": 600, "bedding_thickness_mm": 150})
        v = r["values"]
        assert v["bedding_m3"] == 6.75
        assert v["backfill_m3"] == r3(67.5 - math.pi / 4 * 0.36 * 50 - 6.75)
        codes = [e["price_code"] for e in r["estimate_lines"]]
        assert codes == ["EXC-01", "EMB-01", "PIP-01"]

    def test_no_pipe(self):
        r = run_tool("trench", {"length_m": 10, "width_m": 1, "depth_m": 1})
        assert r["values"]["backfill_m3"] == 10
        assert all(e["price_code"] != "PIP-01" for e in r["estimate_lines"])

    def test_imperial(self):
        r = run_tool("trench", {"length_ft": 100, "width_ft": 3, "depth_ft": 4.5, "pipe_outer_diameter_in": 24})
        assert r["values"]["excavation_yd3"] == r3(1350 / 27)
        assert r["estimate_lines"][-1]["unit"] == "lf"

    @pytest.mark.parametrize("inp,msg", [
        ({"length_m": 10, "width_m": 0.5, "depth_m": 1, "pipe_outer_diameter_m": 0.6}, "larger than the trench width"),
        ({"length_m": 10, "width_m": 1, "depth_m": 0.5, "pipe_outer_diameter_m": 0.6}, "deeper than the trench"),
        ({"length_m": 10, "width_m": 1, "depth_m": 1, "bedding_thickness_m": -0.1}, "must not be negative"),
        ({"length_m": 10, "width_m": 1}, "missing depth"),
    ])
    def test_errors(self, inp, msg):
        assert msg in err("trench", inp)


# ------------------------------------------------------------ pavement / curb
class TestPavementCurb:
    def test_asphalt_density(self):
        r = run_tool("pavement", {"material": "asphalt", "length_m": 100, "width_m": 6, "pavement_thickness_mm": 50,
                                  "asphalt_density_t_per_m3": 2.35})
        assert r["values"]["asphalt_mass_t"] == r3(30 * 2.35)
        assert r["values"]["base_course_volume_m3"] == 0
        assert [e["price_code"] for e in r["estimate_lines"]] == ["ASP-01"]

    def test_imperial(self):
        r = run_tool("pavement", {"length_ft": 300, "width_ft": 20, "pavement_thickness_in": 8, "base_course_thickness_in": 6})
        v = r["values"]
        assert v["area_ft2"] == 6000 and v["pavement_volume_ft3"] == 4000
        assert v["base_course_volume_yd3"] == r3(3000 / 27)

    def test_pavement_errors(self):
        assert "material" in err("pavement", {"material": "gravel", "length_m": 1, "width_m": 1, "pavement_thickness_m": 1})
        assert "missing pavement thickness" in err("pavement", {"length_m": 1, "width_m": 1})

    def test_curb(self):
        assert run_tool("curb_and_gutter", {"road_length": "100 m", "sides": 1})["values"]["total_length_lm"] == 100
        assert run_tool("curb_and_gutter", {"road_length_ft": 328})["values"]["total_length_lf"] == 656
        assert "sides must be 1 or 2" in err("curb_and_gutter", {"road_length_m": 100, "sides": 3})
        assert "greater than zero" in err("curb_and_gutter", {"road_length_m": 0})


# ------------------------------------------------------------ rebar
class TestRebar:
    def test_imperial_bars(self):
        r = run_tool("rebar_weight", {"bars": [{"bar_size": "#4", "count": 10, "length_ft": 20}]})
        assert r["units"] == "imperial"
        assert r["values"]["total_weight_lb"] == r3(0.668 * 200)
        assert r["values"]["lines"][0]["bar_size"] == "#4"

    def test_ca_metric(self):
        r = run_tool("rebar_weight", {"bars": [{"bar_size": "15m", "count": 4, "length_m": 10}]})
        assert r["values"]["total_weight_kg"] == r3(1.570 * 40)

    def test_mixed_metric_output(self):
        r = run_tool("rebar_weight", {"units": "metric", "bars": [{"bar_size": "#5", "count": 2, "length_ft": 10},
                                                                    {"diameter_mm": 10, "count": 1, "length_mm": 6000}]})
        assert r["conversions"]
        expected = 1.043 / 0.6719689751395067 * 2 * 3.048 + 100 / 162 * 6
        assert r["values"]["total_weight_kg"] == r3(expected)

    def test_metric_to_imperial(self):
        r = run_tool("rebar_weight", {"units": "imperial", "bars": [{"diameter_mm": 16, "count": 1, "length_m": 1}]})
        assert r["values"]["total_weight_lb"] == r3(256 / 162 * 0.6719689751395067 / 0.3048)

    @pytest.mark.parametrize("inp,msg", [
        ({}, "missing bars"),
        ({"bars": []}, "missing bars"),
        ({"bars": ["x"]}, "must be an object"),
        ({"bars": [{"diameter_mm": 12, "length_m": 6}]}, "missing count"),
        ({"bars": [{"diameter_mm": 12, "count": 0, "length_m": 6}]}, "count must be at least 1"),
        ({"bars": [{"diameter_mm": 12, "count": 1}]}, "missing length"),
        ({"bars": [{"diameter_mm": 12, "count": 1, "length_m": -1}]}, "greater than zero"),
        ({"bars": [{"diameter_mm": 0, "count": 1, "length_m": 1}]}, "greater than zero"),
        ({"bars": [{"bar_size": "#99", "count": 1, "length_m": 1}]}, "bar_size"),
        ({"bars": [{"diameter_mm": 12, "count": 1, "length_m": 1}], "units": "x"}, "metric' or 'imperial"),
    ])
    def test_errors(self, inp, msg):
        assert msg in err("rebar_weight", inp)


# ------------------------------------------------------------ formwork
class TestFormwork:
    def test_elements(self):
        assert run_tool("formwork_area", {"element": "slab", "length_m": 6, "width_m": 4, "thickness_m": 0.15,
                                          "include_edges": False})["values"]["total_m2"] == 24
        b = run_tool("formwork_area", {"element": "beam", "length_m": 5, "width_m": 0.3, "depth_m": 0.5})
        assert b["values"]["total_m2"] == 1.5 + 5
        c = run_tool("formwork_area", {"element": "column", "length_m": 0.4, "width_m": 0.4, "height_m": 3, "qty": 8})
        assert c["values"]["total_m2"] == r3(4.8 * 8) and c["values"]["soffit_m2"] == 0
        w = run_tool("formwork_area", {"element": "wall", "length_m": 10, "height_m": 3, "thickness_m": 0.2})
        assert w["values"]["total_m2"] == 61.2
        w2 = run_tool("formwork_area", {"element": "wall", "length_m": 10, "height_m": 3, "thickness_m": 0.2, "include_edges": False})
        assert w2["values"]["total_m2"] == 60
        f = run_tool("formwork_area", {"element": "footing", "length_m": 1.5, "width_m": 1.5, "thickness_m": 0.4, "qty": 12})
        assert f["values"]["total_m2"] == r3(2.4 * 12)

    def test_imperial(self):
        r = run_tool("formwork_area", {"element": "slab", "length_ft": 20, "width_ft": 15, "thickness_in": 6})
        assert r["values"]["total_ft2"] == 300 + 35

    def test_errors(self):
        assert "unknown element" in err("formwork_area", {"element": "roof"})
        assert "missing width" in err("formwork_area", {"element": "slab", "length_m": 1, "thickness_m": 1})


# ------------------------------------------------------------ estimate
class TestEstimate:
    base = {"country": "PH", "contingency_pct": 0, "items": [{"desc": "A", "qty": 1, "unit": "m3", "unit_price": 100}]}

    def test_defaults_from_profile(self):
        r = run_tool("cost_estimate", {"country": "ph", "items": [{"desc": "A", "qty": 2, "unit": "m3", "unit_price": 50}]})
        v = r["values"]
        assert v["currency"] == "PHP" and v["tax_name"] == "VAT" and v["tax_pct"] == 12
        assert v["total"] == 112.0

    def test_us_unit_conversion(self):
        # concrete quantity in m3, US price per yd3 -> converted and shown
        r = run_tool("cost_estimate", {"country": "US", "items": [
            {"desc": "Concrete", "qty": 3.78, "unit": "m3", "unit_price": 165, "price_unit": "yd3"}]})
        ln = r["values"]["lines"][0]
        assert ln["qty"] == 4.944 and ln["unit"] == "yd3"
        assert ln["amount"] == float(money(Decimal("4.944") * 165))
        assert "m³" in ln["conversion"] and r["conversions"]
        assert r["values"]["tax"] == 0

    def test_country_name(self):
        assert run_tool("cost_estimate", {**self.base, "country": "UAE"})["values"]["country"] == "AE"

    def test_currency_note(self):
        r = run_tool("cost_estimate", {**self.base, "currency": "usd"})
        assert any("differs" in n for n in r["notes"])

    @pytest.mark.parametrize("patch,msg", [
        ({"country": None}, "missing country"),
        ({"items": []}, "no items"),
        ({"items": "x"}, "no items"),
        ({"contingency_pct": -1}, "contingency_pct"),
        ({"tax_pct": 120}, "tax_pct"),
        ({"items": ["x"]}, "must be an object"),
        ({"items": [{"desc": "A", "qty": 0, "unit": "m3", "unit_price": 1}]}, "greater than zero"),
        ({"items": [{"desc": "A", "qty": 1, "unit_price": 1}]}, "missing unit"),
        ({"items": [{"desc": "A", "qty": 1, "unit": "m3"}]}, "missing unit price"),
        ({"items": [{"desc": "A", "qty": 1, "unit": "m3", "unit_price": -1}]}, "negative"),
        ({"items": [{"desc": "A", "qty": 1, "unit": "m3", "unit_price": 1, "price_unit": "kg"}]}, "cannot convert volume to mass"),
        ({"items": [{"desc": "A", "qty": "x", "unit": "m3", "unit_price": 1}]}, "must be a number"),
    ])
    def test_errors(self, patch, msg):
        assert msg in err("cost_estimate", {**self.base, **patch})


# ------------------------------------------------------------ registry
def test_registry():
    assert len(CALC_TOOLS) == 10  # 9 tools; earthworks has two methods
    for name, t in CALC_TOOLS.items():
        assert t["description"] and t["schema"]["type"] == "object" and callable(t["func"])
    assert "unknown tool" in err("nope", {})
    assert "must be an object" in err("concrete_volume", "x")
    assert "unknown element" in err("concrete_volume", None)
