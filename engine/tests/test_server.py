"""API server tests (FastAPI TestClient)."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from engine.calcs.common import DISCLAIMER

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def client(tmp_env, monkeypatch):
    from engine import server
    server._state.clear()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("ARIA_DEV_OPEN", "1")  # these tests check the routes, not the lock
    return TestClient(server.app)


def test_health_and_tools(client):
    h = client.get("/health").json()
    assert h["ok"] and h["disclaimer"] == DISCLAIMER and h["countries"] == ["PH", "AU", "CA", "US", "AE", "IT"]
    tools = client.get("/tools").json()
    assert len(tools) == 10 and all(t["label"] for t in tools)


def test_calc_ok_and_errors(client):
    r = client.post("/calc/concrete_volume", json={"element": "slab", "length": "6 m", "width": "4 m", "thickness": "150 mm", "waste_pct": 5})
    assert r.status_code == 200 and r.json()["values"]["volume_with_waste_m3"] == 3.78
    r = client.post("/calc/concrete_volume", json={"element": "slab", "length_m": -6, "width_m": 4, "thickness_m": 0.15})
    assert r.status_code == 400 and r.json()["error"].startswith("error: dimension must be greater than zero")
    assert client.post("/calc/nope", json={}).status_code == 404
    r = client.post("/calc/unit_convert", json=[{"value": 100, "from": "m", "to": "ft"}])
    assert r.json()["batch"][0]["values"]["value"] == 328.084


def test_countries(client):
    assert len(client.get("/countries").json()) == 6
    assert client.get("/countries/it").json()["currency"] == "EUR"
    assert client.get("/countries/XX").status_code == 400


def test_prices(client):
    ph = client.get("/prices/PH").json()
    assert len(ph) == 10
    r = client.put("/prices/PH", json={"item_code": "CON-01", "description": "Concrete", "unit": "m3", "unit_price": 7000})
    assert r.json()["unit_price"] == 7000
    assert client.delete("/prices/PH/CON-01").json()["deleted"]
    assert client.post("/prices/reset").json()["loaded"] == 60
    assert client.put("/prices/PH", json={"item_code": "X"}).status_code == 400


def test_project_flow(client, tmp_env):
    p = client.post("/projects", json={"name": "Greenfield Heights Phase 1", "country": "PH"}).json()
    pid = p["id"]
    for path, body in (("concrete_volume", {"element": "slab", "length_m": 6, "width_m": 4, "thickness_m": 0.15, "waste_pct": 5}),
                       ("rebar_weight", {"bars": [{"diameter_mm": 12, "count": 50, "length_m": 6}, {"diameter_mm": 16, "count": 30, "length_m": 6}]}),
                       ("formwork_area", {"element": "slab", "length_m": 6, "width_m": 4, "thickness_m": 0.15})):
        res = client.post(f"/calc/{path}", json=body).json()
        client.post(f"/projects/{pid}/results", json=res)
    est = client.post(f"/projects/{pid}/estimate", json={"contingency_pct": 10, "tax_pct": 12}).json()
    assert est["values"]["total"] == 89372.01  # same as GT-13
    again = client.get(f"/projects/{pid}").json()
    assert len(again["data"]["results"]) == 3 and again["data"]["estimate"]["contingency_pct"] == 10
    ex = client.post(f"/projects/{pid}/export", json={}).json()
    assert Path(ex["file"]).exists()
    assert client.get("/projects").json()[0]["id"] == pid
    rid = again["data"]["results"][0]["id"]
    assert len(client.delete(f"/projects/{pid}/results/{rid}").json()["data"]["results"]) == 2
    upd = client.put(f"/projects/{pid}", json={"name": "Renamed", "units": "imperial"}).json()
    assert upd["name"] == "Renamed" and upd["units"] == "imperial"
    assert client.post(f"/projects/{pid}/results", json={"x": 1}).status_code == 400
    empty = client.post("/projects", json={"name": "Empty", "country": "AU"}).json()
    assert client.post(f"/projects/{empty['id']}/estimate", json={}).status_code == 400
    assert client.post(f"/projects/{empty['id']}/export", json={}).status_code == 400
    assert client.delete(f"/projects/{pid}").json()["deleted"]
    assert client.get(f"/projects/{pid}").status_code == 400


def test_chat_without_brain(client):
    out = client.post("/chat", json={"message": "hello", "project_id": "p1"}).json()
    assert out["brain"] == "none" and "No AI brain" in out["reply"]
    sid = out["session_id"]
    s = client.post("/chat/session", json={"session_id": sid, "country": "PH", "units": "metric", "project_name": "X"}).json()
    assert s["country"] == "PH"
    st = client.get("/brain/status").json()
    assert st["active"] == "none" and st["claude"]["key_present"] is False
    assert client.post("/chat/export", json={"session_id": sid}).status_code == 400


def test_settings_and_api_key(client, tmp_env, monkeypatch):
    s = client.get("/settings").json()
    assert s["api_key_present"] is False
    s = client.put("/settings", json={"default_country": "PH", "default_units": "metric", "api_key": "sk-test-123"}).json()
    assert s["default_country"] == "PH" and s["api_key_present"]
    assert "ANTHROPIC_API_KEY=sk-test-123" in (tmp_env / ".env").read_text()
    assert "sk-test" not in str(client.get("/settings").json())  # key never returned
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert client.put("/settings", json={"brain": "gpt"}).status_code == 400


def test_kb_endpoints(client, kb_docs, tmp_path):
    assert len(client.get("/kb/documents").json()) == 2
    r = client.get("/kb/search", params={"country": "PH", "q": "right-of-way"}).json()
    assert r["found"]
    note = tmp_path / "note.txt"
    note.write_text("SECTION 9. Kerbs\nKerb height shall be 150 mm.", encoding="utf-8")
    d = client.post("/kb/add", data={"country": "AU", "path": str(note)}).json()
    assert d["country"] == "AU"
    up = client.post("/kb/add", data={"country": "AE", "name": "Up"}, files={"file": ("ae.txt", b"SECTION 1. Roads\nRoad text", "text/plain")}).json()
    assert up["name"] == "Up"
    assert client.post("/kb/add", data={"country": "AE"}).status_code == 400
    assert "sources" in client.get("/kb/sources").json()
    assert client.post("/kb/reindex").json()["started"] in (True, False)
    assert "knowledge_dir" in client.get("/kb/status").json()


def test_files_endpoints(client):
    p = client.post("/dxf/sample").json()["path"]
    r = client.post("/dxf/read", json={"path": p}).json()
    assert r["values"]["closed_shapes"] == 6
    cs = client.post("/csv/cross-sections", json={"path": str(ROOT / "sample_data" / "cross_sections_sample.csv"), "units": "metric"}).json()
    assert cs["values"]["cut_volume_m3"] == 757.0 and cs["values"]["station_labels"][1] == "0+020"
    assert client.post("/csv/cross-sections", json={"text": "station_m,cut_area_m2\n0,1\n10,1\n"}).json()["values"]["cut_volume_m3"] == 10
    items = client.post("/csv/items", json={"path": str(ROOT / "sample_data" / "items_sample.csv")}).json()
    assert len(items) == 3
    assert len(client.post("/csv/items", json={"text": "desc,qty,unit\nA,1,m\n"}).json()) == 1
    assert client.get("/sample/unit_prices_sample.csv").status_code == 200
    assert client.get("/sample/..%2F.env").status_code == 404
    assert client.get("/sample/missing.csv").status_code == 404
