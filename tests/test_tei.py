import pytest

from rag_publications.parsing.base import ParseError
from rag_publications.parsing.tei import tei_to_document
from tests.conftest import FIXTURES


@pytest.fixture
def sample_tei():
    return (FIXTURES / "sample.tei.xml").read_bytes()


def test_header(sample_tei):
    d = tei_to_document(sample_tei)
    assert d.title == "Solving CSP with Decomposition"
    assert [(a.forename, a.surname, a.position) for a in d.authors] == [("Philippe", "Jégou", 0), ("A", "Varet", 1)]
    assert d.authors[0].affiliation == "LIS, Aix-Marseille Université"
    assert (d.year, d.doi, d.language, d.venue) == (2021, "10.1/abc", "en", "Proceedings of CP 2021")
    assert d.abstract == "We study tree decompositions for CSP."
    assert d.keywords == ["CSP", "decomposition"]


def test_section_tree_and_pages(sample_tei):
    s = tei_to_document(sample_tei).sections
    assert [(x.number, x.level, x.parent_key) for x in s] == [("1", 1, None), ("2", 1, None), ("2.1", 2, 1)]
    assert (s[0].page_start, s[0].page_end, len(s[0].paragraphs)) == (1, 1, 2)
    assert [p.text for p in s[1].paragraphs] == ["We use hypertrees.", "Orphan paragraph continues the method."]


def test_figures_and_references(sample_tei):
    d = tei_to_document(sample_tei)
    assert d.figures[0].kind == "table" and d.figures[0].page == 3
    assert d.figures[0].caption == "Table 1 Results on benchmarks."
    assert len(d.references) == 2
    assert (d.references[0].title, d.references[0].authors_raw, d.references[0].year) == ("Hypertree width", "Georg Gottlob", 2002)
    assert d.references[1].doi == "10.2/xyz"


def test_doi_trailing_punctuation_is_stripped():
    # GROBID garde le point final de la phrase : « doi: 10.1007/s10732-021-09475-z. »
    tei = b"""<TEI xmlns="http://www.tei-c.org/ns/1.0"><teiHeader><fileDesc>
      <titleStmt><title type="main">T</title></titleStmt>
      <sourceDesc><biblStruct><monogr><imprint/></monogr>
        <idno type="DOI">10.1007/s10732-021-09475-z.</idno></biblStruct></sourceDesc>
    </fileDesc></teiHeader><text><body/><back><div><listBibl>
      <biblStruct><analytic><title>R</title></analytic><monogr><imprint/></monogr>
        <idno type="DOI"> 10.1007/978-3-030-58475-7_40.; </idno></biblStruct>
    </listBibl></div></back></text></TEI>"""
    d = tei_to_document(tei)
    assert d.doi == "10.1007/s10732-021-09475-z"
    assert d.references[0].doi == "10.1007/978-3-030-58475-7_40"


def test_invalid_xml_raises():
    with pytest.raises(ParseError):
        tei_to_document(b"not xml")


def test_empty_document_raises():
    with pytest.raises(ParseError):
        tei_to_document(b'<TEI xmlns="http://www.tei-c.org/ns/1.0"><teiHeader/><text><body/></text></TEI>')


def test_real_grobid_output_parses():
    real = FIXTURES / "real_ecai2004.tei.xml"
    if not real.exists():
        pytest.skip("fixture TEI réelle absente (GROBID indisponible)")
    d = tei_to_document(real.read_bytes())
    assert d.title and d.authors and len(d.sections) >= 3
