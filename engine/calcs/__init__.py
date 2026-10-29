"""Calculation tools. Each tool is a plugin: name -> function + description + input schema.

New tools are added by appending to CALC_TOOLS (Stage 4 can add PC-control tools the same way).
"""
from __future__ import annotations

from .civil import curb_and_gutter, formwork_area, pavement, trench
from .common import ARIAError
from .concrete import concrete_volume
from .earthworks import earthworks_average_end_area, earthworks_prismoidal
from .estimate import cost_estimate
from .rebar import rebar_weight
from .units import unit_convert

DIM = {"type": "string", "description": "Value with unit, e.g. '6 m', '150 mm', '20 ft', '6 in'"}
UNITS = {"type": "string", "enum": ["metric", "imperial"], "description": "Unit system for results"}

CALC_TOOLS: dict[str, dict] = {
    "concrete_volume": {
        "func": concrete_volume,
        "label": "Concrete volume",
        "description": "Concrete volume for a slab, footing, column (rectangular or circular), beam or wall, with quantity and waste %.",
        "schema": {"type": "object", "properties": {
            "element": {"type": "string", "enum": ["slab", "footing", "column", "beam", "wall"]},
            "shape": {"type": "string", "enum": ["rectangular", "circular"], "description": "columns only"},
            "length": DIM, "width": DIM, "thickness": DIM, "height": DIM, "depth": DIM,
            "diameter": {**DIM, "description": "circular column diameter with unit"},
            "qty": {"type": "integer", "minimum": 1}, "waste_pct": {"type": "number", "minimum": 0},
            "units": UNITS}, "required": ["element"]},
    },
    "earthworks_average_end_area": {
        "func": earthworks_average_end_area,
        "label": "Earthworks (average end area)",
        "description": "Cut and fill volumes between cross-sections by the average end area method.",
        "schema": {"type": "object", "properties": {
            "stations": {"type": "array", "items": {"type": "number"}, "description": "chainages in increasing order"},
            "station_unit": {"type": "string", "enum": ["m", "ft"]},
            "cut_areas": {"type": "array", "items": {"type": "number"}},
            "fill_areas": {"type": "array", "items": {"type": "number"}},
            "area_unit": {"type": "string", "enum": ["m2", "ft2"]}},
            "required": ["stations", "station_unit", "area_unit"]},
    },
    "earthworks_prismoidal": {
        "func": earthworks_prismoidal,
        "label": "Earthworks (prismoidal)",
        "description": "Volume between two end sections with a mid-section, by the prismoidal formula.",
        "schema": {"type": "object", "properties": {
            "length": DIM,
            "area_start": {"type": "string", "description": "area with unit, e.g. '12.5 m2'"},
            "area_mid": {"type": "string", "description": "area at mid-length with unit"},
            "area_end": {"type": "string", "description": "area with unit"}},
            "required": ["length", "area_start", "area_mid", "area_end"]},
    },
    "trench": {
        "func": trench,
        "label": "Trench",
        "description": "Trench excavation, pipe displacement, bedding and backfill volumes.",
        "schema": {"type": "object", "properties": {
            "length": DIM, "width": DIM, "depth": DIM,
            "pipe_outer_diameter": DIM, "bedding_thickness": DIM, "units": UNITS},
            "required": ["length", "width", "depth"]},
    },
    "pavement": {
        "func": pavement,
        "label": "Road pavement",
        "description": "Road pavement area, concrete or asphalt layer volume and base course volume.",
        "schema": {"type": "object", "properties": {
            "material": {"type": "string", "enum": ["concrete", "asphalt"]},
            "length": DIM, "width": DIM, "pavement_thickness": DIM, "base_course_thickness": DIM,
            "asphalt_density_t_per_m3": {"type": "number"}, "units": UNITS},
            "required": ["length", "width", "pavement_thickness"]},
    },
    "curb_and_gutter": {
        "func": curb_and_gutter,
        "label": "Curb and gutter",
        "description": "Linear length of curb and gutter on one or both sides of a road.",
        "schema": {"type": "object", "properties": {
            "road_length": DIM, "sides": {"type": "integer", "enum": [1, 2]}, "units": UNITS},
            "required": ["road_length"]},
    },
    "rebar_weight": {
        "func": rebar_weight,
        "label": "Rebar weight",
        "description": "Reinforcing bar weight. Metric: d²/162 kg/m. Imperial #3–#11 and Canadian 10M–35M supported.",
        "schema": {"type": "object", "properties": {
            "bars": {"type": "array", "items": {"type": "object", "properties": {
                "diameter_mm": {"type": "number"}, "bar_size": {"type": "string", "description": "#3..#11 or 10M..35M"},
                "count": {"type": "integer"}, "length_m": {"type": "number"}, "length_ft": {"type": "number"},
                "length_mm": {"type": "number"}},
                "required": ["count"]}},
            "units": UNITS}, "required": ["bars"]},
    },
    "formwork_area": {
        "func": formwork_area,
        "label": "Formwork area",
        "description": "Formwork contact area: soffit plus edges or sides, for slab, beam, column, wall or footing.",
        "schema": {"type": "object", "properties": {
            "element": {"type": "string", "enum": ["slab", "beam", "column", "wall", "footing"]},
            "length": DIM, "width": DIM, "thickness": DIM, "height": DIM, "depth": DIM,
            "qty": {"type": "integer", "minimum": 1}, "include_edges": {"type": "boolean"}, "units": UNITS},
            "required": ["element"]},
    },
    "unit_convert": {
        "func": unit_convert,
        "label": "Unit conversion",
        "description": "Convert a value between units: m, mm, ft, in, yd, m2, ft2, m3, ft3, yd3, kg, lb, t.",
        "schema": {"type": "object", "properties": {
            "value": {"type": "number"}, "from": {"type": "string"}, "to": {"type": "string"}},
            "required": ["value", "from", "to"]},
    },
    "cost_estimate": {
        "func": cost_estimate,
        "label": "Cost estimate",
        "description": "Cost estimate from items (qty × unit price), contingency % and tax % for a country.",
        "schema": {"type": "object", "properties": {
            "country": {"type": "string", "enum": ["PH", "AU", "CA", "US", "AE", "IT"]},
            "currency": {"type": "string"}, "contingency_pct": {"type": "number"},
            "tax_name": {"type": "string"}, "tax_pct": {"type": "number"},
            "items": {"type": "array", "items": {"type": "object", "properties": {
                "desc": {"type": "string"}, "qty": {"type": "number"}, "unit": {"type": "string"},
                "unit_price": {"type": "number"}, "price_unit": {"type": "string"}},
                "required": ["desc", "qty", "unit", "unit_price"]}}},
            "required": ["country", "items"]},
    },
}


def run_tool(name: str, inp) -> dict:
    if name not in CALC_TOOLS:
        raise ARIAError(f"unknown tool '{name}'")
    if inp is None:
        inp = {}
    if not isinstance(inp, (dict, list)):
        raise ARIAError("input must be an object")
    return CALC_TOOLS[name]["func"](inp)


__all__ = ["CALC_TOOLS", "run_tool", "ARIAError"]
