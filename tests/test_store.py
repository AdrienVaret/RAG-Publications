import pytest

from rag_publications.store.db import KnownDoc

SAVE = dict(doc_type="article", page_count=10, parser="grobid", author_aliases={}, author_distinct=set())


def save(store, doc_id, doc, path=None, **kw):
    args = {**SAVE, **kw}
    store.save_document(doc_id, path or f"{doc_id}.pdf", doc, doc, **args)


def test_save_and_read_back(store, parsed_doc):
    save(store, "h1", parsed_doc, "a.pdf")
    d = store.get_document("h1")
    assert d.title == parsed_doc.title and d.year == 2021 and d.doc_type == "article"
    assert [s.number for s in d.sections] == ["1", "2", "2.1"]
    assert (d.reference_count, d.figure_count) == (2, 1)
    assert d.authors == ["Philippe Jégou", "A Varet"]
    assert store.known_documents() == {"h1": KnownDoc("a.pdf", "ok")}
    assert store.get_extracted("h1") == parsed_doc


def test_resave_replaces_previous_version(store, parsed_doc):
    save(store, "h1", parsed_doc)
    save(store, "h1", parsed_doc)
    assert store.stats()["documents"] == 1 and len(store.get_document("h1").sections) == 3


def test_same_author_across_documents_is_linked(store, parsed_doc):
    save(store, "h1", parsed_doc)
    save(store, "h2", parsed_doc)
    [jegou] = store.list_authors("jegou")
    assert jegou.document_count == 2 and jegou.affiliations == ["LIS, Aix-Marseille Université"]


def test_ambiguous_author_creates_pending_review_without_merging(store, make_doc):
    save(store, "h1", make_doc(authors=[("Adrien", "Varet")]))
    save(store, "h2", make_doc(authors=[("A.", "Varet")]))
    [review] = store.pending_author_reviews()
    assert (review.mention_name, review.candidate_name) == ("A. Varet", "Adrien Varet")
    assert len(store.list_authors("varet")) == 2


def test_alias_from_overrides_links_directly(store, make_doc):
    save(store, "h1", make_doc(authors=[("Adrien", "Varet")]))
    save(store, "h2", make_doc(authors=[("A.", "Varet")]), author_aliases={"a varet": "adrien varet"})
    assert store.pending_author_reviews() == []
    assert store.list_authors("varet")[0].document_count == 2


def test_merge_authors(store, make_doc):
    save(store, "h1", make_doc(authors=[("Adrien", "Varet")]))
    save(store, "h2", make_doc(authors=[("A.", "Varet")]))
    review = store.pending_author_reviews()[0]
    store.merge_authors(review.candidate_id, review.mention_id)
    [author] = store.list_authors("varet")
    assert (author.document_count, author.aliases) == (2, ["a varet"])
    assert store.pending_author_reviews() == []


def test_reject_review(store, make_doc):
    save(store, "h1", make_doc(authors=[("Adrien", "Varet")]))
    save(store, "h2", make_doc(authors=[("A.", "Varet")]))
    store.set_review_status(store.pending_author_reviews()[0].id, "rejected")
    assert store.pending_author_reviews() == [] and len(store.list_authors("varet")) == 2


def test_delete_cascades_and_removes_orphan_authors(store, parsed_doc):
    save(store, "h1", parsed_doc)
    store.delete_document("h1")
    assert store.stats()["documents"] == 0 and store.list_authors() == []


def test_failure_in_save_rolls_back(store, parsed_doc, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(store, "_insert_references", boom)
    with pytest.raises(RuntimeError):
        save(store, "h1", parsed_doc)
    assert store.known_documents() == {} and store.list_authors() == []


def test_save_failure(store):
    store.save_failure("h9", "corrompu.pdf", "GROBID a répondu 500")
    assert store.known_documents() == {"h9": KnownDoc("corrompu.pdf", "failed")}
    [row] = store.list_documents(failed=True)
    assert row.parse_status == "failed" and store.get_document("h9").parse_error == "GROBID a répondu 500"
    assert store.stats()["failed"] == 1


def test_list_filters(store, make_doc):
    save(store, "h1", make_doc(title="A", authors=[("Philippe", "Jégou")]), doc_type="thesis")
    save(store, "h2", make_doc(title="B", authors=[("Cyril", "Terrioux")]))
    assert [r.id for r in store.list_documents(doc_type="thesis")] == ["h1"]
    assert [r.id for r in store.list_documents(author="jegou")] == ["h1"]
    assert [d.id for d in store.get_author_documents(store.list_authors("terrioux")[0].id)] == ["h2"]


def test_duplicates_and_superseded(store, make_doc):
    save(store, "h1", make_doc(title="Same"))
    save(store, "h2", make_doc(title="Same"))
    store.add_duplicate("h2", "h1", "doi")
    store.add_duplicate("h1", "h2", "doi")
    [dup] = store.pending_duplicates()
    assert (dup.doc_a, dup.doc_b, dup.reason) == ("h1", "h2", "doi")
    store.set_duplicate_status("h2", "h1", "merged")
    store.set_superseded("h2", "h1")
    assert store.pending_duplicates() == [] and [r.id for r in store.list_documents()] == ["h1"]


def test_document_summaries(store, parsed_doc):
    save(store, "h1", parsed_doc)
    [s] = store.document_summaries()
    assert (s.id, s.doi, s.author_names) == ("h1", "10.1/abc", {"philippe jegou", "a varet"})


def test_alias_survives_processing_order(store, make_doc):
    aliases = {"a varet": "adrien varet"}
    save(store, "h1", make_doc(authors=[("A.", "Varet")]), author_aliases=aliases)
    save(store, "h2", make_doc(authors=[("Adrien", "Varet")]), author_aliases=aliases)
    [author] = store.list_authors("varet")
    assert author.document_count == 2 and author.full_name == "Adrien Varet"
    assert store.pending_author_reviews() == []
