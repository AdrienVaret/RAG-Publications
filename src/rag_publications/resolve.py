"""Désignation d'un document par nom de fichier, préfixe de hash ou fragment de titre."""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from rag_publications.ingest.names import normalize_title
from rag_publications.store.db import DocRow, Store

MIN_HASH_PREFIX = 6
_HEX = re.compile(r"[0-9a-f]+")


class DocumentNotFound(Exception):
    pass


class AmbiguousDocument(Exception):
    def __init__(self, query: str, candidates: list[DocRow]):
        super().__init__(f"« {query} » correspond à {len(candidates)} documents")
        self.candidates = candidates


def _stem(file_path: str) -> str:
    name = PurePosixPath(file_path).name.lower()
    return name[:-4] if name.endswith(".pdf") else name


def resolve_document(store: Store, query: str) -> str:
    """Renvoie le hash du document désigné ; le premier critère qui donne un résultat l'emporte."""
    rows = store.list_documents()
    q = query.strip()
    q_lower = q.lower()
    q_stem = q_lower[:-4] if q_lower.endswith(".pdf") else q_lower
    q_title = normalize_title(q)

    levels = [
        [r for r in rows if _stem(r.file_path) == q_stem],
        [r for r in rows if r.id.startswith(q_lower)]
        if len(q_lower) >= MIN_HASH_PREFIX and _HEX.fullmatch(q_lower) else [],
        [r for r in rows if q_title and q_title in normalize_title(r.title or "")],
    ]
    for matches in levels:
        if len(matches) == 1:
            return matches[0].id
        if len(matches) > 1:
            raise AmbiguousDocument(q, matches)
    raise DocumentNotFound(f"aucun document ne correspond à « {q} »")
