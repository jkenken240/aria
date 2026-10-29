"""SQLite storage: projects, unit prices, settings (and schedules for Stage 3)."""
from __future__ import annotations

import csv
import datetime as dt
import json
import sqlite3
import threading
import uuid
from pathlib import Path

from .calcs.common import ARIAError, to_decimal
from .calcs.units import norm_unit
from .codes.profiles import SUPPORTED, normalize_country
from .paths import SAMPLE_DIR, data_dir

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, country TEXT NOT NULL, units TEXT NOT NULL,
  data TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS unit_prices (
  country TEXT NOT NULL, currency TEXT NOT NULL, item_code TEXT NOT NULL, description TEXT NOT NULL,
  unit TEXT NOT NULL, unit_price TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (country, item_code));
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- Stage 3 (memory / alerts): schedules per project. Not used in Stage 1.
CREATE TABLE IF NOT EXISTS schedules (
  id TEXT PRIMARY KEY, project_id TEXT, title TEXT NOT NULL, due_at TEXT, note TEXT,
  created TEXT NOT NULL);
"""

DEFAULT_SETTINGS = {"default_country": "", "default_units": "metric", "brain": "auto", "theme": "light"}


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


class DB:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else data_dir() / "aria.db"
        self.con = sqlite3.connect(self.path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        with _lock:
            self.con.executescript(SCHEMA)
            if not self.con.execute("SELECT 1 FROM unit_prices LIMIT 1").fetchone():
                self.load_sample_prices()

    def close(self):
        try:
            self.con.close()
        except Exception:  # noqa: BLE001
            pass

    def __del__(self):
        self.close()

    # ------------------------------------------------------------ prices
    def load_sample_prices(self, path: Path | None = None) -> int:
        """Reset prices to the sample files (Ken's sample + ARIA-generated extras such as asphalt)."""
        paths = [path] if path else [SAMPLE_DIR / "unit_prices_sample.csv", SAMPLE_DIR / "unit_prices_extra_sample.csv"]
        rows = []
        for p in paths:
            if p.exists():
                rows += list(csv.DictReader(p.read_text(encoding="utf-8-sig").splitlines()))
        with _lock, self.con:
            self.con.execute("DELETE FROM unit_prices")
            for r in rows:
                self.con.execute("INSERT OR REPLACE INTO unit_prices VALUES (?,?,?,?,?,?,?)",
                                 (r["country"], r["currency"], r["item_code"], r["description"], norm_unit(r["unit"]),
                                  r["unit_price"], r.get("note") or "SAMPLE - not market rates"))
        return len(rows)

    def prices(self, country: str) -> list[dict]:
        c = normalize_country(country)
        with _lock:
            rows = self.con.execute("SELECT * FROM unit_prices WHERE country=? ORDER BY item_code", (c,)).fetchall()
        return [{**dict(r), "unit_price": float(r["unit_price"]), "unit_price_str": r["unit_price"]} for r in rows]

    def price(self, country: str, code: str) -> dict | None:
        c = normalize_country(country)
        with _lock:
            r = self.con.execute("SELECT * FROM unit_prices WHERE country=? AND item_code=?", (c, code)).fetchone()
        return {**dict(r), "unit_price": float(r["unit_price"]), "unit_price_str": r["unit_price"]} if r else None

    def set_price(self, country: str, item: dict) -> dict:
        c = normalize_country(country)
        code = str(item.get("item_code", "")).strip().upper()
        if not code:
            raise ARIAError("missing item_code")
        desc = str(item.get("description", "")).strip()
        if not desc:
            raise ARIAError("missing description")
        unit = norm_unit(item.get("unit", ""))
        price = to_decimal(item.get("unit_price"), "unit_price")
        if price < 0:
            raise ARIAError("unit price must not be negative")
        from .codes.profiles import get_profile
        cur = item.get("currency") or get_profile(c)["currency"]
        note = item.get("note")
        if note is None:
            old = self.price(c, code)
            note = "edited by user" if old else "added by user"
        with _lock, self.con:
            self.con.execute("INSERT OR REPLACE INTO unit_prices VALUES (?,?,?,?,?,?,?)",
                             (c, cur, code, desc, unit, str(price), note))
        return self.price(c, code)

    def delete_price(self, country: str, code: str) -> bool:
        c = normalize_country(country)
        with _lock, self.con:
            n = self.con.execute("DELETE FROM unit_prices WHERE country=? AND item_code=?", (c, code)).rowcount
        return n > 0

    # ------------------------------------------------------------ projects
    def create_project(self, name: str, country: str, units: str = "", data: dict | None = None) -> dict:
        if not name or not str(name).strip():
            raise ARIAError("project name is required")
        c = normalize_country(country)
        from .codes.profiles import get_profile
        units = units or get_profile(c)["default_units"]
        if units not in ("metric", "imperial"):
            raise ARIAError("units must be 'metric' or 'imperial'")
        pid = uuid.uuid4().hex[:12]
        data = data or {"results": [], "estimate": {"contingency_pct": 10}, "notes": ""}
        t = now()
        with _lock, self.con:
            self.con.execute("INSERT INTO projects VALUES (?,?,?,?,?,?,?)",
                             (pid, str(name).strip(), c, units, json.dumps(data), t, t))
        return self.get_project(pid)

    def get_project(self, pid: str) -> dict:
        with _lock:
            r = self.con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if not r:
            raise ARIAError(f"project not found: {pid}")
        d = dict(r)
        d["data"] = json.loads(d["data"])
        return d

    def list_projects(self) -> list[dict]:
        with _lock:
            rows = self.con.execute("SELECT id,name,country,units,created,updated FROM projects ORDER BY updated DESC").fetchall()
        return [dict(r) for r in rows]

    def update_project(self, pid: str, **changes) -> dict:
        p = self.get_project(pid)
        if "name" in changes and changes["name"] is not None:
            if not str(changes["name"]).strip():
                raise ARIAError("project name is required")
            p["name"] = str(changes["name"]).strip()
        if changes.get("country"):
            p["country"] = normalize_country(changes["country"])
        if changes.get("units"):
            if changes["units"] not in ("metric", "imperial"):
                raise ARIAError("units must be 'metric' or 'imperial'")
            p["units"] = changes["units"]
        if changes.get("data") is not None:
            if not isinstance(changes["data"], dict):
                raise ARIAError("project data must be an object")
            p["data"] = changes["data"]
        with _lock, self.con:
            self.con.execute("UPDATE projects SET name=?, country=?, units=?, data=?, updated=? WHERE id=?",
                             (p["name"], p["country"], p["units"], json.dumps(p["data"]), now(), pid))
        return self.get_project(pid)

    def add_result(self, pid: str, result: dict) -> dict:
        p = self.get_project(pid)
        result = dict(result)
        result.setdefault("id", uuid.uuid4().hex[:8])
        p["data"].setdefault("results", []).append(result)
        return self.update_project(pid, data=p["data"])

    def remove_result(self, pid: str, rid: str) -> dict:
        p = self.get_project(pid)
        p["data"]["results"] = [r for r in p["data"].get("results", []) if r.get("id") != rid]
        return self.update_project(pid, data=p["data"])

    def delete_project(self, pid: str) -> bool:
        with _lock, self.con:
            return self.con.execute("DELETE FROM projects WHERE id=?", (pid,)).rowcount > 0

    # ------------------------------------------------------------ settings
    def settings(self) -> dict:
        with _lock:
            rows = self.con.execute("SELECT key, value FROM settings").fetchall()
        s = dict(DEFAULT_SETTINGS)
        s.update({r["key"]: r["value"] for r in rows})
        return s

    def set_settings(self, **kw) -> dict:
        for k, v in kw.items():
            if k not in DEFAULT_SETTINGS:
                raise ARIAError(f"unknown setting '{k}'")
            v = "" if v is None else str(v)
            if k == "default_country" and v:
                v = normalize_country(v)
            if k == "default_units" and v not in ("metric", "imperial"):
                raise ARIAError("units must be 'metric' or 'imperial'")
            if k == "brain" and v not in ("auto", "claude", "ollama"):
                raise ARIAError("brain must be auto, claude or ollama")
            if k == "theme" and v not in ("light", "dark"):
                raise ARIAError("theme must be light or dark")
            with _lock, self.con:
                self.con.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (k, v))
        return self.settings()


__all__ = ["DB", "SUPPORTED"]
