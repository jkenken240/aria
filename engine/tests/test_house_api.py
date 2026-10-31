"""API tests for the house estimator, lessons, benchmarks, experience levels, library import and Excel BOQ."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

TC = Path(__file__).resolve().parents[2] / "test_cases"
GH01 = json.loads((TC / "golden_house.json").read_text(encoding="utf-8"))
FACTS = {"country": "PH", "length": "7 m", "width": "7 m", "height": "3 m", "finish": "premium", "furnished": "full",
         "bedrooms": 2, "toilets": 1}


@pytest.fixture
def client(tmp_env, monkeypatch):
    from engine import server
    server._state.clear()
    monkeypatch.setenv("ARIA_DEV_OPEN", "1")
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9")
    return TestClient(server.app)


def test_version(client):
    assert client.get("/health").json()["version"] == "1.1.0"


def test_assume_then_estimate_then_export(client):
    a = client.post("/house/assume", json={"facts": FACTS}).json()
    assert a["assumptions"]["footing"]["l"] == 1.2
    assert any(e["tag"] == "TYPICAL — confirm with your engineer" for e in a["entries"])
    r = client.post("/house/estimate", json={"facts": FACTS, "overrides": {"footing.l": 1.3}}).json()
    assert r["assumptions"]["footing"]["l"] == 1.3 and r["values"]["construction_total"] > 0
    x = client.post("/house/export", json={"name": "Test house"}).json()
    p = Path(x["file"])
    assert p.is_file() and x["sheets"][0] == "Summary"
    wb = load_workbook(p)
    for s in ("Summary", "Assumptions", "Quantities", "Materials", "BOQ", "Markups", "Labor & Schedule",
              "Ratio Checks", "Code Checks", "Notes & Disclaimer"):
        assert s in wb.sheetnames, s
    assert "licensed engineer" in wb["Summary"]["A1"].value
    assert wb["BOQ"]["H4"].value.startswith("=ROUND(")
    assert wb["Markups"]["C5"].value == "=ROUND(C4*B5/100,2)"


def test_golden_input_through_api_and_excel_numbers(client):
    r = client.post("/house/estimate", json={"input": GH01["input"], "use_lessons": False}).json()
    assert r["values"]["construction_total"] == GH01["expected_cost_php"]["construction_total"]
    x = client.post("/house/export", json={"input": GH01["input"], "use_lessons": False}).json()
    wb = load_workbook(x["file"])
    ws = wb["Markups"]
    assert ws["D12"].value == GH01["expected_cost_php"]["construction_total"]
    assert ws["D4"].value == GH01["expected_cost_php"]["direct_cost"]
    boq = wb["BOQ"]
    total_row = [r for r in range(4, 60) if boq.cell(row=r, column=3).value == "DIRECT COST"][0]
    assert boq.cell(row=total_row, column=9).value == GH01["expected_cost_php"]["direct_cost"]
    names = [boq.cell(row=r, column=2).value for r in range(4, total_row)]
    assert "frame_concrete" in names and "septic_tank" in names


def test_two_storey_excel_has_experience_warning(client):
    x = client.post("/house/export", json={"facts": dict(FACTS, storeys=2)}).json()
    ws = load_workbook(x["file"])["Summary"]
    texts = [str(ws.cell(row=r, column=1).value or "") for r in range(1, 40)]
    assert any("Experience level" in t for t in texts)


def test_errors_are_plain(client):
    r = client.post("/house/estimate", json={"facts": {"country": "PH", "length": "-7 m", "width": "7 m"}})
    assert r.status_code == 400 and "greater than zero" in r.json()["error"]
    r = client.post("/house/estimate", json={})
    assert r.status_code == 400
    r = client.post("/house/export", json={})
    assert r.status_code == 400 and "no house estimate" in r.json()["error"]


def test_playbook_and_templates(client):
    for cc in ("PH", "AU", "CA", "US", "AE", "IT"):
        s = client.get(f"/house/playbook/{cc}").json()
        assert s["label"].startswith("TYPICAL") and set(s["tiers"]) == {"economy", "standard", "premium"}
    t = client.get("/house/templates").json()
    assert [p["id"] for p in t["phases"]][0] == "permits"


def test_house_prices_api(client):
    rows = client.get("/house/prices/PH/premium").json()
    assert any(r["code"] == "paint" and r["unit_price"] == "280" for r in rows)
    r = client.put("/house/prices/PH/premium", json={"code": "paint", "unit_price": 300}).json()
    assert r["unit_price"] == "300"


def test_lessons_api_end_to_end(client):
    ls = client.post("/lessons", json={"kind": "assumption", "country": "PH", "building_type": "bungalow",
                                       "path": "footing.l", "value": 1.5, "reason": "Soft soil here"}).json()
    r = client.post("/house/estimate", json={"facts": FACTS}).json()
    assert r["assumptions"]["footing"]["l"] == 1.5
    assert r["lessons_applied"][0]["text"].startswith("Applied lesson: Soft soil here")
    client.put(f"/lessons/{ls['id']}", json={"enabled": False})
    r = client.post("/house/estimate", json={"facts": FACTS}).json()
    assert r["assumptions"]["footing"]["l"] == 1.2 and not r["lessons_applied"]
    assert client.delete(f"/lessons/{ls['id']}").json()["deleted"]
    assert client.get("/lessons").json()["lessons"] == []
    assert client.post("/lessons", json={"kind": "price", "country": "PH"}).status_code == 400


def test_benchmarks_api(client, tmp_env):
    p = tmp_env / "b.csv"
    p.write_text("country,building_type,finish,floor_area,construction_total\nPH,bungalow,premium,50,3000000\n", encoding="utf-8")
    assert client.post("/benchmarks/import", json={"path": str(p)}).json()["imported"] == 1
    assert len(client.get("/benchmarks").json()["projects"]) == 1
    assert client.delete("/benchmarks").json()["removed"] == 1


def test_experience_api(client):
    e = client.get("/experience").json()
    assert len(e["levels"]) == 6 and set(e["countries"]) == {"PH", "AU", "CA", "US", "AE", "IT"}
    assert e["countries"]["PH"]["text"].startswith("Experience level:")


def test_first_run_import_library(client, tmp_env, monkeypatch):
    src = tmp_env / "source_lib"
    (src / "ph").mkdir(parents=True)
    (src / "ph" / "rules.txt").write_text("SECTION 1. Title\nA test document about septic tanks.\n", encoding="utf-8")
    monkeypatch.setenv("ARIA_LIBRARY_SOURCE", str(src))
    st = client.get("/setup/status").json()
    assert st["library_total"] == 0 and st["import_from"] == str(src)
    assert client.post("/kb/import-library", json={}).json()["started"]
    import time
    for _ in range(100):
        if not client.get("/kb/status").json()["indexing"]:
            break
        time.sleep(0.1)
    counts = client.get("/kb/counts").json()
    assert counts["PH"] == 1 and counts["AU"] == 0
    assert client.post("/kb/import-library", json={"path": str(tmp_env / "missing")}).status_code == 400
