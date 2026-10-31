"""Load the engineering playbook (engine/playbook/*.yaml).

The playbook is data, not code: work breakdown templates, typical defaults per finish level, rules of thumb,
labor productivity, SAMPLE rates, fee ranges, benchmark ratios and code-check quotes. Every value is labeled
"TYPICAL — confirm with your engineer".

An edited copy in <data folder>/playbook/<file>.yaml wins over the shipped file (so the installed app can be tuned
without touching program files).
"""
from __future__ import annotations

import copy
from pathlib import Path

import yaml

from ..calcs.common import ARIAError
from ..codes.profiles import SUPPORTED, normalize_country
from ..paths import RES, data_dir

LABEL = "TYPICAL — confirm with your engineer"
PLAYBOOK_DIR = RES / "engine" / "playbook"
_cache: dict[str, tuple[float, dict]] = {}


def _dirs() -> list[Path]:
    return [data_dir() / "playbook", PLAYBOOK_DIR]


def _load(name: str) -> dict:
    for d in _dirs():
        p = d / f"{name}.yaml"
        if p.is_file():
            mt = p.stat().st_mtime
            key = str(p)
            if key not in _cache or _cache[key][0] != mt:
                try:
                    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
                except yaml.YAMLError as e:
                    raise ARIAError(f"playbook file {p.name} has a format error: {e}")
                _cache[key] = (mt, data)
            return copy.deepcopy(_cache[key][1])
    raise ARIAError(f"playbook file {name}.yaml not found")


def common() -> dict:
    return _load("common")


def country(code) -> dict:
    c = normalize_country(code)
    pb = _load(c.lower())
    if pb.get("country") != c:
        raise ARIAError(f"playbook {c.lower()}.yaml is for {pb.get('country')}, not {c}")
    return pb


def experience() -> dict:
    return _load("experience")


def phases() -> list[dict]:
    return common()["phases"]


def template(name: str) -> dict:
    t = common()["templates"].get(name)
    if not t:
        raise ARIAError(f"unknown work breakdown template '{name}'; known: {', '.join(common()['templates'])}")
    return t


def summary(code) -> dict:
    """What the app shows on the House page for one country."""
    pb = country(code)
    sysid = pb["default_system"]
    return {"country": pb["country"], "name": pb["name"], "currency": pb["currency"], "units": pb["units"],
            "label": LABEL, "default_system": sysid,
            "systems": {k: v["name"] for k, v in pb["systems"].items()},
            "system_notes": pb["systems"][sysid].get("notes", []),
            "tiers": {k: {"label": v["label"], "includes": v["includes"]} for k, v in pb["tiers"].items()
                      if k in ("economy", "standard", "premium")},
            "markups": pb["markups"], "fees": pb["fees"], "defaults": pb["defaults"],
            "labor_rates": pb["labor"]["rates"], "labor_rate_basis": pb["labor"]["rate_basis"],
            "risks": pb.get("risks", [])}


__all__ = ["LABEL", "SUPPORTED", "common", "country", "experience", "phases", "template", "summary"]
