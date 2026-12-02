"""Détection heuristique du type de document."""

from __future__ import annotations

import re
from typing import Literal

from rag_publications.ingest.names import normalize_title

DocType = Literal["article", "thesis", "book_chapter", "preprint", "other"]
DOC_TYPES: tuple[str, ...] = ("article", "thesis", "book_chapter", "preprint", "other")

THESIS_PAGE_COUNT = 100
_ARXIV = re.compile(r"\d{4}\.\d{4,5}(v\d+)?")
# « these » sans accent n'est cherché que dans le nom de fichier : c'est aussi un mot anglais.
_THESIS_WORDS = ("thesis", "manuscrit", "doctorat", "phd")
_THESIS_ACCENTED = re.compile(r"\bthèse\b", re.IGNORECASE)
_CHAPTER_WORDS = ("chapter", "chapitre")


def _has_word(text: str, words: tuple[str, ...]) -> bool:
    tokens = set(normalize_title(text).split())
    return any(w in tokens for w in words)


def guess_doc_type(
    title: str | None, venue: str | None, filename: str, page_count: int, first_page_text: str
) -> DocType:
    stem = re.sub(r"[_\-.]", " ", filename)
    if _ARXIV.search(filename):
        return "preprint"
    texts = (title or "", stem, first_page_text)
    if (
        any(_has_word(t, _THESIS_WORDS) or _THESIS_ACCENTED.search(t) for t in texts)
        or _has_word(stem, ("these",))
        or page_count >= THESIS_PAGE_COUNT
    ):
        return "thesis"
    if _has_word(stem, _CHAPTER_WORDS) or _has_word(venue or "", _CHAPTER_WORDS):
        return "book_chapter"
    if venue or title:
        return "article"
    return "other"
