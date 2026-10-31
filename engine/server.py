"""ARIA engine API (FastAPI on localhost). All math lives in engine/calcs.

Run: python -m engine.server --port 8765
"""
from __future__ import annotations

import argparse
import hmac
import os
import secrets
import shutil
import tempfile
import threading
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .calcs import CALC_TOOLS, ARIAError, run_tool
from .calcs.common import DISCLAIMER
from .codes.profiles import SUPPORTED, all_profiles, get_profile
from .db import DB
from .paths import RES, SAMPLE_DIR, env_file, knowledge_dir, reports_dir

load_dotenv(env_file(), override=False)

VERSION = "1.1.0"
app = FastAPI(title="ARIA engine", version=VERSION)


@app.middleware("http")
async def require_token(request: Request, call_next):
    """The desktop app starts the engine with a random ARIA_TOKEN and sends it in X-ARIA-Token.
    Web pages in a browser cannot know it, so they cannot use this local API."""
    if request.method != "OPTIONS" and request.url.path != "/health" and os.environ.get("ARIA_DEV_OPEN") != "1":
        given = request.headers.get("x-aria-token", "")
        if not hmac.compare_digest(given.encode(), server_token().encode()):
            return JSONResponse(status_code=403, content={"error": "error: forbidden"})
    return await call_next(request)


def server_token() -> str:
    """ARIA_TOKEN from the desktop app; if missing, a random one (fail closed: nobody can call the API)."""
    tok = os.environ.get("ARIA_TOKEN")
    if not tok:
        tok = _state.setdefault("token", secrets.token_hex(24))
    return tok


# Only the Electron page (file:// -> origin "null") may call from a browser context.
app.add_middleware(CORSMiddleware, allow_origins=["null"], allow_methods=["*"], allow_headers=["*"])

_state: dict = {}


def db() -> DB:
    if "db" not in _state:
        _state["db"] = DB()
    return _state["db"]


def agent():
    if "agent" not in _state:
        from brain.agent import Agent
        _state["agent"] = Agent(db())
    return _state["agent"]


@app.exception_handler(ARIAError)
async def aria_error(_: Request, exc: ARIAError):
    return JSONResponse(status_code=400, content={"error": f"error: {exc}"})


@app.exception_handler(ValueError)
async def value_error(_: Request, exc: ValueError):
    return JSONResponse(status_code=400, content={"error": f"error: {exc}"})


# ------------------------------------------------------------------ basics
@app.get("/health")
def health():
    return {"ok": True, "version": VERSION, "disclaimer": DISCLAIMER, "countries": SUPPORTED}


@app.get("/tools")
def tools():
    return [{"name": n, "label": t["label"], "description": t["description"], "schema": t["schema"]} for n, t in CALC_TOOLS.items()]


@app.post("/calc/{tool}")
def calc(tool: str, body: dict | list = Body(...)):
    if tool not in CALC_TOOLS:
        raise HTTPException(404, f"unknown tool '{tool}'")
    return run_tool(tool, body)


@app.get("/countries")
def countries():
    return all_profiles()


@app.get("/countries/{code}")
def country(code: str):
    return get_profile(code)


# ------------------------------------------------------------------ prices
@app.get("/prices/{country}")
def prices(country: str):
    return db().prices(country)


@app.put("/prices/{country}")
def set_price(country: str, item: dict = Body(...)):
    return db().set_price(country, item)


@app.delete("/prices/{country}/{code}")
def delete_price(country: str, code: str):
    return {"deleted": db().delete_price(country, code)}


@app.post("/prices/reset")
def reset_prices():
    return {"loaded": db().load_sample_prices()}


# ------------------------------------------------------------------ projects
@app.get("/projects")
def projects():
    return db().list_projects()


@app.post("/projects")
def create_project(body: dict = Body(...)):
    return db().create_project(body.get("name", ""), body.get("country", ""), body.get("units", ""), body.get("data"))


@app.get("/projects/{pid}")
def get_project(pid: str):
    return db().get_project(pid)


@app.put("/projects/{pid}")
def update_project(pid: str, body: dict = Body(...)):
    return db().update_project(pid, **{k: body.get(k) for k in ("name", "country", "units", "data")})


@app.delete("/projects/{pid}")
def delete_project(pid: str):
    return {"deleted": db().delete_project(pid)}


@app.post("/projects/{pid}/results")
def add_result(pid: str, result: dict = Body(...)):
    if "tool" not in result or "outputs" not in result:
        raise ARIAError("not an engine result")
    return db().add_result(pid, result)


@app.delete("/projects/{pid}/results/{rid}")
def remove_result(pid: str, rid: str):
    return db().remove_result(pid, rid)


def _project_estimate(p: dict, body: dict) -> tuple[dict | None, list[str]]:
    from brain.tools import Context, build_estimate_items

    class _S:  # minimal session view of a project
        results = [r for r in p["data"].get("results", []) if r.get("tool") != "cost_estimate"]
    ctx = Context(_S(), db())
    items, warns = build_estimate_items(ctx, p["country"])
    if not items:
        return None, warns or ["No quantities with prices in this project."]
    est = p["data"].get("estimate", {})
    prof = get_profile(p["country"])
    inp = {"country": p["country"], "units": p["units"], "items": items,
           "contingency_pct": body.get("contingency_pct", est.get("contingency_pct", 10)),
           "tax_name": body.get("tax_name") or est.get("tax_name") or prof["tax"]["name"],
           "tax_pct": body.get("tax_pct", est.get("tax_pct", prof["tax"]["rate_pct"]))}
    res = run_tool("cost_estimate", inp)
    res["notes"] += warns
    return res, warns


@app.post("/projects/{pid}/estimate")
def project_estimate(pid: str, body: dict = Body(default={})):
    p = db().get_project(pid)
    res, warns = _project_estimate(p, body or {})
    if res is None:
        raise ARIAError("; ".join(warns))
    p["data"]["estimate"] = {"contingency_pct": res["values"]["contingency_pct"], "tax_pct": res["values"]["tax_pct"],
                             "tax_name": res["values"]["tax_name"], "last": res}
    db().update_project(pid, data=p["data"])
    return res


@app.post("/projects/{pid}/export")
def project_export(pid: str, body: dict = Body(default={})):
    from .excel import export_report
    p = db().get_project(pid)
    results = [r for r in p["data"].get("results", []) if r.get("tool") != "cost_estimate"]
    if not results:
        raise ARIAError("project has no calculations to export")
    est, _ = _project_estimate(p, body or {})
    path = export_report(p, results, est, path=body.get("path") if body else None)
    return {"file": str(path), "name": Path(path).name}


# ------------------------------------------------------------------ house estimator (Stage 1 Final)
HOUSE_OPTS = ("fee_amounts", "furniture_amount", "exclude_items", "use_lessons", "prices")


def _house_call(body: dict) -> dict:
    from .house import house_estimate
    if not isinstance(body, dict) or not (body.get("facts") or body.get("input")):
        raise ARIAError("give the house facts (country, length, width ...)")
    inp = {"facts": body["facts"], "overrides": body.get("overrides") or {}} if body.get("facts") else body["input"]
    kw = {k: body[k] for k in HOUSE_OPTS if body.get(k) is not None}
    return house_estimate(inp, **kw)


@app.get("/house/playbook/{country}")
def house_playbook(country: str):
    from .house import playbook as pbm
    return pbm.summary(country)


@app.get("/house/templates")
def house_templates():
    from .house import playbook as pbm
    c = pbm.common()
    return {"phases": c["phases"], "templates": c["templates"], "finish_levels": c["finish_levels"],
            "furnished_levels": c["furnished_levels"], "label": pbm.LABEL}


@app.post("/house/assume")
def house_assume(body: dict = Body(...)):
    from .house import assumptions
    return assumptions(body.get("facts") or {}, body.get("overrides") or {}, body.get("use_lessons", True))


@app.post("/house/estimate")
def house_estimate_api(body: dict = Body(...)):
    res = _house_call(body)
    _state["last_house"] = (body, res)
    return res


@app.post("/house/export")
def house_export(body: dict = Body(default={})):
    from .house_excel import SHEETS, export_house
    res = _house_call(body) if (body.get("facts") or body.get("input")) else (_state.get("last_house") or (None, None))[1]
    if not res:
        raise ARIAError("no house estimate to export yet")
    p = export_house(res, name=body.get("name") or "")
    return {"file": str(p), "name": Path(p).name, "sheets": SHEETS}


@app.get("/house/prices/{country}/{tier}")
def house_prices(country: str, tier: str):
    from .house.pricing import load_prices
    from .codes.profiles import normalize_country
    return list(load_prices(normalize_country(country), tier).values())


@app.put("/house/prices/{country}/{tier}")
def house_price_set(country: str, tier: str, body: dict = Body(...)):
    from .house.pricing import save_price
    from .codes.profiles import normalize_country
    return save_price(normalize_country(country), tier, str(body.get("code", "")), body.get("unit_price"))


@app.get("/lessons")
def lessons_list():
    from .house import lessons
    return {"lessons": lessons.all_lessons(), "file": str(lessons.path())}


@app.post("/lessons")
def lessons_add(body: dict = Body(...)):
    from .house import lessons
    return lessons.add(body)


@app.put("/lessons/{lid}")
def lessons_update(lid: str, body: dict = Body(...)):
    from .house import lessons
    return lessons.update(lid, body)


@app.delete("/lessons/{lid}")
def lessons_delete(lid: str):
    from .house import lessons
    return {"deleted": lessons.delete(lid)}


@app.get("/benchmarks")
def benchmarks_list():
    from .house import benchmarks
    return {"projects": benchmarks.all_rows(), "file": str(benchmarks.path())}


@app.post("/benchmarks/import")
def benchmarks_import(body: dict = Body(...)):
    from .house import benchmarks
    return benchmarks.import_file(body.get("path", ""))


@app.delete("/benchmarks")
def benchmarks_clear():
    from .house import benchmarks
    return {"removed": benchmarks.clear()}


@app.get("/experience")
def experience():
    from .house import playbook as pbm
    exp = pbm.experience()
    levels = pbm.common()["levels"]
    return {"levels": levels, "countries": {c: {"level": exp["countries"].get(c, {}).get("level", 0), "of": len(levels),
                                                "text": f"Experience level: {exp['countries'].get(c, {}).get('level', 0)} of {len(levels)}"}
                                            for c in SUPPORTED}}


# ------------------------------------------------------------------ chat / brain
@app.post("/chat")
def chat(body: dict = Body(...)):
    a = agent()
    out = a.chat(body.get("session_id"), body.get("message", ""), body.get("country"), body.get("units"))
    s = a.session(out["session_id"])
    if body.get("project_id"):
        s.project_id = body["project_id"]
    return out


@app.post("/chat/session")
def chat_session(body: dict = Body(default={})):
    s = agent().session(body.get("session_id"), body.get("country"), body.get("units"))
    if body.get("project_name") is not None:
        s.project_name = body["project_name"]
    return {"session_id": s.id, "country": s.country, "units": s.units, "results": len(s.results)}


@app.post("/chat/export")
def chat_export(body: dict = Body(default={})):
    from brain.tools import Context, export_excel
    s = agent().session(body.get("session_id"))
    ctx = Context(s, db())
    return export_excel(ctx, {"title": body.get("title")})


@app.get("/brain/status")
def brain_status():
    return agent().status()


# ------------------------------------------------------------------ settings
@app.get("/settings")
def settings():
    s = db().settings()
    from brain.llm import ClaudeLLM
    s["api_key_present"] = ClaudeLLM().available()
    s["env_file"] = str(env_file())
    return s


@app.put("/settings")
def put_settings(body: dict = Body(...)):
    body = dict(body)
    key = body.pop("api_key", None)
    if key is not None:
        _save_api_key(key.strip())
    return db().set_settings(**body) | {"api_key_present": bool(os.environ.get("ANTHROPIC_API_KEY"))}


def _save_api_key(key: str):
    """Write ANTHROPIC_API_KEY to the .env file (never to the database or logs)."""
    if not key or any(c in key for c in "\r\n\x00") or len(key) > 400:
        raise ARIAError("the API key looks wrong (empty, too long or contains line breaks)")
    p = env_file()
    lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
    lines = [ln for ln in lines if not ln.startswith("ANTHROPIC_API_KEY=")]
    lines.insert(0, f"ANTHROPIC_API_KEY={key}")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ["ANTHROPIC_API_KEY"] = key


# ------------------------------------------------------------------ knowledge base
@app.get("/kb/documents")
def kb_documents(country: str | None = None):
    from . import kb
    return kb.documents(country)


@app.get("/kb/search")
def kb_search(country: str, q: str, limit: int = 5):
    from . import kb
    return kb.search(country, q, limit)


@app.get("/kb/sources")
def kb_sources():
    import json
    for p in (knowledge_dir() / "sources.json", RES / "knowledge" / "sources.json"):
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    from .codes.catalog import CATALOG
    return {"sources": CATALOG}


@app.post("/kb/add")
def kb_add(country: str = Form(...), name: str = Form(""), path: str = Form(""), file: UploadFile | None = File(None)):
    from . import kb
    if path:
        return kb.add_document(Path(path), country, name or None)
    if file is None:
        raise ARIAError("give a file or a path")
    tmpd = Path(tempfile.mkdtemp())
    dest = tmpd / Path(file.filename or "document.pdf").name
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        return kb.add_document(dest, country, name or None)
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)


@app.post("/kb/import-folder")
def kb_import_folder(body: dict = Body(...)):
    from . import kb
    docs = kb.import_folder(Path(body.get("path", "")))
    return {"added": len(docs), "documents": docs}


@app.get("/kb/counts")
def kb_counts():
    """Documents indexed per country (shown in Settings)."""
    from . import kb
    docs = kb.documents()
    return {c: sum(1 for d in docs if d["country"] == c) for c in SUPPORTED}


def default_library_folder() -> str:
    """Where the downloaded documents usually are: ARIA_LIBRARY_SOURCE, else E:\\ARIA\\knowledge if it exists."""
    cand = [os.environ.get("ARIA_LIBRARY_SOURCE") or "", r"E:\ARIA\knowledge", str(RES / "knowledge")]
    for c in cand:
        if c and Path(c).is_dir() and any((Path(c) / cc.lower()).is_dir() for cc in SUPPORTED):
            if Path(c).resolve() != knowledge_dir().resolve():
                return c
    return ""


@app.get("/setup/status")
def setup_status():
    """First-run check: is the library empty, and is there a folder to import from?"""
    counts = kb_counts()
    return {"library_counts": counts, "library_total": sum(counts.values()), "import_from": default_library_folder(),
            "indexing": bool(_state.get("indexing")), "knowledge_dir": str(knowledge_dir())}


@app.post("/kb/import-library")
def kb_import_library(body: dict = Body(default={})):
    """First-run 'Import library': copy and index all documents from a folder (ph/au/ca/us/ae/it) in the background."""
    from . import kb
    folder = Path(body.get("path") or default_library_folder() or "")
    if not str(folder) or not folder.is_dir():
        raise ARIAError(f"folder not found: {folder}")
    if _state.get("indexing"):
        return {"started": False, "message": "indexing already running"}

    def run():
        _state["indexing"] = True
        log = _state.setdefault("index_log", [])
        try:
            docs = kb.import_folder(folder, progress=log.append)
            log.append(f"import finished: {len(docs)} document(s)")
        except Exception as e:  # noqa: BLE001
            log.append(f"import failed: {e}")
        finally:
            _state["indexing"] = False
    _state["indexing"] = True
    threading.Thread(target=run, daemon=True).start()
    return {"started": True, "path": str(folder)}


@app.post("/kb/reindex")
def kb_reindex():
    from . import kb
    if _state.get("indexing"):
        return {"started": False, "message": "indexing already running"}

    def run():
        _state["indexing"] = True
        try:
            kb.build_index(progress=lambda m: _state.setdefault("index_log", []).append(m))
        finally:
            _state["indexing"] = False
    threading.Thread(target=run, daemon=True).start()
    return {"started": True}


def auto_reindex() -> bool:
    """At start-up: if the knowledge folder has documents missing from the index (first run, or an index made
    with older label rules and dropped by kb.connect), rebuild it in the background. Returns True if started."""
    from . import kb
    try:
        if not kb.needs_index():
            return False
    except Exception:  # noqa: BLE001 - a broken library must not stop the engine
        return False
    _state.setdefault("index_log", []).append("library made by an older ARIA or not complete: rebuilding")
    return bool(kb_reindex()["started"])


@app.get("/kb/status")
def kb_status():
    return {"indexing": bool(_state.get("indexing")), "log": _state.get("index_log", [])[-20:],
            "knowledge_dir": str(knowledge_dir())}


# ------------------------------------------------------------------ files: DXF / CSV / reports
@app.post("/dxf/read")
def dxf_read(body: dict = Body(...)):
    from .dxf_tools import read_dxf
    return read_dxf(body.get("path", ""))


@app.post("/dxf/sample")
def dxf_sample():
    from .dxf_tools import make_sample_dxf
    p = reports_dir() / "greenfield_sample.dxf"
    src = SAMPLE_DIR / "greenfield_sample.dxf"
    if src.exists():
        shutil.copyfile(src, p)
    else:
        make_sample_dxf(p)
    return {"path": str(p)}


@app.post("/csv/cross-sections")
def csv_cross_sections(body: dict = Body(...)):
    from .csv_tools import parse_cross_sections
    text = body.get("text")
    if text is None and body.get("path"):
        text = Path(body["path"]).read_text(encoding="utf-8-sig")
    inp = parse_cross_sections(text or "")
    labels = inp.pop("labels", [])
    notes = inp.pop("notes", [])
    if body.get("units"):
        inp["units"] = body["units"]
    res = run_tool("earthworks_average_end_area", inp)
    res["values"]["station_labels"] = labels
    res["notes"] += notes
    return res


@app.post("/csv/items")
def csv_items(body: dict = Body(...)):
    from .csv_tools import parse_items
    text = body.get("text")
    if text is None and body.get("path"):
        text = Path(body["path"]).read_text(encoding="utf-8-sig")
    return parse_items(text or "")


@app.get("/sample/{name}")
def sample_file(name: str):
    p = (SAMPLE_DIR / name).resolve()
    if p.parent != SAMPLE_DIR.resolve() or not p.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(p)


@app.post("/shutdown")
def shutdown():
    threading.Timer(0.3, lambda: os._exit(0)).start()
    return {"ok": True}


def main():
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=int(os.environ.get("ARIA_PORT", "8765")))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--dev", action="store_true", help="open API without a token (development only)")
    a = ap.parse_args()
    if a.dev:
        os.environ["ARIA_DEV_OPEN"] = "1"
    elif not os.environ.get("ARIA_TOKEN"):
        print(f"ARIA_TOKEN not set; API locked. Use header X-ARIA-Token: {server_token()}", flush=True)
    auto_reindex()
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
