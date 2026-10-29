"""Citation labels: table rows must never become section names (v1.0.1 fix).

The fixture text copies the layout of the pages that showed the bug (BP 220 IRR p.25-26 and the PD 1096 IRR
parking table). Tests marked `real_doc` also run on the real PDFs when they are on this PC.
"""
import re
from pathlib import Path

import pytest

from engine.kb import _heading, _heading_kind, _table_like, chunk_pages

ROOT = Path(__file__).resolve().parents[2]

# Layout of BP 220 IRR page 25-26 (lot types followed by a column of figures, then numbered items).
BP220_LIKE = """Section 5 Technical Guidelines and Standards for Subdivisions
4. Minimum Lot Area
4.1 Single
4.2 Duplex
4.3 Row house
8 m.
8 m.
4 m.
3 m.
6 m.
4 m.
5. Length of Block
Maximum length of block is 400 meters. However, blocks exceeding
250 meters shall be provided with a 2-meter alley approximately at midlength.
  6. Road Right-of-Way
Project Size Range
2.5 has. & below
Major Collector Minor
8 - 6.5
10 - 6.5
The minimum right-of-way of major roads shall be in accordance with the preceding table.
"""

# Layout of the PD 1096 IRR parking table (numbered rows with numbers in the text).
PARKING_LIKE = """RULE XIX - PARKING
1.1 Division A-1
1.2 Division A-2 Multi-family dwelling units
One (1) car parking slot for every unit.
4.1 Division D-1 Mental hospitals,
4.2 Division D-2 Public hospital One (1) off- street cum on-site car
6.5 Optional 0.5 Optional 0.5
"""


def _sections(text):
    return [(sec, body) for _, sec, body in chunk_pages([text])]


def test_table_rows_are_not_headings():
    assert _heading("4.3 Row house", ["8 m.", "8 m.", "4 m.", "3 m."]) is None
    assert _heading("6.5 Optional 0.5 Optional 0.5") is None
    assert _heading("1.2 Division A-2 Multi-family dwelling units") is None
    assert _heading("4.1 Division D-1 Mental hospitals,") is None
    assert _heading("4.3 Division D-3 Nursing homes for") is None


def test_real_headings_still_work():
    assert _heading("4.1.6.1.3 Copriferro e interferro", ["L'armatura resistente deve essere protetta"]) \
        == "4.1.6.1.3 Copriferro e interferro"
    assert _heading("9.8.8.3 Height of Guards", ["Guards shall be not less than 900 mm high."]) \
        == "9.8.8.3 Height of Guards"
    assert _heading_kind("SECTION 5. Roads")[1] == "keyword"
    assert _heading_kind("§ 1926.652 Requirements for protective systems.")[1] == "keyword"
    assert _heading_kind("6. Road Right-of-Way", ["Project Size Range", "The minimum right-of-way"])[1] == "boundary"
    assert _heading_kind("1. The owner shall submit the plans.") is None  # a sentence, not a heading


def test_table_like():
    assert _table_like(["8 m.", "8 m.", "4 m.", "3 m."])
    assert _table_like(["10", "6.5", "Minor", "8"])
    assert not _table_like(["Maximum length of block is 400 meters.", "However, blocks exceeding"])
    assert not _table_like([])


def test_bp220_layout_never_cites_row_house():
    secs = _sections(BP220_LIKE)
    for sec, body in secs:
        assert "Row house" not in sec
        assert not re.search(r"\d", sec.split(" ", 1)[1] if " " in sec else "") or sec.startswith("Section 5")
        if "right-of-way of major roads" in body:
            assert sec == ""  # unsure -> document + page only


def test_parking_layout_has_no_numbered_row_labels():
    for sec, _ in _sections(PARKING_LIKE):
        assert sec in ("", "RULE XIX PARKING")


def test_stale_label_is_dropped():
    pages = ["4.1.6.1.3 Copriferro e interferro\nTesto del paragrafo."] + ["solo testo senza titoli"] * 7
    out = list(chunk_pages(pages))
    assert out[0][1].startswith("4.1.6.1.3")
    assert out[-1][1] == ""  # 7 pages later the numbered label is no longer trusted


def test_citation_text_without_section(kb_docs):
    from engine import kb
    k = kb_docs / "knowledge" / "ph"
    (k / "BP220_like.txt").write_text(BP220_LIKE, encoding="utf-8")
    kb.build_index(progress=lambda m: None)
    r = kb.search("PH", "right-of-way major roads preceding table")
    h = r["hits"][0]
    assert h["section"] == "" and h["citation"] == f"{h['document']}, page {h['page']}"
    r2 = kb.search("PH", "minor roads right-of-way meters")
    assert r2["hits"][0]["citation"].startswith("PD957 test, SECTION 5")


# ------------------------------------------------------------------ the real documents (skipped if absent)
def _real(name):
    p = ROOT / "knowledge" / "ph" / name
    if not p.exists():
        pytest.skip(f"{name} not on this PC")
    from engine.kb import extract_pages
    return extract_pages(p)


@pytest.mark.parametrize("name", ["BP220_IRR.pdf", "PD1096_IRR_2005.pdf", "PD957_IRR_2009.pdf"])
def test_real_ph_documents_have_no_table_row_labels(name):
    pages = _real(name)
    labels = {sec for _, sec, _ in chunk_pages(pages)}
    numbered = [s for s in labels if re.match(r"^\d{1,2}(\.\d{1,2})+\s", s)]
    assert not [s for s in numbered if re.search(r"\d", s.split(" ", 1)[1])], "numbered label with figures"
    assert not any("Row house" in s for s in labels)


def test_real_bp220_right_of_way_citation():
    pages = _real("BP220_IRR.pdf")
    for pno, sec, body in chunk_pages(pages):
        if "right -of-way of major roads" in body or "right-of-way of major roads" in body:
            assert sec == "" or "Right" in sec, (pno, sec)
