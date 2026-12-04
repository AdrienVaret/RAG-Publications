"""Accès aux fichiers PDF : inventaire, empreinte, informations de base."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pymupdf

_BLOCK = 1024 * 1024


def scan_pdfs(pdf_dir: Path) -> list[Path]:
    pdf_dir = Path(pdf_dir)
    if not pdf_dir.is_dir():
        return []
    return sorted(p for p in pdf_dir.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        while chunk := f.read(_BLOCK):
            h.update(chunk)
    return h.hexdigest()


def pdf_info(path: Path) -> tuple[int, str]:
    """Nombre de pages et texte de la première page ; (0, "") si le PDF est illisible."""
    try:
        with pymupdf.open(path) as doc:
            return doc.page_count, doc[0].get_text() if doc.page_count else ""
    except Exception:  # pymupdf lève des types variés selon la corruption
        return 0, ""
