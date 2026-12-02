from rag_publications.ingest.doctype import guess_doc_type


def test_preprint_from_arxiv_filename():
    assert guess_doc_type(None, None, "2408.11181v1.pdf", 12, "") == "preprint"


def test_thesis_from_filename_keyword():
    assert guess_doc_type("X", None, "these_CHERIF.pdf", 40, "") == "thesis"


def test_thesis_from_first_page_text():
    assert guess_doc_type("X", None, "Manuscrit.pdf", 40, "THÈSE pour obtenir le grade de docteur") == "thesis"


def test_thesis_from_page_count():
    assert guess_doc_type("X", None, "a.pdf", 180, "") == "thesis"


def test_book_chapter():
    assert guess_doc_type("X", "Springer", "volume-1-chapitre-17-Springer.pdf", 20, "") == "book_chapter"


def test_article():
    assert guess_doc_type("X", "CP 2020", "cp2020b.pdf", 16, "") == "article"


def test_other():
    assert guess_doc_type(None, None, "x.pdf", 3, "") == "other"


def test_english_word_these_is_not_a_thesis():
    assert guess_doc_type("On these problems", "CP", "cp2014a.pdf", 15, "We show that these results hold.") == "article"
