"""Jurisdiction profiles for the six supported countries."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from ..calcs.common import ARIAError

SUPPORTED = ["PH", "AU", "CA", "US", "AE", "IT"]
PROFILE_DIR = Path(__file__).parent / "profiles"

NAMES = {
    "PHILIPPINES": "PH", "PHL": "PH", "AUSTRALIA": "AU", "AUS": "AU", "CANADA": "CA", "CAN": "CA",
    "UNITED STATES": "US", "USA": "US", "AMERICA": "US", "UAE": "AE", "UNITED ARAB EMIRATES": "AE",
    "DUBAI": "AE", "ABU DHABI": "AE", "ITALY": "IT", "ITA": "IT", "ITALIA": "IT",
}


def normalize_country(country) -> str:
    if country is None or not str(country).strip():
        raise ARIAError("missing country; supported: " + ", ".join(SUPPORTED))
    c = str(country).strip().upper()
    c = NAMES.get(c, c)
    if c not in SUPPORTED:
        raise ARIAError("unknown country; supported: " + ", ".join(SUPPORTED))
    return c


@lru_cache(maxsize=None)
def _load(code: str) -> dict:
    return json.loads((PROFILE_DIR / f"{code.lower()}.json").read_text(encoding="utf-8"))


REF_KEYS = ("id", "name", "issuer", "covers", "free", "url", "page_url", "note")


def get_profile(country) -> dict:
    from .catalog import CATALOG
    code = normalize_country(country)
    p = json.loads(json.dumps(_load(code)))  # a copy, callers may edit
    p["references"] = [{k: c.get(k, "") for k in REF_KEYS} for c in CATALOG if c["country"] == code]
    return p


def all_profiles() -> list[dict]:
    return [get_profile(c) for c in SUPPORTED]
