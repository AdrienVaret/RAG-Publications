"""Détection des doublons logiques (signalés, jamais fusionnés automatiquement)."""

from __future__ import annotations

from dataclasses import dataclass, field

from rapidfuzz import fuzz

from rag_publications.ingest.names import normalize_title

TITLE_THRESHOLD = 92


@dataclass
class DocSummary:
    id: str
    title: str | None
    doi: str | None
    author_names: set[str] = field(default_factory=set)


def find_duplicates(doc: DocSummary, others: list[DocSummary]) -> list[tuple[str, str]]:
    found = []
    title = normalize_title(doc.title or "")
    for other in others:
        if other.id == doc.id:
            continue
        if doc.doi and other.doi and doc.doi.lower() == other.doi.lower():
            found.append((other.id, "doi"))
            continue
        other_title = normalize_title(other.title or "")
        if (
            title
            and other_title
            and fuzz.ratio(title, other_title) >= TITLE_THRESHOLD
            and doc.author_names & other.author_names
        ):
            found.append((other.id, "titre+auteurs"))
    return found
