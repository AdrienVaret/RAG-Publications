"""Corrections manuelles persistantes (data/overrides.toml).

Toutes les décisions de l'utilisateur vivent ici, hors de la base, pour
survivre à `rag ingest --force` qui reconstruit SQLite de zéro.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

import tomli_w
from pydantic import BaseModel, ValidationError

from rag_publications.ingest.doctype import DocType
from rag_publications.parsing.models import Author, ParsedDocument


class OverridesError(Exception):
    """overrides.toml illisible ou invalide."""


class DocumentOverride(BaseModel):
    title: str | None = None
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    doc_type: DocType | None = None
    authors: list[str] | None = None


class Overrides(BaseModel):
    documents: dict[str, DocumentOverride] = {}
    merged: list[tuple[str, str]] = []
    ignored_duplicates: list[tuple[str, str]] = []
    author_aliases: dict[str, str] = {}
    author_distinct: list[tuple[str, str]] = []


def load_overrides(path: Path) -> Overrides:
    path = Path(path)
    if not path.exists():
        return Overrides()
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise OverridesError(f"{path} : TOML invalide ({e})") from e
    dup = raw.get("duplicates", {})
    authors = raw.get("authors", {})
    for section, value in (("duplicates", dup), ("authors", authors)):
        if not isinstance(value, dict):
            raise OverridesError(f"{path} : la section [{section}] doit être une table")
    try:
        return Overrides(
            documents=raw.get("documents", {}),
            merged=dup.get("merged", []),
            ignored_duplicates=dup.get("ignored", []),
            author_aliases=authors.get("aliases", {}),
            author_distinct=authors.get("distinct", []),
        )
    except ValidationError as e:
        raise OverridesError(f"{path} : valeur invalide ({e})") from e


def save_overrides(overrides: Overrides, path: Path) -> None:
    path = Path(path)
    data: dict = {}
    if overrides.documents:
        data["documents"] = {
            k: v.model_dump(exclude_none=True) for k, v in overrides.documents.items()
        }
    if overrides.merged or overrides.ignored_duplicates:
        data["duplicates"] = {
            "merged": [list(p) for p in overrides.merged],
            "ignored": [list(p) for p in overrides.ignored_duplicates],
        }
    if overrides.author_aliases or overrides.author_distinct:
        data["authors"] = {
            "aliases": dict(overrides.author_aliases),
            "distinct": [list(p) for p in overrides.author_distinct],
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(tomli_w.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def _author_from_string(full: str, position: int) -> Author:
    parts = full.split()
    return Author(
        forename=" ".join(parts[:-1]),
        surname=parts[-1] if parts else full,
        full_name=" ".join(parts),
        position=position,
    )


def apply_document_override(
    doc: ParsedDocument, doc_type: DocType, ov: DocumentOverride | None
) -> tuple[ParsedDocument, DocType]:
    """Applique les champs corrigés ; renvoie une copie, l'original n'est pas modifié."""
    if ov is None:
        return doc, doc_type
    update = {f: getattr(ov, f) for f in ("title", "year", "venue", "doi") if getattr(ov, f) is not None}
    if ov.authors is not None:
        update["authors"] = [_author_from_string(a, i) for i, a in enumerate(a for a in ov.authors if a.strip())]
    return doc.model_copy(update=update, deep=True), ov.doc_type or doc_type


def unknown_document_keys(overrides: Overrides, known_ids: set[str]) -> list[str]:
    return [k for k in overrides.documents if k not in known_ids]
