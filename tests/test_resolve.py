import pytest

from rag_publications.resolve import AmbiguousDocument, DocumentNotFound, resolve_document

BENZAI = "3fa9c1" + "0" * 58
CHERIF = "a41f7c" + "0" * 58
VARET = "8b21e0" + "0" * 58
OTHER = "3fa9c2" + "0" * 58


@pytest.fixture
def store_with_docs(store, make_doc):
    common = dict(doc_type="article", page_count=1, parser="t", author_aliases={}, author_distinct=set())
    for doc_id, path, title in [
        (BENZAI, "benzai_jcim.pdf", "BenzAI: design de benzénoïdes"),
        (CHERIF, "these_CHERIF (1).pdf", "Une thèse sur les CSP"),
        (VARET, "sub/these_adrien_varet.pdf", "Une thèse sur les benzénoïdes"),
        (OTHER, "cp2014a.pdf", "Decomposition"),
    ]:
        d = make_doc(title=title)
        store.save_document(doc_id, path, d, d, **common)
    return store


def test_by_filename_with_or_without_ext(store_with_docs):
    assert resolve_document(store_with_docs, "benzai_jcim") == BENZAI
    assert resolve_document(store_with_docs, "BENZAI_JCIM.pdf") == BENZAI


def test_filename_in_subfolder(store_with_docs):
    assert resolve_document(store_with_docs, "these_adrien_varet") == VARET


def test_filename_with_spaces_and_parens(store_with_docs):
    assert resolve_document(store_with_docs, "these_CHERIF (1)") == CHERIF


def test_by_hash_prefix(store_with_docs):
    assert resolve_document(store_with_docs, "3fa9c1") == BENZAI


def test_hash_prefix_too_short_is_not_used(store_with_docs):
    with pytest.raises(DocumentNotFound):
        resolve_document(store_with_docs, "3fa9c")


def test_by_title_fragment_accent_insensitive(store_with_docs):
    assert resolve_document(store_with_docs, "BenzAI") == BENZAI
    assert resolve_document(store_with_docs, "sur les CSP") == CHERIF


def test_ambiguous_lists_candidates(store_with_docs):
    with pytest.raises(AmbiguousDocument) as e:
        resolve_document(store_with_docs, "benzenoides")
    assert {c.id for c in e.value.candidates} == {BENZAI, VARET}


def test_not_found(store_with_docs):
    with pytest.raises(DocumentNotFound):
        resolve_document(store_with_docs, "zzz")


def test_superseded_documents_are_excluded(store_with_docs):
    store_with_docs.set_superseded(VARET, BENZAI)
    assert resolve_document(store_with_docs, "benzenoides") == BENZAI
