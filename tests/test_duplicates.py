from rag_publications.ingest.duplicates import DocSummary, find_duplicates

A = DocSummary("a", "BenzAI: a program", "10.1/X", {"adrien varet"})


def test_same_doi_case_insensitive():
    assert find_duplicates(DocSummary("b", "Other", "10.1/x", set()), [A]) == [("a", "doi")]


def test_similar_title_and_shared_author():
    assert find_duplicates(DocSummary("c", "BenzAI : A program", None, {"adrien varet"}), [A]) == [("a", "titre+auteurs")]


def test_similar_title_without_shared_author_is_not_duplicate():
    assert find_duplicates(DocSummary("d", "BenzAI: a program", None, {"someone else"}), [A]) == []


def test_empty_titles_never_duplicates():
    a = DocSummary("a", None, None, {"x"})
    assert find_duplicates(DocSummary("b", None, None, {"x"}), [a]) == []


def test_document_is_not_its_own_duplicate():
    assert find_duplicates(A, [A]) == []
