from pathlib import Path

import pytest

from rag_publications.config import Settings, load_settings

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def tmp_settings(tmp_path) -> Settings:
    s = load_settings(tmp_path / "config.toml")
    s.paths.pdf_dir.mkdir(parents=True, exist_ok=True)
    s.paths.parsed_dir.mkdir(parents=True, exist_ok=True)
    return s


@pytest.fixture
def sample_pdf(tmp_path) -> Path:
    import pymupdf

    path = tmp_path / "sample.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Solving CSP with Decomposition")
    doc.save(path)
    doc.close()
    return path


@pytest.fixture
def parsed_doc():
    from rag_publications.parsing.tei import tei_to_document

    return tei_to_document((FIXTURES / "sample.tei.xml").read_bytes())
