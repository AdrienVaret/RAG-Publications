"""Normalisation des noms d'auteurs et des titres, rapprochement des auteurs."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

from rapidfuzz import fuzz

TYPO_THRESHOLD = 90


def _ascii_lower(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def _squash(text: str) -> str:
    text = re.sub(r"[^\w\s]", " ", text.replace(".", ""))
    return " ".join(text.replace("_", " ").split())


def normalize_name(forename: str, surname: str) -> str:
    """« prénom nom » en minuscules, sans accents ni ponctuation (« A. Varet » → « a varet »)."""
    return _squash(_ascii_lower(f"{forename} {surname}"))


def normalize_title(title: str) -> str:
    return _squash(_ascii_lower(title or ""))


@dataclass
class KnownAuthor:
    id: int
    normalized_name: str


@dataclass
class AuthorMatch:
    kind: Literal["exact", "ambiguous", "new"]
    author_id: int | None = None
    candidates: list[int] = field(default_factory=list)


def _split(normalized: str) -> tuple[list[str], str]:
    tokens = normalized.split()
    return tokens[:-1], tokens[-1] if tokens else ""


def _forenames_compatible(a: list[str], b: list[str]) -> bool:
    """Prénoms compatibles si l'un est l'initiale de l'autre (« a » ↔ « adrien »)."""
    if not a or not b:
        return True
    x, y = a[0], b[0]
    return x == y or (len(x) == 1 and y.startswith(x)) or (len(y) == 1 and x.startswith(y))


def resolve_alias(normalized: str, aliases: dict[str, str]) -> str:
    """Suit la chaîne d'alias (a → b → c) jusqu'au nom canonique ; s'arrête sur un cycle."""
    seen = {normalized}
    name = normalized
    while name in aliases and aliases[name] not in seen:
        name = aliases[name]
        seen.add(name)
    return name


def match_author(
    normalized: str,
    known: list[KnownAuthor],
    aliases: dict[str, str],
    distinct: set[frozenset[str]],
) -> AuthorMatch:
    name = resolve_alias(normalized, aliases)
    for k in known:
        if k.normalized_name == name:
            return AuthorMatch("exact", k.id)
    forenames, surname = _split(name)
    candidates = []
    for k in known:
        if frozenset({normalized, k.normalized_name}) in distinct or frozenset({name, k.normalized_name}) in distinct:
            continue
        k_forenames, k_surname = _split(k.normalized_name)
        same_person_shape = k_surname == surname and _forenames_compatible(forenames, k_forenames)
        if same_person_shape or fuzz.ratio(name, k.normalized_name) >= TYPO_THRESHOLD:
            candidates.append(k.id)
    if candidates:
        return AuthorMatch("ambiguous", None, candidates)
    return AuthorMatch("new")
