"""Citation labels must never show a wrong section name (v1.0.1). When ARIA is not sure, a citation is
"document, page N". Fixture text copies the layout of the pages that showed the bugs; the `real` tests run on
the real PDFs and on the built index when they are on this PC (skipped otherwise)."""
import os
import re
import sqlite3
from pathlib import Path

import pytest

from engine.kb import _heading, _heading_kind, _table_like, chunk_pages, suspicious_label

ROOT = Path(__file__).resolve().parents[2]

# BP 220 IRR p.25-26 layout: lot types followed by a column of figures, then numbered items.
BP220_LIKE = """Section 5 Technical Guidelines and Standards for Subdivisions
The following standards shall apply to all economic and socialized housing projects in the country.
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

# PD 1096 IRR parking table and cross-reference lines.
PD1096_LIKE = """RULE XIX - PARKING
The parking requirements of this Rule apply to all buildings and structures listed below.
1.1 Division A-1
1.2 Division A-2 Multi-family dwelling units
One (1) car parking slot for every unit.
4.1 Division D-1 Mental hospitals,
4.2 Division D-2 Public hospital One (1) off- street cum on-site car
6.5 Optional 0.5 Optional 0.5
Section 1.3 of this Rule) for every 25 beds of the hospital and the clinic.
Rule VIII )
Section 401 of the Code shall also apply to the parking area of the hospital.
GLOSSARY
Abutment - the part of a structure that supports the end of a span or arch.
Access - the means of entering a building or a lot from a street or road.
"""

NBC_LIKE = """9.8.8.3. Height of Guards
1) Except as provided in Sentences (2) and (3), guards shall be not less than 900 mm high.
Article 3.4.4.1 , between the vestibule and the exit, the fire separation shall be continuous.
Article 3.2.2.30 must nevertheless meet the requirements of this Part for the building height.
"""

CALTRANS_LIKE = """90-1.02B Materials
The concrete materials must comply with the requirements of this section for all structures.
Section 4 provides detailed information on the materials used in the mix.
Section 61-2 does not apply to the drainage pipe work in this contract.
"""


def _labels(text):
    return [(sec, body) for _, sec, body in chunk_pages([text])]


def test_cross_references_are_not_headings():
    for line in ["Section 1.3 of this Rule) for every 25 beds", "Rule VIII )", "Section 401 of the Code shall apply",
                 "Rule VIII and consult existing/applicable laws", "Section 208", "Article 3.4.4.1 , between the vestibule",
                 "Article 3.2.2.30 must nevertheless meet", "Section 4 provides detailed information",
                 "Section 61-2 does not apply", "Section 9-1.07 applies to asphalt",
                 "Section 201 of the National Building Code. Essentially"]:
        assert _heading(line, ["A long body sentence follows here with enough plain words in it."]) is None, line


def test_table_rows_are_not_headings():
    body = ["A long body sentence follows here with enough plain words in it."]
    assert _heading("4.3 Row house", ["8 m.", "8 m.", "4 m.", "3 m."]) is None
    assert _heading("4.1 Single", ["4.2 Duplex", "4.3 Row house", "8 m."]) is None
    assert _heading("6.5 Optional 0.5 Optional 0.5", body) is None
    assert _heading("1.2 Division A-2 Multi-family dwelling units", body) is None
    assert _heading("4.1 Division D-1 Mental hospitals,", body) is None
    assert _heading("20.7 MPa while roads may either be concrete of same", body) is None
    assert _heading("9.1 Minimum Water", ["Supply", "150", "lpcd"]) is None  # table cells, no sentence


def test_real_headings_still_work():
    assert _heading("4.1.6.1.3 Copriferro e interferro", ["L'armatura resistente deve essere protetta da un adeguato ricoprimento"]) \
        == "4.1.6.1.3 Copriferro e interferro"
    assert _heading("9.8.8.3. Height of Guards", ["1) Except as provided in Sentences (2) and (3), guards shall be"]) \
        == "9.8.8.3 Height of Guards"
    assert _heading("SECTION 701. Occupancy Classified", ["Buildings proposed for construction shall be identified"]) \
        == "SECTION 701 Occupancy Classified"
    assert _heading("SEC. 29 Right of Way to Public Road. - The owner or developer of a",
                    ["subdivision without access to any existing public road or street shall secure"]) \
        == "SEC. 29 Right of Way to Public Road"
    assert _heading_kind("6. Road Right-of-Way", ["Project Size Range", "The minimum right-of-way"])[1] == "item"
    assert _heading_kind("GLOSSARY")[1] == "boundary"
    assert _heading_kind("Table 4. Road Right-of-Way")[1] == "boundary"
    assert _heading_kind("1. The owner shall submit the plans.") is None


def test_table_like():
    assert _table_like(["8 m.", "8 m.", "4 m.", "3 m."])
    assert not _table_like(["Maximum length of block is 400 meters.", "However, blocks exceeding"])
    assert not _table_like([])


@pytest.mark.parametrize("text", [BP220_LIKE, PD1096_LIKE, NBC_LIKE, CALTRANS_LIKE])
def test_fixture_layouts_have_no_wrong_labels(text):
    for sec, body in _labels(text):
        assert not suspicious_label(sec), sec
        assert "Row house" not in sec and "Single" not in sec and "Division" not in sec


def test_items_and_glossary_end_the_section():
    labels = _labels(BP220_LIKE)
    assert labels[0][0].startswith("Section 5")
    row = [sec for sec, body in labels if "right-of-way of major roads" in body]
    assert row == [""]  # after "6. Road Right-of-Way": document + page only
    gl = [sec for sec, body in _labels(PD1096_LIKE) if "Abutment" in body]
    assert gl == [""]


def test_stale_label_is_dropped():
    pages = ["4.1.6.1.3 Copriferro e interferro\nL'armatura resistente deve essere protetta da un adeguato ricoprimento."] \
        + ["solo testo senza titoli, ma con parole normali"] * 5
    out = list(chunk_pages(pages))
    assert out[0][1].startswith("4.1.6.1.3")
    assert out[-1][1] == ""


def test_citation_text_without_section(kb_docs):
    from engine import kb
    (kb_docs / "knowledge" / "ph" / "BP220_like.txt").write_text(BP220_LIKE, encoding="utf-8")
    kb.build_index(progress=lambda m: None)
    h = kb.search("PH", "right-of-way major roads preceding table")["hits"][0]
    assert h["section"] == "" and h["citation"] == f"{h['document']}, page {h['page']}" and h["section_sure"] is False
    h2 = kb.search("PH", "minor roads right-of-way meters")["hits"][0]
    assert h2["citation"].startswith("PD957 test, SECTION 5") and h2["section_sure"] is True


def test_suspicious_label():
    assert suspicious_label("Section 1.3 of this Rule)") and suspicious_label("Rule VIII )")
    assert suspicious_label("Section 208") and suspicious_label("Article 3.4.4.1 , between")
    assert not suspicious_label("") and not suspicious_label("SECTION  701 Occupancy Classified")
    assert not suspicious_label("9.8.8.3 Height of Guards")


# ------------------------------------------------------------------ real documents (skipped if absent)
def _real_pages(name):
    p = ROOT / "knowledge" / "ph" / name
    if not p.exists():
        pytest.skip(f"{name} not on this PC")
    from engine.kb import extract_pages
    return extract_pages(p)


def _labels_by_page(name):
    out = {}
    for pno, sec, body in chunk_pages(_real_pages(name)):
        out.setdefault(pno, []).append((sec, body))
    return out


def test_real_bp220_pages_25_26_have_no_label():
    pages = _labels_by_page("BP220_IRR.pdf")
    for p in (25, 26):
        for sec, _ in pages.get(p, []):
            assert "Single" not in sec and "Row house" not in sec and "Duplex" not in sec, (p, sec)


def test_real_pd957_pages_22_24_have_no_table_labels():
    pages = _labels_by_page("PD957_IRR_2009.pdf")
    for p in (22, 24):
        for sec, _ in pages.get(p, []):
            assert "Single Detached" not in sec and "MPa" not in sec, (p, sec)


def test_real_pd1096_glossary_has_no_label():
    pages = _labels_by_page("PD1096_IRR_2005.pdf")
    for p in range(249, 262):
        for sec, _ in pages.get(p, []):
            assert sec == "", (p, sec)


@pytest.mark.parametrize("name", ["BP220_IRR.pdf", "PD1096_IRR_2005.pdf", "PD957_IRR_2009.pdf"])
def test_real_ph_documents_have_no_suspicious_labels(name):
    bad = [(p, s) for p, items in _labels_by_page(name).items() for s, _ in items if suspicious_label(s)]
    assert bad == []


def test_built_index_has_no_suspicious_labels():
    db = ROOT / "data" / "knowledge.db"
    if not db.exists():
        pytest.skip("no built index on this PC")
    con = sqlite3.connect(db)
    try:
        rows = con.execute("SELECT country, doc_name, page, section FROM chunks WHERE section != ''").fetchall()
    except sqlite3.OperationalError:
        pytest.skip("index is being rebuilt")
    bad = [r for r in rows if suspicious_label(r[3])]
    assert bad == [], bad[:10]


@pytest.mark.parametrize("country,query", [("PH", "parking slot hospital"), ("PH", "glossary abutment"),
                                           ("PH", "sidewalk compressive strength"), ("PH", "minimum level of completion"),
                                           ("CA", "guard height"), ("US", "trench slope protective system")])
def test_real_searches_have_no_wrong_sections(country, query, monkeypatch):
    db = ROOT / "data" / "knowledge.db"
    if not db.exists():
        pytest.skip("no built index on this PC")
    monkeypatch.setenv("ARIA_KB_DB", str(db))
    from engine import kb
    try:
        r = kb.search(country, query, 5)
    except Exception:  # noqa: BLE001 - index being rebuilt
        pytest.skip("index not ready")
    for h in r["hits"]:
        assert not suspicious_label(h["section"]), h["citation"]
        assert not re.search(r"Lighting|Artificial Ventilation|EFFECTIVITY", h["section"]) or "glossary" not in query, h


# ------------------------------------------------------------------ v1.0.1 review round 2
def test_ntc_doubled_digit_is_dropped():
    body = "Le azioni del vento sono convenzionalmente ricondotte ad azioni statiche equivalenti sulla costruzione."
    pages = ["3.2.4 COMBINAZIONE DELL'AZIONE SISMICA\n" + body,
             "33.3 AZIONI DEL VENTO\n" + body,          # drop-cap misread: the real number is 3.3
             "3.3.1 GENERALITÀ\n" + body]
    labels = [sec for _, sec, _ in chunk_pages(pages)]
    assert "33.3 AZIONI DEL VENTO" not in labels
    assert labels[0].startswith("3.2.4") and labels[-1].startswith("3.3.1")
    assert "" in labels  # the misread heading's text is cited by page only


def test_numbers_must_follow_document_order():
    from engine.kb import _in_order
    cands = [((1, 0), ("", (3, 2))), ((2, 0), ("", (33, 3))), ((3, 0), ("", (3, 3))), ((4, 0), ("", (3, 4)))]
    assert _in_order(cands) == {(1, 0), (3, 0), (4, 0)}


def test_nbc_running_header_is_ignored():
    from engine.kb import _heading_kind
    assert _heading_kind("3.4.6.6. Division B")[1] == "ignore"
    assert _heading_kind("Division B 4.5.1.1.")[1] == "ignore"
    pages = ["9.8.8.3. Height of Guards\n1) Except as provided in Sentences (2) and (3), guards shall be high.",
             "9.8.8.3. Division B\nmore text of the same article continues here on the next page, as usual."]
    labels = [sec for _, sec, _ in chunk_pages(pages)]
    assert all("Division" not in s for s in labels) and labels[-1] == "9.8.8.3 Height of Guards"


def test_rejected_heading_ends_the_old_label():
    pages = ["9.8.8.3. Height of Guards\n1) Except as provided in Sentences (2) and (3), guards shall be high.\n"
             "9.8.8.4. Openings\n4.5\n6.0\n7.1\n"
             "text that belongs to the openings article and not to the guards article at all."]
    out = list(chunk_pages(pages))
    assert out[-1][1] == ""  # not "9.8.8.3 Height of Guards"


def test_hyphen_cut_title_is_joined():
    from engine.kb import _heading
    assert _heading("§ 1926.502 Fall protection systems cri-",
                    ["teria and practices.", "(a) General. Fall protection systems required by this part shall comply"]) \
        == "§ 1926.502 Fall protection systems criteria"


def test_procedure_step_is_not_a_title():
    from engine.kb import _heading
    assert _heading("6.1.3 Place the container, several high", ["The technician places the container on the bench now."]) is None


def test_independent_audit_catches_bad_labels(tmp_path):
    from engine.kb_audit import problems
    con = sqlite3.connect(tmp_path / "a.db")
    con.execute("CREATE TABLE chunks (doc_id, doc_name, country, page, section, section_page, text)")
    rows = [("d", "Doc", "IT", 56, "33.3 AZIONI DEL VENTO", 56, "33.3 AZIONI DEL VENTO testo"),
            ("d", "Doc", "CA", 288, "3.4.6.6 Division B", 288, "3.4.6.6. Division B"),
            ("d", "Doc", "PH", 104, "Section 1.3 of this Rule)", 104, "Section 1.3 of this Rule)"),
            ("d", "Doc", "CA", 525, "4.1.8.8 Direction of Loading", 520, "other text"),
            ("d", "Doc", "CA", 844, "9.8.8.3 Height of Guards", 844, "9.8.8.3. Height of Guards 1) Except")]
    for r in rows:
        con.execute("INSERT INTO chunks VALUES (?,?,?,?,?,?,?)", r)
    con.execute("ALTER TABLE chunks ADD COLUMN rowid_ INTEGER")
    found = {p["section"]: p["problems"] for p in problems(con)}
    assert "33.3 AZIONI DEL VENTO" in found and "3.4.6.6 Division B" in found
    assert "Section 1.3 of this Rule)" in found
    assert any("not found on page 520" in w for w in found["4.1.8.8 Direction of Loading"])
    assert "9.8.8.3 Height of Guards" not in found


def test_built_index_passes_independent_audit():
    db = ROOT / "data" / "knowledge.db"
    if not db.exists():
        pytest.skip("no built index on this PC")
    from engine.kb_audit import problems
    con = sqlite3.connect(db)
    try:
        bad = problems(con)
    except sqlite3.OperationalError:
        pytest.skip("index is being rebuilt or is an old version")
    assert bad == [], bad[:10]


@pytest.mark.parametrize("country,query,forbidden", [
    ("IT", "wind load", r"^33\.|^66\.|^22\."), ("IT", "snow load", r"^33\."), ("IT", "seismic foundation", r"^66\."),
    ("CA", "handrail height", r"Division [A-C]$"), ("CA", "guard height", r"Division [A-C]$"),
])
def test_real_searches_no_misread_or_header_labels(country, query, forbidden, monkeypatch):
    db = ROOT / "data" / "knowledge.db"
    if not db.exists():
        pytest.skip("no built index on this PC")
    monkeypatch.setenv("ARIA_KB_DB", str(db))
    from engine import kb
    try:
        hits = kb.search(country, query, 6)["hits"]
    except Exception:  # noqa: BLE001
        pytest.skip("index not ready")
    for h in hits:
        assert not re.search(forbidden, h["section"]), h["citation"]


def test_blank_line_before_heading_does_not_keep_old_label():
    body = "Upon verified complaint filed by a buyer, the Authority may suspend the license to sell."
    pages = ["SEC. 8. Suspension of License to Sell.\n" + body, " \nSEC. 9. Revocation of Registration.\n" + body]
    out = list(chunk_pages(pages))
    assert out[-1][1] == "SEC. 9 Revocation of Registration" and "SEC. 9" in out[-1][2]


def test_circolare_glyph_and_double_prefix_headings():
    from engine.kb import _heading, normalize_heading_line
    body = ["Il vento, la cui direzione si considera di regola orizzontale, esercita sulle costruzioni azioni."]
    assert normalize_heading_line("C3.3/g3 AZIONI DEL VENTO ") == "C3.3 AZIONI DEL VENTO"
    assert _heading("C3.3/g3 AZIONI DEL VENTO ", body) == "C3.3 AZIONI DEL VENTO"
    assert _heading("CC4.4.8.2 VERIFICHE DI STABILITÀ", body) == "C4.4.8.2 VERIFICHE DI STABILITÀ"
    pages = ["C3.2.3.2.1 Spettro di risposta elastico in accelerazione\n" + body[0],
             "C3.3/g3 AZIONI DEL VENTO \n" + body[0] + "\nC3.3.1/g3 VELOCITÀ BASE DI RIFERIMENTO \n" + body[0]]
    labels = [sec for _, sec, _ in chunk_pages(pages)]
    assert "C3.3 AZIONI DEL VENTO" in labels and labels.count("C3.2.3.2.1 Spettro di risposta elastico in accelerazione") == 1


def test_small_caps_join_is_safe():
    from engine.kb import _join_small_caps
    assert _join_small_caps("C OPRIFERRO E MINIMI DI ARMATURA") == "COPRIFERRO E MINIMI DI ARMATURA"
    assert _join_small_caps("V ERIFICHE") == "VERIFICHE"
    assert _join_small_caps("A ZIONI") == "A ZIONI"  # "A" can be a word: left as printed


def test_span_check_finds_later_heading():
    from engine.kb_audit import later_headings
    assert later_headings("C3.2.3.2.1 Spettro\ntesto\nC3.3/g3 AZIONI DEL VENTO", "C3.2.3.2.1 Spettro") == ["C3.3"]
    assert later_headings("9.8.8.3. Height of Guards\nDivision B 9.8.8.4.\ntext", "9.8.8.3 Height of Guards") == []


def test_long_line_starting_with_section_number_ends_label():
    from engine.kb import _heading_kind
    long_line = ("7.2.1. Per assicurare l'efficacia di tale dissipazione, in tali zone e richiesta la verifica "
                 "dei dettagli costruttivi indicati nel seguito per ogni tipologia strutturale")
    assert len(long_line) > 120 and _heading_kind(long_line) == ("", "boundary")


# v1.0.2 independent review: Circolare p.66 prints the heading C3.3.8.1.7 as font glyph codes.
CIRCOLARE_P66 = ("C3.3.8.1.6 Coperture a falde multiple\n"
                 "Per le coperture a falde multiple si possono adottare i coefficienti di pressione delle coperture.\n"
                 "/g5/g345/g495/g345/g495/g350/g495/g343/g495/g349 Coperture a volta cilindrica\n"
                 "Per le coperture a volta cilindrica si adottano i coefficienti di pressione della figura seguente.\n")


def test_glyph_coded_heading_ends_the_old_label():
    out = list(chunk_pages([CIRCOLARE_P66]))
    for _, sec, text in out:
        if "volta cilindrica" in text:
            assert sec == "", (sec, text)  # never "C3.3.8.1.6 Coperture a falde multiple"
    assert out[0][1] == "C3.3.8.1.6 Coperture a falde multiple"


def test_glyph_bullets_are_not_boundaries():
    assert _heading_kind("/g16/g3 delle opere di fondazione;") is None


def test_caltrans_section_title_lines_end_the_old_label():
    body = "The Contractor shall furnish all labor, materials, tools and equipment needed for this work."
    page = ("73-10.04 PAYMENT\nPayment for this work is included in the payment for the curb.\n"
            "74 PUMPING EQUIPMENT AND CONTROLS\n74-1 GENERAL\n" + body + "\n")
    out = list(chunk_pages([page]))
    for _, sec, text in out:
        if "PUMPING" in text or "Contractor" in text:
            assert sec == "", (sec, text)
    assert _heading_kind("12 TEMPORARY TRAFFIC CONTROL") == ("", "boundary")


def test_audit_sees_headings_the_labeller_cannot_read():
    from engine.kb_audit import later_headings
    assert later_headings(CIRCOLARE_P66, "C3.3.8.1.6 Coperture a falde multiple") == ["C3.3.8.1.7"]
    assert later_headings("73-10.04 PAYMENT\ntext\n74 PUMPING EQUIPMENT AND CONTROLS", "73-10.04 PAYMENT") == ["74"]
    assert later_headings("9.8.8.3. Height of Guards\nGuards shall be 1 070 mm high.\n9.8.8.4.\nOpenings in Guards",
                          "9.8.8.3 Height of Guards") == ["9.8.8.4"]
    # a wrapped reference is not a heading: "... come specificato al §" / "11.8." / "Devono ..."
    assert later_headings("4.1.10.2.2 Prodotti\ncome specificato al §\n11.8.\nDevono essere prodotti",
                          "4.1.10.2.2 Prodotti") == []
    assert later_headings("RULE II ADMINISTRATION\ntext\nRULE III - PERMITS AND INSPECTION", "RULE II ADMINISTRATION") == ["III"]


def test_small_caps_vowels_joined_only_when_safe():
    from engine.kb import _join_small_caps
    assert _join_small_caps("U NIONI SALDATE") == "UNIONI SALDATE"
    assert _join_small_caps("I NDAGINI E PROVE GEOTECNICHE IN SITO") == "INDAGINI E PROVE GEOTECNICHE IN SITO"
    assert _join_small_caps("I MPALCATO") == "IMPALCATO"
    assert _join_small_caps("I DISPOSITIVI") == "I DISPOSITIVI"  # "I" is a word: left as printed
    assert _join_small_caps("A ZIONI") == "A ZIONI"


def test_running_page_header_is_not_a_label():
    body = "The Contractor shall furnish all labor, materials, tools and equipment needed for this work."
    hdr = "SECTION 7 LEGAL RELATIONS AND RESPONSIBILITY TO THE PUBLIC"
    pages = [f"{hdr}\n7-1.02I Equal Opportunity\n{body}", f"{hdr}\n{body}\n7-1.02J  Reserved\n7-1.02K  Labor Code\n{body}",
             f"{hdr}\n{body}"]
    labels = {sec for _, sec, _ in chunk_pages(pages)}
    assert not any(s.startswith("SECTION 7") for s in labels), labels
    assert "7-1.02I Equal Opportunity" in labels and "7-1.02K Labor Code" in labels


def test_caltrans_one_digit_and_nested_numbers_are_read():
    nxt = ["The power supply must have the following parts and must be tested before use."]
    assert _heading("7-1.02K  Labor Code", nxt) == "7-1.02K Labor Code"
    assert _heading("78-3.02B(3)(c)  Power Supply", nxt) == "78-3.02B(3)(c) Power Supply"


def test_index_with_older_label_rules_is_rebuilt(kb_docs):
    """An index made by ARIA 1.0.1 (older label rules) is dropped and the server rebuilds it from the files."""
    import time
    from engine import kb, server
    con = kb.connect()
    assert con.execute("SELECT count(*) FROM documents").fetchone()[0] == 2
    con.execute("PRAGMA user_version = 2")  # pretend the index was made by v1.0.1
    con.commit()
    con.close()
    assert kb.needs_index()  # connect() dropped the old labels
    assert kb.documents() == []
    assert server.auto_reindex() is True
    for _ in range(100):
        if not server._state.get("indexing") and len(kb.documents()) == 2:
            break
        time.sleep(0.05)
    assert len(kb.documents()) == 2 and not kb.needs_index()
    assert server.auto_reindex() is False  # up to date: nothing to do
    con = kb.connect()
    assert con.execute("PRAGMA user_version").fetchone()[0] == kb.LABEL_VERSION
    con.close()


def test_auto_reindex_with_empty_library(tmp_env):
    from engine import server
    assert server.auto_reindex() is False


# ------------------------------------------------------------------ v1.0.3 citation coverage
BODY = "The owner shall comply with the requirements of this Section before any permit is issued by the office."


def _section_names(pages):
    return [sec for _, sec, _ in chunk_pages(pages)]


def test_repeated_numbering_ir_then_decree_both_labelled():
    """PD 1096 / PD 957: the IRR numbers its sections, then the full Decree (or another law) repeats the numbers.
    The later block keeps its section names only with the law's name printed before it."""
    irr = [f"SECTION {n}. Title {chr(65 + i)}rr\n{BODY}" for i, n in enumerate(range(101, 107))]
    decree = [f"SECTION {n}. Title {chr(65 + i)}ct\n{BODY}" for i, n in enumerate(range(101, 107))]
    labels = set(_section_names(irr + decree))
    assert "SECTION 101 Title Arr" in labels and "SECTION 105 Title Err" in labels  # the IRR is not lost
    assert not any(s.endswith("ct") for s in labels)  # no law name printed: document + page only
    named = ["REPUBLIC ACT NO. 544\nAN ACT TO REGULATE THE PRACTICE OF CIVIL ENGINEERING\n" + decree[0]] + decree[1:]
    labels = set(_section_names(irr + named))
    assert "SECTION 101 Title Act (RA 544)" in labels and "SECTION 106 Title Fct (RA 544)" in labels
    assert "SECTION 101 Title Arr" in labels


def test_numbered_table_is_not_a_restart():
    """NTC p.172: a table of numbered rows ("1.2 Nervature ...", "3.1 Sostegni ...") inside chapter 5 must not start a
    new numbering block; decimal numbers restart only after a "Part N" / "Section N" heading."""
    body = "Le azioni da considerare nella progettazione dei ponti ferroviari sono definite nel seguito del paragrafo."
    names = ["Primo", "Secondo", "Terzo", "Quarto", "Quinto", "Sesto", "Settimo", "Ottavo", "Nono"]
    pages = [f"5.{i}.1 Titolo {n}\n{body}" for i, n in enumerate(names, 1)]
    pages.append("\n".join(f"{a} Elemento {chr(70 + j)}\n{body}" for j, a in enumerate(["1.2", "3.1", "3.4", "4.1", "4.2", "4.3"])))
    labels = set(_section_names(pages))
    assert not any(s.startswith(("1.2 ", "3.1 ", "4.1 ")) for s in labels), labels


def test_decimal_restart_after_part_heading_is_kept():
    """NBC Division A then Division B: "Part 1 General" comes just before numbering starts again at 1.1."""
    body = "This Part applies to all buildings covered in this Code and to the work described in this Section."
    div_a = [f"1.{i}.1.1. Scope of Part {i} Works\n1) {body}" for i in range(1, 7)]
    div_b = [f"Part 1\nGeneral\n{body}\n" + "\n".join(f"1.{i}.1.1. Scope of Part {i} Rules\n1) {body}" for i in range(1, 7))]
    labels = set(_section_names(div_a + ["Division B\n" + div_b[0]]))
    assert "1.1.1.1 Scope of Part 1 Works" in labels and "Part 1 General (Division B)" in labels
    assert "1.6.1.1 Scope of Part 6 Rules (Division B)" in labels
    labels = set(_section_names(div_a + div_b))  # no Division name printed: the second block is page-only
    assert "1.1.1.1 Scope of Part 1 Works" in labels and not any("Rules" in s for s in labels)


def test_tiny_block_before_a_restart_is_dropped():
    """NBC preface: numbering examples ("3.5.2. Subsection", "3.5.2.1. Article") are not section names."""
    body = "This Part applies to all buildings covered in this Code and to the work described in this Section."
    preface = [f"3.5.2. Subsection\n{body}\n3.5.2.1. Article\n{body}"]
    code = [f"Part 1\nGeneral\n{body}\n" + "\n".join(f"1.{i}.1.1. Scope of Part {i} Rules\n1) {body}" for i in range(1, 7))]
    labels = set(_section_names(preface + code))
    assert not any(s.startswith("3.5.2") for s in labels), labels


def test_rule_with_title_on_next_line():
    body = "Residential subdivision projects shall conform with the following minimum design standards."
    assert _heading_kind("RULE I", ["MINIMUM DESIGN STANDARDS", "Section 1.  Design Standards", body]) == (
        "RULE I MINIMUM DESIGN STANDARDS", "keyword")
    assert _heading_kind("RULE I", ["Section 1.  Design Standards", body]) == ("", "boundary")  # no title


def test_list_of_parts_and_contents_lines_are_not_headings():
    body = "This Part applies to all buildings covered in this Code and to the work described in this Section."
    assert _heading_kind("Part 2 Objectives", ["Part 3 Functional Statements", body])[0] == ""
    assert _heading_kind("2.2. Objectives", ["2.2.1 . Objectives ........................ 2-2", body])[0] == ""


def test_nbc_article_title_may_have_commas_and_figures():
    s1 = "1) Except as permitted by Articles 3.2.2.48. to 3.2.2.55., a building classified as Group C shall conform."
    assert _heading("3.2.2.47. Group C, Any Height, Any Area, Sprinklered", [s1]) == \
        "3.2.2.47 Group C, Any Height, Any Area, Sprinklered"
    assert _heading("1.3.3.3. Application of Part 9", ["1) Part 9 of Division B applies to all buildings described."]) == \
        "1.3.3.3 Application of Part 9"
    assert _heading("9.10.13. Doors, Dampers and Other Closures", ["9.10.13.1. Closures", s1]) == \
        "9.10.13 Doors, Dampers and Other Closures"
    # without the NBC layout a title with commas is still refused
    assert _heading_kind("6.1.3 Place the container, several high", [s1]) == ("", "boundary")


def test_sentence_is_not_a_title():
    assert _heading("SECTION 1.  It is hereby declared a policy of the government to promote", [BODY]) is None


def test_article_headings():
    body = "This Act shall be known as the Civil Engineering Law and shall apply to all civil engineers."
    assert _heading("ARTICLE I. - TITLE OF THE ACT AND DEFINITION OF TERMS", [body]) == \
        "ARTICLE I TITLE OF THE ACT AND DEFINITION OF TERMS"
    assert _heading("Article 3.1.11.7. into compartments not more than 600 m2 in area", [body]) is None


def test_space_before_dot_still_ends_the_label():
    long_line = ("SECTION 27 .  Repeal.  - All laws, parts of laws, orders, ordinances, or regulations in conflict "
                 "with the provisions hereof are hereby repealed")
    assert len(long_line) > 120 and _heading_kind(long_line) == ("", "boundary")


def test_review_round1_table_rows_source_notes_and_fragments():
    """v1.0.3 review: NBC Table A-1.4.1.2.(1) rows, an OSHA source note after "Part 1911", OSHA appendix steps."""
    row = "4.1 Flammable solids Flammable solids Flammable solids"
    assert _heading_kind(row, ["4.2 Substances liable to spontaneous combustion are listed in this table."])[0] == ""
    assert _heading_kind("Part 1911", ["SOURCE: 55 FR 47687, Nov. 14, 1990, unless otherwise noted.", BODY])[0] == ""
    for t in ("1.1 This practice semi-qualitatively tests", "1.4.1 This method can be used for determination",
              "3.1.1.2 Any recommended limitations upon", "3.1.2.6 Although the respirable crystalline",
              "2.3.2.1 Current CDC guidelines (See Section"):
        assert _heading(t, [BODY]) is None, t
    assert _heading("9.8.8.3. Height of Guards", ["1) Every required guard shall be not less than 1 070 mm high."])


def test_audit_finds_table_rows_and_run_on_titles():
    from engine.kb_audit import runs_on
    assert runs_on("1.1 This practice semi-qualitatively tests\nthe face-piece fit of a respirator by using a test agent",
                   "1.1 This practice semi-qualitatively tests")
    assert not runs_on("9.8.8.3. Height of Guards\n1) Every required guard shall be not less than 1 070 mm high.",
                       "9.8.8.3 Height of Guards")


def test_review_round2_names_contents_and_run_on_titles():
    """v1.0.3 review round 2: each heading takes the Division / law printed nearest to it; Rule/Article headings
    take the law of the numbered heading after them; a contents page is not text; run-on titles are refused."""
    body = "This Part applies to all buildings covered in this Code and to the work described in this Section."
    div_a = [f"1.{i}.1.1. Scope of Part {i} Works\n1) {body}" for i in range(1, 7)]
    div_c = ["Division C\nPart 1\nGeneral\n" + body + "\n" +
             "\n".join(f"1.{i}.1.1. Scope of Part {i} Rules\n1) {body}" for i in range(1, 7))]
    part9 = ["Division B 9.1.1.1.\n9.1.1.1. Application of Part 9 Rules\n1) " + body]  # numbers go on, Division changes
    labels = set(_section_names(div_a + div_c + part9))
    assert "1.6.1.1 Scope of Part 6 Rules (Division C)" in labels
    assert "9.1.1.1 Application of Part 9 Rules (Division B)" in labels
    ra = ["REPUBLIC ACT NO. 544\nARTICLE I. - TITLE OF THE ACT AND DEFINITION OF TERMS\n" +
          "\n".join(f"SECTION {n}. Rule {chr(65 + n)}one\n{BODY}" for n in range(1, 7))]
    irr = [f"SECTION {n}. Title {chr(65 + i)}rr\n{BODY}" for i, n in enumerate(range(1, 7))]
    labels = set(_section_names(irr + ra))
    assert "ARTICLE I TITLE OF THE ACT AND DEFINITION OF TERMS (RA 544)" in labels and "SECTION 2 Rule Cone (RA 544)" in labels
    toc = ["Table of Contents\nPart 7 Plumbing Services\nPart 8 Safety Measures at Construction and Demolition Sites\n" + body]
    assert set(_section_names(toc)) == {""}
    assert _heading("2.1.2.4 Information from records of employment-",
                    ["related exposures and the results of earlier medical examinations of the employee.", BODY]) is None
    assert _heading("2.1.2.4 Medical history", ["the employer shall collect the work history of each employee.", BODY]) is None
    out = list(chunk_pages(irr + ra))
    assert not [sec for _, sec, text in out if "REPUBLIC ACT" in text and sec.endswith("rr")]  # the title ends the IRR


# ------------------------------------------------------------------ v1.0.4 clean-up
BP220_P27 = """9.  Water Supply
9.1 Minimum Water
Supply Req't.
9.2 Fire Protection
Demand
Mandatory connection to appropriate public water system. Each subdivision shall have at least an
operational deepwell and pump sets with sufficient capacity to provide ADD to all homeowners.
"""


def test_bp220_p27_table_row_is_not_a_section():
    assert not [sec for _, sec, _ in chunk_pages([BP220_P27]) if sec.startswith("9.2")]


def test_heading_after_refused_nbc_article_is_kept():
    page = ("9.23.15.1. Subflooring Required\n1) Subflooring shall be provided beneath finish flooring where the "
            "floor joists are spaced.\n9.23.15.2. Material Standards\n1) Except as provided in Sentence (2), "
            "wood-based panels for subflooring shall conform.\n")
    assert "9.23.15.2 Material Standards" in {sec for _, sec, _ in chunk_pages([page])}


def test_audit_catches_table_row_after_refused_sibling():
    from engine.kb_audit import _sibling_above
    assert _sibling_above([("9.2 Fire Protection", BP220_P27)], "9.2 Fire Protection") == "9.1"
    nbc = ("9.33.2. Required Heating Systems\n9.33.2.1. Required Heating Systems\n1) Residential buildings "
           "intended for use in the winter months shall be equipped with heating.\n9.33.3. Design Temperatures\n")
    assert _sibling_above([("9.33.3 Design Temperatures", nbc)], "9.33.3 Design Temperatures") is None


def test_split_words_are_joined_only_when_the_document_proves_it():
    from collections import Counter
    from engine.kb import _fix_split_words
    vocab = Counter({"engineers": 5, "engineer": 9, "provisions": 4, "provisio": 0, "secretary": 6, "civil": 8,
                     "fire": 9, "walls": 7, "firewalls": 3, "board": 5})
    assert _fix_split_words("ARTICLE II BOARD OF EXAMINERS FOR CIVIL ENGINEER S", vocab).endswith("CIVIL ENGINEERS")
    assert _fix_split_words("ARTICLE V MISCELLANEOUS PROVISIO NS", vocab).endswith("PROVISIONS")
    assert _fix_split_words("SECTION 203 Powers of the Se cretary", vocab).endswith("the Secretary")
    assert _fix_split_words("3.1.8 FIRE WALLS", vocab) == "3.1.8 FIRE WALLS"  # two real words stay apart


def test_title_cut_at_line_end_is_completed_safely():
    body = "The PLHCP should consult the following sources for further information on silica exposure."
    assert _heading("5.4 National Institute of Occupational", ["Safety and Health (NIOSH)", body]) == \
        "5.4 National Institute of Occupational Safety and Health (NIOSH)"
    # "Reserved" is the text of the section; a mixed-case caption under an ALL-CAPS title is not part of it
    assert _heading("12-4.02C(3)(l) Complete Conventional Highway Closure", ["Reserved", body]) == \
        "12-4.02C(3)(l) Complete Conventional Highway Closure"
    assert _heading("SECTION 29 TREATED PERMEABLE BASES", ["QC Testing Frequencies", body]) == \
        "SECTION 29 TREATED PERMEABLE BASES"


def test_decimal_items_in_dash_numbered_document_are_not_sections():
    body = "The Contractor shall furnish all labor, materials, tools and equipment needed for this work."
    pages = [f"{n}-1.01 General Rules {n}\n{body}\n1.2 Job site examination\n{body}" for n in range(10, 66)]
    labels = {sec for _, sec, _ in chunk_pages(pages)}
    assert "10-1.01 General Rules 10" in labels and not any(s.startswith("1.2") for s in labels)


def test_review_v104_split_words_stay_apart_when_the_document_writes_them_apart():
    from collections import Counter
    from engine.kb import _fix_split_words
    vocab = Counter({"b": 6487, "and": 13966, "band": 3, "o": 1484, "di": 10510, "odi": 2, "sopra": 122,
                     "disopra": 3, "engineers": 40, "engineer": 57, "s": 336, "provisions": 30, "provisio": 4, "ns": 20})
    pairs = Counter({("b", "and"): 900, ("o", "di"): 300, ("di", "sopra"): 80, ("engineer", "s"): 3, ("provisio", "ns"): 4})
    assert _fix_split_words("Section 1.3 Divisions A, B and C of this Code", vocab, pairs) == \
        "Section 1.3 Divisions A, B and C of this Code"
    assert _fix_split_words("7.9.5.3.1 Apparecchi d'appoggio o di vincolo fissi", vocab, pairs).endswith("o di vincolo fissi")
    assert _fix_split_words("5.2.2.9.2 Deragliamento al di sopra del ponte", vocab, pairs).endswith("al di sopra del ponte")
    assert _fix_split_words("ARTICLE II CIVIL ENGINEER S", vocab, pairs).endswith("ENGINEERS")
    assert _fix_split_words("ARTICLE V PROVISIO NS", vocab, pairs).endswith("PROVISIONS")


def test_review_v104_all_caps_title_does_not_take_a_sub_heading():
    body = "Per le costruzioni civili e industriali si devono adottare i criteri di progettazione indicati nel seguito."
    assert _heading("7.3.6.1 ELEMENTI STRUTTURALI (ST)", ["VERIFICHE DI RIGIDEZZA (RIG)", body]) == \
        "7.3.6.1 ELEMENTI STRUTTURALI (ST)"
    assert _heading("7.2.1 CARATTERISTICHE GENERALI DELLE COSTRUZIONI", ["REGOLARITÀ", body]) == \
        "7.2.1 CARATTERISTICHE GENERALI DELLE COSTRUZIONI"
    assert _heading("6.4.3.3 VERIFICHE AGLI STATI LIMITE ULTIMI (SLU) DELLE", ["FONDAZIONI SUPERFICIALI", body]) == \
        "6.4.3.3 VERIFICHE AGLI STATI LIMITE ULTIMI (SLU) DELLE FONDAZIONI SUPERFICIALI"


def test_review_v104_hyphen_in_compound_words():
    from collections import Counter
    from engine.kb import _resolve_soft, chunk_pages
    body = "(a) General. The requirements of this section shall apply to all work covered by this subpart here."
    pages = ["§ 1926.703 Requirements for cast-in-\nplace concrete.\n" + body,
             "§ 1926.707 Mechanical power-trans-\nmission apparatus.\n" + body + "\nThe transmission and the transmission."]
    labels = {sec for _, sec, _ in chunk_pages(pages)}
    assert "§ 1926.703 Requirements for cast-in-place" in labels
    assert "§ 1926.707 Mechanical power-transmission" in labels
    assert _resolve_soft("cast-in­place") == "cast-in-place"


def test_review_v104_audit_finds_glued_words_and_joined_subheadings():
    from collections import Counter
    from engine.kb_audit import glued_words, joined_subheading
    page = "Section 1.3. Divisions A, B and C of this Code\nThis Section applies to Divisions A, B and C."
    words = Counter({"b": 6000, "and": 9000, "band": 2})
    assert glued_words("Divisions A, Band C of this Code", page, words, Counter({("b", "and"): 900})) == ["Band"]
    assert glued_words("Divisions A, B and C of this Code", page, words, Counter({("b", "and"): 900})) == []
    p2 = "7.3.6.1 ELEMENTI STRUTTURALI (ST)\nVERIFICHE DI RIGIDEZZA (RIG)\nPer le costruzioni ..."
    assert joined_subheading("ELEMENTI STRUTTURALI (ST) VERIFICHE DI RIGIDEZZA (RIG)", p2, "7.3.6.1")
    assert not joined_subheading("ELEMENTI STRUTTURALI (ST)", p2, "7.3.6.1")


def test_line_with_only_a_hyphen_does_not_break_indexing():
    assert _heading_kind("-", ["continued text"]) in (None, ("", "boundary"))
    assert list(chunk_pages(["-\nSome ordinary text that goes on for a while without any heading at all here."]))


def test_title_cut_at_full_stop_is_not_extended():
    body = "Complaints or proceedings against owners, developers, dealers, brokers and salesmen shall be filed."
    assert _heading("Section 28. Complaints Against Owners, Developers. Dealers,", ["Brokers and Salesmen", body]) == \
        "Section 28 Complaints Against Owners, Developers"


def test_nbc_article_after_reserved_article_keeps_its_label():
    page = ("9.36.8.3. Definitions\n1) Reserved\n9.36.8.4. Building Envelope – General\n"
            "1) The building envelope shall be designed and constructed in conformance with Articles 9.36.2.1.\n")
    assert any(sec.startswith("9.36.8.4 Building Envelope") for _, sec, _ in chunk_pages([page]))
