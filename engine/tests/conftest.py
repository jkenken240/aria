import pytest


@pytest.fixture
def tmp_env(tmp_path, monkeypatch):
    """Isolated data / knowledge / reports folders for one test."""
    for k, sub in (("ARIA_DATA_DIR", "data"), ("ARIA_KNOWLEDGE_DIR", "knowledge"), ("ARIA_REPORTS_DIR", "reports")):
        (tmp_path / sub).mkdir()
        monkeypatch.setenv(k, str(tmp_path / sub))
    monkeypatch.setenv("ARIA_ENV_FILE", str(tmp_path / ".env"))
    return tmp_path


PH_DOC = """PRESIDENTIAL DECREE 957 SAMPLE TEXT (test fixture, not the real law)
SECTION 1. Title
This is a test document.
SECTION 5. Roads and right-of-way
Minor roads in a subdivision shall have a minimum right-of-way of 8.00 meters.
Major roads shall have a minimum right-of-way of 10.00 meters.
"""

IT_DOC = """NORME TECNICHE TEST (test fixture)
4.1.6.1.3 Copriferro e interferro
L'armatura resistente deve essere protetta da un adeguato ricoprimento di calcestruzzo.
Il copriferro minimo deve rispettare la tabella C4.1.IV.
"""


@pytest.fixture
def kb_docs(tmp_env):
    from engine import kb
    k = tmp_env / "knowledge"
    (k / "ph").mkdir()
    (k / "it").mkdir()
    (k / "ph" / "PD957_test.txt").write_text(PH_DOC, encoding="utf-8")
    (k / "it" / "NTC_test.md").write_text(IT_DOC, encoding="utf-8")
    kb.build_index(progress=lambda m: None)
    return tmp_env
