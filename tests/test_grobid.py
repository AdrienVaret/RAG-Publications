from pathlib import Path

import httpx
import pytest

from rag_publications.config import GrobidSettings
from rag_publications.parsing.base import ParseError
from rag_publications.parsing.grobid import GrobidParser


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_is_alive_false_when_unreachable(tmp_path):
    p = GrobidParser(GrobidSettings(url="http://127.0.0.1:1", timeout_s=2), tmp_path)
    assert p.is_alive() is False


def test_is_alive_true(tmp_path):
    p = GrobidParser(GrobidSettings(), tmp_path, _client(lambda r: httpx.Response(200, text="true")))
    assert p.is_alive() is True


def test_fetch_tei_writes_cache_and_reuses_it(tmp_path, sample_pdf):
    calls = []

    def handler(req):
        calls.append(req.url.path)
        return httpx.Response(200, content=b"<TEI/>")

    p = GrobidParser(GrobidSettings(), tmp_path, _client(handler))
    assert p.fetch_tei(sample_pdf, "abc") == b"<TEI/>"
    assert (tmp_path / "abc.tei.xml").read_bytes() == b"<TEI/>"
    p.fetch_tei(sample_pdf, "abc")
    assert calls == ["/api/processFulltextDocument"]


def test_fetch_tei_sends_options(tmp_path, sample_pdf):
    seen = {}

    def handler(req):
        seen["body"] = req.content
        return httpx.Response(200, content=b"<TEI/>")

    GrobidParser(GrobidSettings(consolidate_header=0), tmp_path, _client(handler)).fetch_tei(sample_pdf, "o")
    assert b'name="consolidateHeader"' in seen["body"] and b'name="teiCoordinates"' in seen["body"]


def test_fetch_tei_raises_parse_error_on_500(tmp_path, sample_pdf):
    p = GrobidParser(GrobidSettings(), tmp_path, _client(lambda r: httpx.Response(500, text="boom")))
    with pytest.raises(ParseError, match="500"):
        p.fetch_tei(sample_pdf, "x")
    assert not (tmp_path / "x.tei.xml").exists()


def test_fetch_tei_raises_parse_error_on_network_error(tmp_path, sample_pdf):
    def handler(req):
        raise httpx.ReadTimeout("trop long", request=req)

    p = GrobidParser(GrobidSettings(), tmp_path, _client(handler))
    with pytest.raises(ParseError, match="trop long"):
        p.fetch_tei(sample_pdf, "y")


@pytest.mark.grobid
def test_live_grobid_on_real_pdf(tmp_path):
    from rag_publications.config import load_settings

    s = load_settings()
    p = GrobidParser(s.grobid, tmp_path)
    if not p.is_alive():
        pytest.skip("GROBID non joignable")
    tei = p.fetch_tei(s.paths.pdf_dir / "ecai2004.pdf", "live")
    assert tei.startswith(b"<?xml") and b"<TEI" in tei


def test_unusable_tei_is_not_cached(tmp_path, sample_pdf):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200, content=b'<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body/></text></TEI>')

    p = GrobidParser(GrobidSettings(), tmp_path, _client(handler))
    for _ in range(2):
        with pytest.raises(ParseError):
            p.parse(sample_pdf, "vide")
    assert len(calls) == 2 and not (tmp_path / "vide.tei.xml").exists()


def test_has_cached(tmp_path):
    p = GrobidParser(GrobidSettings(), tmp_path)
    assert not p.has_cached("h")
    (tmp_path / "h.tei.xml").write_bytes(b"<TEI/>")
    assert p.has_cached("h")
