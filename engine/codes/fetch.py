"""Download free public documents from the catalogue into knowledge/<country>/.

Run:  python -m engine.codes.fetch
Writes knowledge/sources.json. Never commits documents (they are gitignored).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from .catalog import CATALOG

ROOT = Path(__file__).resolve().parents[2]
KNOW = ROOT / "knowledge"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"


def _curl(url: str, out: Path, prime: str = "") -> tuple[bool, str]:
    """Download url to out. `prime` = a page to visit first (sets the cookie some archives need)."""
    tmp = out.with_suffix(out.suffix + ".part")
    jar = out.with_suffix(".cookies")
    extra = ["-c", str(jar), "-b", str(jar)]
    try:
        if prime:
            subprocess.run(["curl", "-sSL", "-A", UA, "--max-time", "60", *extra, "-o", "nul" if sys.platform == "win32" else "/dev/null",
                            prime], capture_output=True, timeout=90)
            extra += ["-e", prime]
        r = subprocess.run(["curl", "-sSL", "--fail", "-A", UA, "--max-time", "600", "--retry", "2", *extra,
                            "-o", str(tmp), url], capture_output=True, text=True, timeout=700)
        jar.unlink(missing_ok=True)
    except subprocess.TimeoutExpired:
        tmp.unlink(missing_ok=True)
        return False, "timeout"
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        return False, (r.stderr or f"curl exit {r.returncode}").strip()[:300]
    head = tmp.read_bytes()[:5]
    if not head.startswith(b"%PDF"):
        size = tmp.stat().st_size
        tmp.unlink(missing_ok=True)
        return False, f"server did not return a PDF (got {size} bytes, starts {head!r}); probably blocked or needs a browser"
    tmp.replace(out)
    return True, "ok"


def main(only: list[str] | None = None) -> int:
    KNOW.mkdir(exist_ok=True)
    old = {}
    sj = KNOW / "sources.json"
    if sj.exists():
        old = {s["id"]: s for s in json.loads(sj.read_text(encoding="utf-8"))["sources"]}
    out = []
    for item in CATALOG:
        s = dict(item)
        prev = old.get(s["id"], {})
        if only and s["id"] not in only:
            out.append({**s, **{k: prev[k] for k in ("status", "sha256", "size_bytes", "downloaded_at", "error") if k in prev}})
            continue
        if s["free"] == "no":
            s["status"] = "paid, not included"
        elif s["free"] == "read-only" and not s.get("url"):
            s["status"] = "link only (read online)"
        elif not s.get("url"):
            s["status"] = "manual download needed"
        else:
            dest_dir = KNOW / s["country"].lower()
            dest_dir.mkdir(exist_ok=True)
            dest = dest_dir / s["file"]
            if dest.exists() and dest.read_bytes()[:4] == b"%PDF":
                ok, msg = True, "already downloaded"
            else:
                ok, msg = _curl(s["url"], dest, s.get("prime_url", ""))
                if not ok and s.get("alt_url"):
                    ok, msg2 = _curl(s["alt_url"], dest)
                    msg = msg2 if ok else f"{msg}; alt: {msg2}"
                    if ok:
                        s["downloaded_from"] = s["alt_url"]
            if ok:
                data = dest.read_bytes()
                s.update(status="downloaded", sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data),
                         downloaded_at=dt.datetime.now().isoformat(timespec="seconds"))
            else:
                s.update(status="download failed", error=msg)
        print(f"{s['id']:18} {s['status']:28} {s.get('error', '')}", flush=True)
        out.append(s)
    sj.write_text(json.dumps({"_note": "Sources for ARIA's knowledge library. Documents themselves are NOT in git "
                              "(copyright). Download them with `python -m engine.codes.fetch` or by hand.",
                              "sources": out}, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or None))
