"""Lessons log: corrections from Ken or an engineer, saved and applied to the next similar estimate.

A lesson is saved in <data folder>/lessons/lessons.json (user data, on E: for the installed app, never on GitHub).
Kinds:
  assumption  {path: "footing.l", value: 1.5}            -> replaces the typical value
  price       {code: "chb150", unit_price: 1400}         -> replaces the SAMPLE price of one item
  playbook    {path: "labor.rates.mason", value: 900}    -> replaces one playbook value (rate, factor, range)
  add_item    {item: {code, desc, unit, unit_price, qty, phase, trade}}  -> adds a missing scope item
  remove_item {code: "shower_glass"}                     -> leaves an item out
Each lesson has: id, country, building_type (bungalow / two_storey / any), finish (or any), reason, enabled.
The answer shows "Applied lesson: <reason>" for every lesson used.
"""
from __future__ import annotations

import datetime as dt
import json
import threading
import uuid
from pathlib import Path

from ..calcs.common import ARIAError, to_decimal
from ..codes.profiles import normalize_country
from ..paths import data_dir

KINDS = ("assumption", "price", "playbook", "add_item", "remove_item")
BTYPES = ("bungalow", "two_storey", "any")
_lock = threading.RLock()


def path() -> Path:
    d = data_dir() / "lessons"
    d.mkdir(parents=True, exist_ok=True)
    return d / "lessons.json"


def all_lessons() -> list[dict]:
    p = path()
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        raise ARIAError(f"the lessons file is damaged: {p}")
    return data.get("lessons", [])


def _save(items: list[dict]):
    p = path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"lessons": items}, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def validate(ls: dict) -> dict:
    ls = dict(ls)
    kind = ls.get("kind")
    if kind not in KINDS:
        raise ARIAError(f"lesson kind must be one of: {', '.join(KINDS)}")
    ls["country"] = normalize_country(ls.get("country"))
    bt = ls.get("building_type") or "any"
    if bt not in BTYPES:
        raise ARIAError(f"building_type must be one of: {', '.join(BTYPES)}")
    ls["building_type"] = bt
    ls["finish"] = (ls.get("finish") or "any").lower()
    if ls["finish"] not in ("any", "economy", "standard", "premium"):
        raise ARIAError("finish must be any, economy, standard or premium")
    reason = str(ls.get("reason") or "").strip()
    if not reason:
        raise ARIAError("a lesson needs a reason (why the correction is right)")
    ls["reason"] = reason[:300]
    if kind in ("assumption", "playbook"):
        if not ls.get("path") or "value" not in ls:
            raise ARIAError("an assumption or playbook lesson needs a path and a value")
        if kind == "playbook" and str(ls["path"]).split(".")[0] in ("country", "code_checks", "label"):
            raise ARIAError("lessons cannot change the country, the label or the code-check quotes")
        if kind == "playbook":
            from . import playbook as pbm
            checked_playbook_value(pbm.country(ls["country"]), ls["path"], ls["value"])
        else:
            ls["value"] = _checked_assumption(ls["country"], ls["building_type"], ls["path"], ls["value"])
    elif kind == "price":
        if not ls.get("code"):
            raise ARIAError("a price lesson needs the item code")
        from . import playbook as pbm
        if ls["code"] not in {i["code"] for i in pbm.country(ls["country"])["items"]}:
            raise ARIAError(f"'{ls['code']}' is not a work item in the {ls['country']} playbook")
        v = to_decimal(ls.get("unit_price"), "unit_price")
        if v <= 0:
            raise ARIAError("unit price must be more than zero (to leave an item out, use a remove-item lesson)")
        from . import pricing
        top = 0
        for tier in ("economy", "standard", "premium"):
            try:
                top = max(top, to_decimal(pricing.load_prices(ls["country"], tier)[ls["code"]]["unit_price"], "p"))
            except (ARIAError, KeyError):
                pass
        if top and v > top * 10:
            raise ARIAError(f"unit price {v} is more than 10 times the usual price of '{ls['code']}' ({top}); "
                            "check for a typing mistake")
        ls["unit_price"] = str(v)
    elif kind == "add_item":
        it = ls.get("item") or {}
        for k in ("code", "desc", "unit", "unit_price"):
            if not it.get(k) and it.get(k) != 0:
                raise ARIAError(f"an added item needs '{k}'")
        it.setdefault("qty", 1)
        it.setdefault("phase", "fixtures")
        it.setdefault("trade", "architectural")
        if it["trade"] not in ("structure", "architectural", "mepf"):
            raise ARIAError("trade must be structure, architectural or mepf")
        from ..calcs.units import norm_unit
        norm_unit(str(it["unit"]))  # refuses an unknown unit now, not at pricing time
        if to_decimal(it["unit_price"], "unit_price") < 0 or to_decimal(it["qty"], "qty") < 0:
            raise ARIAError("price and quantity must not be negative")
        ls["item"] = it
    elif kind == "remove_item":
        if not ls.get("code"):
            raise ARIAError("a remove_item lesson needs the item code")
        from . import playbook as pbm
        if ls["code"] not in {i["code"] for i in pbm.country(ls["country"])["items"]}:
            raise ARIAError(f"'{ls['code']}' is not a work item in the {ls['country']} playbook")
    ls["enabled"] = bool(ls.get("enabled", True))
    return ls


def add(ls: dict) -> dict:
    ls = validate(ls)
    ls["id"] = uuid.uuid4().hex[:10]
    ls["created"] = dt.datetime.now().isoformat(timespec="seconds")
    with _lock:
        items = all_lessons()
        items.append(ls)
        _save(items)
    return ls


def update(lid: str, changes: dict) -> dict:
    with _lock:
        items = all_lessons()
        for i, ls in enumerate(items):
            if ls["id"] == lid:
                new = validate({**ls, **changes})
                new["id"], new["created"] = ls["id"], ls["created"]
                new["updated"] = dt.datetime.now().isoformat(timespec="seconds")
                items[i] = new
                _save(items)
                return new
    raise ARIAError(f"lesson not found: {lid}")


def delete(lid: str) -> bool:
    with _lock:
        items = all_lessons()
        keep = [x for x in items if x["id"] != lid]
        _save(keep)
    return len(keep) < len(items)


def matching(country: str, building_type: str, finish: str) -> list[dict]:
    """Enabled lessons for this country, building type and finish level (newest last, so it wins)."""
    cc = normalize_country(country)
    return [x for x in all_lessons() if x.get("enabled", True) and x["country"] == cc
            and x["building_type"] in (building_type, "any") and x.get("finish", "any") in (finish, "any")]


def describe(ls: dict) -> str:
    k = ls["kind"]
    if k in ("assumption", "playbook"):
        what = f"{ls['path']} = {ls['value']}"
    elif k == "price":
        what = f"price of {ls['code']} = {ls['unit_price']}"
    elif k == "add_item":
        what = f"added item '{ls['item']['desc']}'"
    else:
        what = f"left out item '{ls['code']}'"
    return f"Applied lesson: {ls['reason']} ({what})"


def _get(d: dict, dotted: str):
    cur = d
    for p in dotted.split("."):
        if not isinstance(cur, dict) or p not in cur:
            raise ARIAError(f"playbook has no '{dotted}'")
        cur = cur[p]
    return cur


def checked_playbook_value(pb: dict, dotted: str, value):
    """The new value must have the same kind as the old one; numbers must not be negative."""
    old = _get(pb, dotted)
    if isinstance(old, bool):
        if not isinstance(value, bool):
            raise ARIAError(f"{dotted} must be true or false")
        return value
    if isinstance(old, (int, float)):
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise ARIAError(f"{dotted} must be a number (got '{value}')")
        if v < 0 or v != v:
            raise ARIAError(f"{dotted} must not be negative")
        return v
    if isinstance(old, list):
        if not isinstance(value, list) or len(value) != len(old):
            raise ARIAError(f"{dotted} must be a list of {len(old)} values")
        return [checked_playbook_value({"x": o}, "x", nv) for o, nv in zip(old, value)]
    if isinstance(old, dict):
        raise ARIAError(f"{dotted} is a group; give the full path of one value")
    return str(value)


def _checked_assumption(country: str, building_type: str, path: str, value):
    """The path must be a real assumption for this country and building type, and the value must pass its check."""
    from .assume import build
    st = 2 if building_type == "two_storey" else 1
    probe = build({"country": country, "length": 10, "width": 10, "storeys": st})
    entry = next((e for e in probe["entries"] if e["path"] == path), None)
    if entry is None:
        raise ARIAError(f"'{path}' is not an assumption ARIA uses for {country} houses")
    old = entry["value"]
    if isinstance(old, (int, float)) and not isinstance(old, bool):
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise ARIAError(f"{path} must be a number (got '{value}')")
        if v <= 0 and not any(path.endswith(z) for z in ("overhang", "slope_deg", "openings", "_pct", "lintels")):
            raise ARIAError(f"{path} must be greater than zero")
        if v < 0:
            raise ARIAError(f"{path} must not be negative")
        if isinstance(old, int) and not v.is_integer():
            raise ARIAError(f"{path} must be a whole number")
        build({"country": country, "length": 10, "width": 10, "storeys": st}, {path: int(v) if isinstance(old, int) else v})
        return int(v) if isinstance(old, int) else v
    return value


def set_path(d: dict, dotted: str, value):
    cur = d
    parts = dotted.split(".")
    for p in parts[:-1]:
        if not isinstance(cur, dict) or p not in cur:
            raise ARIAError(f"playbook has no '{dotted}'")
        cur = cur[p]
    if not isinstance(cur, dict) or parts[-1] not in cur:
        raise ARIAError(f"playbook has no '{dotted}'")
    cur[parts[-1]] = value


__all__ = ["add", "update", "delete", "all_lessons", "matching", "describe", "validate", "set_path", "KINDS"]
