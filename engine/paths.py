"""Where ARIA keeps its files. The desktop app sets the ARIA_* variables;
in development everything stays inside the project folder."""
from __future__ import annotations

import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):  # PyInstaller bundle
    RES = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    ROOT = Path(sys.executable).parent
else:
    RES = Path(__file__).resolve().parents[1]
    ROOT = RES

SAMPLE_DIR = RES / "sample_data"
PROFILE_DIR = RES / "engine" / "codes" / "profiles"


def data_dir() -> Path:
    p = Path(os.environ.get("ARIA_DATA_DIR") or (ROOT / "data"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def knowledge_dir() -> Path:
    p = Path(os.environ.get("ARIA_KNOWLEDGE_DIR") or (ROOT / "knowledge"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def reports_dir() -> Path:
    p = Path(os.environ.get("ARIA_REPORTS_DIR") or (ROOT / "reports"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def env_file() -> Path:
    """The .env with the API key: ARIA_ENV_FILE, else project/.env."""
    return Path(os.environ.get("ARIA_ENV_FILE") or (ROOT / ".env"))
