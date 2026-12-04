"""Interface commune des parseurs de PDF."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from rag_publications.parsing.models import ParsedDocument


class ParseError(Exception):
    """Le parseur n'a pas pu produire de document exploitable."""


class Parser(Protocol):
    name: str

    def parse(self, pdf_path: Path, doc_id: str) -> "ParsedDocument": ...
