"""Database, knowledge base, Excel, DXF and CSV."""
from pathlib import Path

import pytest
from openpyxl import load_workbook

from engine.calcs import ARIAError, run_tool
from engine.calcs.common import DISCLAIMER

ROOT = Path(__file__).resolve().parents[2]


# ------------------------------------------------------------------ database
class TestDB:
    @pytest.fixture
    def db(self, tmp_path):
        from engine.db import DB
        return DB(tmp_path / "t.db")

    def test_sample_prices_loaded(self, db):
        ph = db.prices("PH")
        assert len(ph) == 10  # 9 sample + ASP-01
        assert all("SAMPLE" in p["note"] for p in ph)
        assert db.price("US", "CON-01")["unit"] == "yd3"
        assert db.price("PH", "NOPE") is None

    def test_edit_price(self, db):
        p = db.set_price("PH", {"item_code": "con-01", "description": "Concrete", "unit": "m³", "unit_price": "7000"})
        assert p["unit_price"] == 7000 and p["unit"] == "m3" and p["note"] == "edited by user"
        n = db.set_price("PH", {"item_code": "NEW-1", "description": "New", "unit": "m", "unit_price": 5})
        assert n["note"] == "added by user" and n["currency"] == "PHP"
        assert db.delete_price("PH", "NEW-1") and not db.delete_price("PH", "NEW-1")
        assert db.load_sample_prices() == 60
        assert db.price("PH", "CON-01")["unit_price"] == 6500

    @pytest.mark.parametrize("item,msg", [
        ({"description": "x", "unit": "m", "unit_price": 1}, "item_code"),
        ({"item_code": "A", "unit": "m", "unit_price": 1}, "description"),
        ({"item_code": "A", "description": "x", "unit": "zz", "unit_price": 1}, "unknown unit"),
        ({"item_code": "A", "description": "x", "unit": "m", "unit_price": -1}, "negative"),
    ])
    def test_bad_price(self, db, item, msg):
        with pytest.raises(ARIAError, match=msg):
            db.set_price("PH", item)

    def test_projects_save_and_reopen(self, db, tmp_path):
        p = db.create_project("Greenfield", "ph")
        assert p["units"] == "metric" and p["country"] == "PH"
        assert db.create_project("US job", "US")["units"] == "imperial"
        res = run_tool("concrete_volume", {"element": "slab", "length_m": 6, "width_m": 4, "thickness_m": 0.15})
        p = db.add_result(p["id"], res)
        rid = p["data"]["results"][0]["id"]
        # reopen from a new connection
        from engine.db import DB
        db2 = DB(db.path)
        again = db2.get_project(p["id"])
        assert again["data"]["results"][0]["values"]["net_volume_m3"] == 3.6
        assert [x["name"] for x in db2.list_projects()][0] in ("Greenfield", "US job")
        p = db2.update_project(p["id"], name="Greenfield 2", units="imperial", country="CA")
        assert (p["name"], p["units"], p["country"]) == ("Greenfield 2", "imperial", "CA")
        p = db2.remove_result(p["id"], rid)
        assert p["data"]["results"] == []
        assert db2.delete_project(p["id"])
        with pytest.raises(ARIAError, match="not found"):
            db2.get_project(p["id"])

    @pytest.mark.parametrize("kw,msg", [
        ({"name": "", "country": "PH"}, "name is required"),
        ({"name": "x", "country": "XX"}, "unknown country"),
        ({"name": "x", "country": "PH", "units": "furlong"}, "metric"),
    ])
    def test_bad_project(self, db, kw, msg):
        with pytest.raises(ARIAError, match=msg):
            db.create_project(**kw)

    def test_bad_update(self, db):
        p = db.create_project("x", "PH")
        for kw, msg in (({"name": " "}, "name"), ({"units": "x"}, "metric"), ({"data": [1]}, "object")):
            with pytest.raises(ARIAError, match=msg):
                db.update_project(p["id"], **kw)

    def test_settings(self, db):
        s = db.settings()
        assert s["default_units"] == "metric" and s["brain"] == "auto"
        s = db.set_settings(default_country="italy", default_units="imperial", brain="ollama", theme="dark")
        assert (s["default_country"], s["default_units"], s["brain"], s["theme"]) == ("IT", "imperial", "ollama", "dark")
        for kw in ({"nope": 1}, {"default_units": "x"}, {"brain": "gpt"}, {"theme": "pink"}, {"default_country": "XX"}):
            with pytest.raises(ARIAError):
                db.set_settings(**kw)


# ------------------------------------------------------------------ knowledge base
class TestKB:
    def test_index_and_cite(self, kb_docs):
        from engine import kb
        r = kb.search("PH", "minimum road right-of-way for a subdivision")
        assert r["found"]
        h = r["hits"][0]
        assert h["section"].startswith("SECTION 5")
        assert "8.00 meters" in h["text"] and h["page"] == 1
        assert h["document"] == "PD957 test"

    def test_italian_glossary(self, kb_docs):
        from engine import kb
        r = kb.search("IT", "concrete cover")
        assert r["found"] and "copriferro" in r["terms"]
        assert r["hits"][0]["section"].startswith("4.1.6.1.3")

    def test_not_found(self, kb_docs):
        from engine import kb
        r = kb.search("AU", "fire separation")
        assert not r["found"] and r["message"] == "Not in my library for AU."
        assert kb.search("PH", "xylophone")["message"] == "Not in my library for PH."

    def test_bad_queries(self, kb_docs):
        from engine import kb
        for c, q, msg in (("PH", "", "missing search query"), ("PH", "the of a", "no useful words"), ("XX", "road", "unknown country")):
            with pytest.raises(ARIAError, match=msg):
                kb.search(c, q)

    def test_add_and_remove_document(self, kb_docs, tmp_path):
        from engine import kb
        src = tmp_path / "CA_guards.txt"
        src.write_text("9.8.8.3 Height of Guards\nGuards shall be not less than 900 mm high.", encoding="utf-8")
        d = kb.add_document(src, "CA", name="My CA note")
        assert d["source"] == "added by user" and d["chunks"] >= 1
        assert kb.add_document(src, "CA")["doc_id"] == d["doc_id"]  # same file = same doc
        assert kb.search("CA", "guards height")["found"]
        assert len(kb.documents("CA")) == 1 and len(kb.documents()) == 3
        assert kb.remove_document(d["doc_id"])
        assert not kb.search("CA", "guards height")["found"]
        bad = tmp_path / "x.docx"
        bad.write_text("x")
        with pytest.raises(ARIAError, match="only PDF"):
            kb.add_document(bad, "CA")
        with pytest.raises(ARIAError, match="not found"):
            kb.index_file(tmp_path / "missing.pdf", "CA")
        with pytest.raises(ARIAError, match="unsupported"):
            kb.extract_pages(bad)

    def test_pdf_extraction(self, tmp_env):
        """Index a real (generated) PDF."""
        from engine import kb
        pdf = tmp_env / "knowledge" / "us"
        pdf.mkdir()
        _make_pdf(pdf / "test.pdf", ["§ 1926.651 Specific excavation requirements.", "Protective systems are required."])
        docs = kb.build_index(progress=lambda m: None)
        assert docs and docs[0]["pages"] == 1
        assert kb.search("US", "protective systems")["hits"][0]["section"].startswith("§ 1926.651")

    def test_headings(self):
        from engine.kb import _heading
        assert _heading("SECTION 5. Roads") == "SECTION 5 Roads"
        assert _heading("RULE VIII - Light and Ventilation").startswith("RULE VIII")
        assert _heading("4.1.6.1.3 Copriferro e interferro").startswith("4.1.6.1.3")
        assert _heading("90-1.02B Materials").startswith("90-1.02B")
        assert _heading("9.8.8.3 Height of Guards .......... 44") is None  # table of contents
        assert _heading("just some text") is None
        assert _heading("x") is None

    def test_long_page_chunking(self):
        from engine.kb import chunk_pages
        page = "SECTION 1. A\n" + ("word " * 100 + "\n") * 10 + "SECTION 2. B\nmore text\n"
        chunks = list(chunk_pages([page], max_chars=600))
        assert len(chunks) > 2
        assert chunks[-1][1].startswith("SECTION 2")


def _make_pdf(path, lines):
    """Tiny valid PDF with text, no extra libraries."""
    text = "BT /F1 12 Tf 72 720 Td 14 TL " + " ".join(f"({l}) Tj T*" for l in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(text)} >>\nstream\n{text}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = b"%PDF-1.4\n"
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offs).encode()
    out += f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF".encode()
    path.write_bytes(out)


# ------------------------------------------------------------------ Excel
class TestExcel:
    def _results(self):
        return [run_tool("concrete_volume", {"element": "slab", "length_m": 6, "width_m": 4, "thickness_m": 0.15, "waste_pct": 5}),
                run_tool("rebar_weight", {"bars": [{"diameter_mm": 12, "count": 50, "length_m": 6}, {"diameter_mm": 16, "count": 30, "length_m": 6}]}),
                run_tool("formwork_area", {"element": "slab", "length_m": 6, "width_m": 4, "thickness_m": 0.15})]

    def test_report(self, tmp_env):
        from engine.excel import SHEETS, export_report
        est = run_tool("cost_estimate", {"country": "PH", "contingency_pct": 10, "tax_name": "VAT", "tax_pct": 12, "items": [
            {"desc": "Concrete (slab)", "qty": 3.780, "unit": "m3", "unit_price": 6500, "price_code": "CON-01"},
            {"desc": "Reinforcing steel", "qty": 551.111, "unit": "kg", "unit_price": 65},
            {"desc": "Formwork", "qty": 27.000, "unit": "m2", "unit_price": 450}]})
        p = export_report({"name": "Greenfield / Phase 1", "country": "PH", "units": "metric"}, self._results(), est, brain="Mock")
        assert p.exists() and p.parent == tmp_env / "reports" and "/" not in p.name
        wb = load_workbook(p)
        assert wb.sheetnames == SHEETS
        for name in SHEETS:
            text = " ".join(str(c.value) for row in wb[name].iter_rows() for c in row if c.value)
            assert DISCLAIMER in text, name
        ws = wb["Estimate"]
        formulas = [c.value for c in ws["F"] if isinstance(c.value, str) and c.value.startswith("=")]
        assert formulas[0] == "=ROUND(C7*E7,2)" and any(f.startswith("=SUM(") for f in formulas)
        engine_vals = [c.value for c in ws["H"] if isinstance(c.value, (int, float))]
        assert engine_vals[:3] == [24570.0, 35822.22, 12150.0] and engine_vals[-1] == 89372.01
        calc = " ".join(str(c.value) for row in wb["Calculations"].iter_rows() for c in row if c.value)
        assert "V = L × W × t" in calc and "d² / 162" in calc and "ROUND_HALF_UP" in calc
        notes = " ".join(str(c.value) for row in wb["Notes & Disclaimer"].iter_rows() for c in row if c.value)
        assert "SAMPLE" in notes
        # Excel formulas give the same money as the engine (evaluate them here the same way Excel would)
        from decimal import ROUND_HALF_UP, Decimal
        for r in range(7, 10):
            q, pr = Decimal(str(ws[f"C{r}"].value)), Decimal(str(ws[f"E{r}"].value))
            assert float((q * pr).quantize(Decimal("0.01"), ROUND_HALF_UP)) == ws[f"H{r}"].value

    def test_report_without_estimate(self, tmp_env):
        from engine.excel import export_report
        p = export_report({"name": "x"}, self._results(), None, path=tmp_env / "a.xlsx")
        assert load_workbook(p)["Estimate"]["A3"].value == "No estimate in this report."

    def test_safe_name(self):
        from engine.excel import safe_name
        assert safe_name("a/b:c d") == "abc_d" and safe_name("///") == "ARIA_report"


# ------------------------------------------------------------------ DXF
class TestDXF:
    def test_sample_dxf(self, tmp_path):
        from engine.dxf_tools import make_sample_dxf, read_dxf
        p = make_sample_dxf(tmp_path / "g.dxf")
        r = read_dxf(p)
        layers = {l["layer"]: l for l in r["values"]["layers"]}
        assert layers["LOTS"]["closed_count"] == 6
        assert layers["LOTS"]["closed_areas_m2"] == [150.0] * 6
        assert layers["LOTS"]["closed_total_area_m2"] == 900.0
        assert layers["CL-ROAD"]["total_length_m"] == 147.124  # 100 + 30·π/2
        assert layers["DRAIN"]["total_length_m"] == 50.0
        assert layers["EDGE-PAVT"]["total_length_m"] == 294.248
        assert len(layers["POINTS"]["points"]) == 8
        assert layers["POINTS"]["points"][1] == {"x": 20.0, "y": 0.0}
        assert r["formula"] and r["disclaimer"]

    def test_committed_sample_matches(self):
        from engine.dxf_tools import read_dxf
        r = read_dxf(ROOT / "sample_data" / "greenfield_sample.dxf")
        assert r["values"]["closed_shapes"] == 6

    def test_other_entities(self, tmp_path):
        import ezdxf
        from engine.dxf_tools import read_dxf
        doc = ezdxf.new()
        doc.header["$INSUNITS"] = 4  # mm
        m = doc.modelspace()
        m.add_arc((0, 0), 1000, 0, 90, dxfattribs={"layer": "A"})
        m.add_circle((0, 0), 1000, dxfattribs={"layer": "C"})
        m.add_polyline2d([(0, 0), (1000, 0), (1000, 1000), (0, 1000)], close=True, dxfattribs={"layer": "P"})
        m.add_lwpolyline([(0, 0, 1), (2000, 0, 1)], format="xyb", close=True, dxfattribs={"layer": "R"})  # full circle d=2 m
        p = tmp_path / "o.dxf"
        doc.saveas(p)
        r = read_dxf(p)
        L = {l["layer"]: l for l in r["values"]["layers"]}
        assert L["A"]["total_length_m"] == 1.571
        assert L["C"]["closed_areas_m2"] == [3.142]
        assert L["P"]["closed_areas_m2"] == [1.0]
        assert L["R"]["closed_areas_m2"] == [3.142] and L["R"]["total_length_m"] == 6.283
        assert r["conversions"]

    def test_errors(self, tmp_path):
        import ezdxf
        from engine.dxf_tools import read_dxf
        with pytest.raises(ARIAError, match="not found"):
            read_dxf(tmp_path / "none.dxf")
        bad = tmp_path / "bad.dxf"
        bad.write_text("not a dxf")
        with pytest.raises(ARIAError, match="cannot read"):
            read_dxf(bad)
        empty = tmp_path / "empty.dxf"
        d = ezdxf.new()
        d.header["$INSUNITS"] = 0
        d.saveas(empty)
        with pytest.raises(ARIAError, match="no entities"):
            read_dxf(empty)


# ------------------------------------------------------------------ CSV
class TestCSV:
    def test_sample_cross_sections(self):
        from engine.csv_tools import parse_cross_sections
        inp = parse_cross_sections((ROOT / "sample_data" / "cross_sections_sample.csv").read_text(encoding="utf-8"))
        assert inp["stations"] == [0, 20, 40, 60, 80, 100] and inp["station_unit"] == "m"
        inp.pop("labels")
        assert inp.pop("notes") == []
        r = run_tool("earthworks_average_end_area", inp)
        assert r["values"]["cut_volume_m3"] == 757.0 and r["values"]["fill_volume_m3"] == 342.0

    def test_chainage_and_imperial(self):
        from engine.csv_tools import parse_cross_sections
        inp = parse_cross_sections("station,cut_area_m2\n0+000,1\n0+020,2\n1+000,3\n")
        assert inp["stations"] == [0, 20, 1000] and "fill_areas" not in inp
        imp = parse_cross_sections("station_ft,fill_area_ft2\n0,1\n100,\n")
        assert imp["station_unit"] == "ft" and imp["fill_areas"] == [1, 0]

    @pytest.mark.parametrize("text,msg", [
        ("", "empty"), ("station_m\n", "no data rows"), ("a,b\n1,2\n", "station column"),
        ("station_m,x\n0,1\n", "cut_area_m2"), ("station_m,cut_area_m2\n0,abc\n", "row 2"),
    ])
    def test_cross_section_errors(self, text, msg):
        from engine.csv_tools import parse_cross_sections
        with pytest.raises(ARIAError, match=msg):
            parse_cross_sections(text)

    def test_items(self):
        from engine.csv_tools import parse_items
        items = parse_items((ROOT / "sample_data" / "items_sample.csv").read_text(encoding="utf-8"))
        assert items[0] == {"desc": "Concrete (slab)", "qty": 3.78, "unit": "m3", "price_code": "CON-01"}
        two = parse_items("description,qty,unit,unit_price\nA,2,m,10\n")
        assert two[0]["unit_price"] == "10"  # exact text, turned into Decimal by the estimate
        with pytest.raises(ARIAError, match="needs columns"):
            parse_items("x,y\n1,2\n")
        with pytest.raises(ARIAError, match="row 2"):
            parse_items("desc,qty,unit\nA,x,m\n")


# ------------------------------------------------------------------ document downloader (network faked)
def test_fetch_writes_sources(tmp_path, monkeypatch):
    from engine.codes import fetch
    monkeypatch.setattr(fetch, "KNOW", tmp_path)
    calls = []

    def fake_curl(url, out, prime=""):
        calls.append(url)
        if "gazzetta" in url:
            out.write_bytes(b"%PDF-1.4 fake")
            return True, "ok"
        return False, "blocked"
    monkeypatch.setattr(fetch, "_curl", fake_curl)
    assert fetch.main() == 0
    import json
    src = {s["id"]: s for s in json.loads((tmp_path / "sources.json").read_text(encoding="utf-8"))["sources"]}
    assert src["IT-NTC-2018"]["status"] == "downloaded" and len(src["IT-NTC-2018"]["sha256"]) == 64
    assert src["AU-AS"]["status"] == "paid, not included"
    assert src["US-ICC"]["status"] == "link only (read online)"
    assert src["PH-DPWH-BLUEBOOK"]["status"] == "manual download needed"
    assert src["AE-DBC-2021"]["status"] == "download failed" and "alt" in src["AE-DBC-2021"]["error"]
    # second run: already downloaded file is kept; 'only' keeps old status for others
    n = len(calls)
    fetch.main(["IT-NTC-2018"])
    assert len(calls) == n
    src2 = {s["id"]: s for s in json.loads((tmp_path / "sources.json").read_text(encoding="utf-8"))["sources"]}
    assert src2["AE-DBC-2021"]["status"] == "download failed"


def test_curl_wrapper_rejects_html(tmp_path, monkeypatch):
    import subprocess
    from engine.codes import fetch

    class R:
        returncode, stderr = 0, ""

    def fake_run(cmd, **kw):
        if "-o" in cmd:
            out = cmd[cmd.index("-o") + 1]
            if out.endswith(".part"):
                Path(out).write_bytes(b"<html>blocked")
        return R()
    monkeypatch.setattr(subprocess, "run", fake_run)
    ok, msg = fetch._curl("https://x/y.pdf", tmp_path / "y.pdf", prime="https://x/")
    assert not ok and "did not return a PDF" in msg

    def timeout(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)
    monkeypatch.setattr(subprocess, "run", timeout)
    assert fetch._curl("https://x/y.pdf", tmp_path / "y.pdf") == (False, "timeout")

    class Bad:
        returncode, stderr = 22, "404"
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: Bad())
    assert fetch._curl("https://x/y.pdf", tmp_path / "y.pdf") == (False, "404")
