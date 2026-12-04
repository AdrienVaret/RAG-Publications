"""Accès à la base SQLite : tout ce qui lit ou écrit les fiches passe par ici."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from rag_publications.ingest.duplicates import DocSummary
from rag_publications.ingest.names import KnownAuthor, match_author, normalize_name, normalize_title, resolve_alias
from rag_publications.parsing.models import ParsedDocument

SCHEMA = Path(__file__).with_name("schema.sql")


@dataclass
class KnownDoc:
    path: str
    parse_status: Literal["ok", "failed"]


@dataclass
class DocRow:
    id: str
    file_path: str
    doc_type: str
    year: int | None
    title: str | None
    authors: list[str]
    parse_status: str


@dataclass
class SectionRow:
    number: str | None
    title: str
    level: int
    page_start: int | None
    page_end: int | None


@dataclass
class DocDetail(DocRow):
    venue: str | None = None
    doi: str | None = None
    abstract: str | None = None
    language: str | None = None
    page_count: int | None = None
    parse_error: str | None = None
    superseded_by: str | None = None
    sections: list[SectionRow] = field(default_factory=list)
    reference_count: int = 0
    figure_count: int = 0


@dataclass
class AuthorRow:
    id: int
    full_name: str
    normalized_name: str
    document_count: int
    aliases: list[str]
    affiliations: list[str]


@dataclass
class ReviewRow:
    id: int
    document_id: str
    document_file: str
    mention_id: int
    mention_name: str
    candidate_id: int
    candidate_name: str
    candidate_doc_count: int
    mention_normalized: str = ""
    candidate_normalized: str = ""


@dataclass
class DuplicateRow:
    doc_a: str
    doc_b: str
    reason: str
    file_a: str
    file_b: str
    title_a: str | None
    title_b: str | None


class Store:
    def __init__(self, db_path: Path):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA.read_text(encoding="utf-8"))

    def close(self) -> None:
        self.conn.close()

    # ------------------------------------------------------------------ écriture

    def save_document(
        self,
        doc_id: str,
        file_path: str,
        doc: ParsedDocument,
        extracted: ParsedDocument,
        doc_type: str,
        page_count: int,
        parser: str,
        author_aliases: dict[str, str],
        author_distinct: set[frozenset[str]],
    ) -> None:
        """Écrit la fiche complète dans une seule transaction (remplace une version précédente)."""
        with self.conn:
            self._delete(doc_id)
            self.conn.execute(
                """INSERT INTO documents (id, file_path, title, year, venue, doi, doc_type, language,
                       abstract, page_count, parser, parse_status, extracted_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ok', ?)""",
                (doc_id, file_path, doc.title, doc.year, doc.venue, doc.doi, doc_type, doc.language,
                 doc.abstract, page_count, parser, extracted.model_dump_json()),
            )
            self._insert_authors(doc_id, doc, author_aliases, author_distinct)
            self._insert_sections(doc_id, doc)
            self.conn.executemany(
                "INSERT INTO figures_tables (document_id, kind, label, caption, page) VALUES (?, ?, ?, ?, ?)",
                [(doc_id, f.kind, f.label, f.caption, f.page) for f in doc.figures],
            )
            self._insert_references(doc_id, doc)

    def _insert_authors(self, doc_id, doc, aliases, distinct) -> None:
        table_aliases = {
            r["alias"]: r["normalized_name"]
            for r in self.conn.execute(
                "SELECT a.alias, au.normalized_name FROM author_aliases a JOIN authors au ON au.id = a.author_id"
            )
        }
        all_aliases = {**table_aliases, **aliases}
        for author in doc.authors:
            norm = normalize_name(author.forename, author.surname)
            known = [KnownAuthor(r["id"], r["normalized_name"])
                     for r in self.conn.execute("SELECT id, normalized_name FROM authors")]
            m = match_author(norm, known, all_aliases, distinct)
            canonical = resolve_alias(norm, all_aliases)
            if m.kind == "exact":
                author_id = m.author_id
                if norm == canonical:
                    # La forme canonique arrive après un alias : elle devient le nom affiché.
                    self.conn.execute("UPDATE authors SET full_name = ? WHERE id = ? AND normalized_name = ?",
                                      (author.full_name, author_id, norm))
            elif canonical != norm:
                # Décision de l'utilisateur (alias) : on crée l'auteur sous son nom canonique, sans revue.
                author_id = self.conn.execute(
                    "INSERT INTO authors (full_name, normalized_name) VALUES (?, ?)", (author.full_name, canonical)
                ).lastrowid
                self.conn.execute("INSERT OR REPLACE INTO author_aliases (alias, author_id) VALUES (?, ?)",
                                  (norm, author_id))
            else:
                author_id = self.conn.execute(
                    "INSERT INTO authors (full_name, normalized_name) VALUES (?, ?)", (author.full_name, norm)
                ).lastrowid
                self.conn.executemany(
                    "INSERT INTO author_review (document_id, author_id, candidate_id) VALUES (?, ?, ?)",
                    [(doc_id, author_id, c) for c in m.candidates],
                )
            self.conn.execute(
                "INSERT INTO document_authors (document_id, author_id, position, affiliation) VALUES (?, ?, ?, ?)",
                (doc_id, author_id, author.position, author.affiliation),
            )

    def _insert_sections(self, doc_id: str, doc: ParsedDocument) -> None:
        ids: dict[int, int] = {}
        for s in doc.sections:
            ids[s.key] = self.conn.execute(
                """INSERT INTO sections (document_id, key, parent_id, level, number, title, page_start, page_end, ord)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (doc_id, s.key, ids.get(s.parent_key), s.level, s.number, s.title, s.page_start, s.page_end, s.order),
            ).lastrowid
            self.conn.executemany(
                "INSERT INTO paragraphs (section_id, text, page, ord) VALUES (?, ?, ?, ?)",
                [(ids[s.key], p.text, p.page, p.order) for p in s.paragraphs],
            )

    def _insert_references(self, doc_id: str, doc: ParsedDocument) -> None:
        self.conn.executemany(
            "INSERT INTO bib_references (document_id, title, authors_raw, year, venue, doi) VALUES (?, ?, ?, ?, ?, ?)",
            [(doc_id, r.title, r.authors_raw, r.year, r.venue, r.doi) for r in doc.references],
        )

    def save_failure(self, doc_id: str, file_path: str, error: str) -> None:
        with self.conn:
            self._delete(doc_id)
            self.conn.execute(
                "INSERT INTO documents (id, file_path, parse_status, parse_error) VALUES (?, ?, 'failed', ?)",
                (doc_id, file_path, error),
            )

    def delete_document(self, doc_id: str) -> None:
        with self.conn:
            self._delete(doc_id)

    def _delete(self, doc_id: str) -> None:
        self.conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        self.conn.execute("DELETE FROM authors WHERE id NOT IN (SELECT author_id FROM document_authors)")

    def add_duplicate(self, a: str, b: str, reason: str) -> None:
        a, b = sorted((a, b))
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO duplicate_candidates (doc_a, doc_b, reason) VALUES (?, ?, ?)", (a, b, reason)
            )

    def set_duplicate_status(self, a: str, b: str, status: str) -> None:
        a, b = sorted((a, b))
        with self.conn:
            self.conn.execute(
                "UPDATE duplicate_candidates SET status = ? WHERE doc_a = ? AND doc_b = ?", (status, a, b)
            )

    def update_path(self, doc_id: str, file_path: str) -> None:
        with self.conn:
            self.conn.execute("UPDATE documents SET file_path = ? WHERE id = ?", (file_path, doc_id))

    def set_superseded(self, drop_id: str, keep_id: str) -> None:
        with self.conn:
            self.conn.execute("UPDATE documents SET superseded_by = ? WHERE id = ?", (keep_id, drop_id))

    def merge_authors(self, keep_id: int, drop_id: int) -> None:
        """Rattache tous les documents de `drop` à `keep` ; le nom de `drop` devient un alias."""
        with self.conn:
            drop = self.conn.execute("SELECT normalized_name FROM authors WHERE id = ?", (drop_id,)).fetchone()
            if drop is None or keep_id == drop_id:
                return
            self.conn.execute("UPDATE document_authors SET author_id = ? WHERE author_id = ?", (keep_id, drop_id))
            self.conn.execute("UPDATE author_aliases SET author_id = ? WHERE author_id = ?", (keep_id, drop_id))
            self.conn.execute(
                "INSERT OR REPLACE INTO author_aliases (alias, author_id) VALUES (?, ?)",
                (drop["normalized_name"], keep_id),
            )
            self.conn.execute("DELETE FROM authors WHERE id = ?", (drop_id,))

    def remove_alias(self, alias: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM author_aliases WHERE alias = ?", (alias,))

    def set_review_status(self, review_id: int, status: str) -> None:
        with self.conn:
            self.conn.execute("UPDATE author_review SET status = ? WHERE id = ?", (status, review_id))

    # ------------------------------------------------------------------ lecture

    def known_documents(self) -> dict[str, KnownDoc]:
        return {r["id"]: KnownDoc(r["file_path"], r["parse_status"])
                for r in self.conn.execute("SELECT id, file_path, parse_status FROM documents")}

    def get_extracted(self, doc_id: str) -> ParsedDocument | None:
        r = self.conn.execute("SELECT extracted_json FROM documents WHERE id = ?", (doc_id,)).fetchone()
        return ParsedDocument.model_validate_json(r["extracted_json"]) if r and r["extracted_json"] else None

    def _doc_authors(self, doc_id: str) -> list[str]:
        return [r["full_name"] for r in self.conn.execute(
            """SELECT au.full_name FROM document_authors da JOIN authors au ON au.id = da.author_id
               WHERE da.document_id = ? ORDER BY da.position""", (doc_id,))]

    def _row(self, r) -> DocRow:
        return DocRow(r["id"], r["file_path"], r["doc_type"], r["year"], r["title"],
                      self._doc_authors(r["id"]), r["parse_status"])

    def list_documents(self, doc_type: str | None = None, author: str | None = None,
                       failed: bool = False) -> list[DocRow]:
        sql = "SELECT * FROM documents d WHERE d.superseded_by IS NULL"
        params: list = []
        if doc_type:
            sql += " AND d.doc_type = ?"
            params.append(doc_type)
        if failed:
            sql += " AND d.parse_status = 'failed'"
        if author:
            sql += """ AND d.id IN (SELECT da.document_id FROM document_authors da
                       JOIN authors au ON au.id = da.author_id WHERE au.normalized_name LIKE ?)"""
            params.append(f"%{normalize_title(author)}%")
        sql += " ORDER BY d.file_path"
        return [self._row(r) for r in self.conn.execute(sql, params)]

    def all_document_rows(self) -> list[DocRow]:
        """Tous les documents, y compris ceux retirés comme doublons (pour la désignation)."""
        return [self._row(r) for r in self.conn.execute("SELECT * FROM documents ORDER BY file_path")]

    def get_document(self, doc_id: str) -> DocDetail:
        r = self.conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if r is None:
            raise KeyError(doc_id)
        sections = [SectionRow(s["number"], s["title"], s["level"], s["page_start"], s["page_end"])
                    for s in self.conn.execute(
                        "SELECT * FROM sections WHERE document_id = ? ORDER BY ord", (doc_id,))]
        count = lambda table: self.conn.execute(  # noqa: E731
            f"SELECT COUNT(*) FROM {table} WHERE document_id = ?", (doc_id,)).fetchone()[0]
        base = self._row(r)
        return DocDetail(**base.__dict__, venue=r["venue"], doi=r["doi"], abstract=r["abstract"],
                         language=r["language"], page_count=r["page_count"], parse_error=r["parse_error"],
                         superseded_by=r["superseded_by"], sections=sections,
                         reference_count=count("bib_references"), figure_count=count("figures_tables"))

    def list_authors(self, filter: str | None = None) -> list[AuthorRow]:
        sql = "SELECT * FROM authors"
        params: list = []
        if filter:
            sql += " WHERE normalized_name LIKE ?"
            params.append(f"%{normalize_title(filter)}%")
        rows = []
        for a in self.conn.execute(sql + " ORDER BY normalized_name", params).fetchall():
            links = self.conn.execute(
                "SELECT COUNT(*), GROUP_CONCAT(DISTINCT affiliation) FROM document_authors WHERE author_id = ?",
                (a["id"],)).fetchone()
            aliases = [x[0] for x in self.conn.execute(
                "SELECT alias FROM author_aliases WHERE author_id = ? ORDER BY alias", (a["id"],))]
            affiliations = [x[0] for x in self.conn.execute(
                "SELECT DISTINCT affiliation FROM document_authors WHERE author_id = ? AND affiliation IS NOT NULL",
                (a["id"],))]
            rows.append(AuthorRow(a["id"], a["full_name"], a["normalized_name"], links[0], aliases, affiliations))
        return rows

    def get_author_documents(self, author_id: int) -> list[DocRow]:
        return [self._row(r) for r in self.conn.execute(
            """SELECT d.* FROM documents d JOIN document_authors da ON da.document_id = d.id
               WHERE da.author_id = ? AND d.superseded_by IS NULL ORDER BY d.year, d.file_path""", (author_id,))]

    def pending_author_reviews(self) -> list[ReviewRow]:
        return [ReviewRow(r["id"], r["document_id"], r["file_path"], r["author_id"], r["mention_name"],
                          r["candidate_id"], r["candidate_name"], r["n"], r["mention_norm"], r["candidate_norm"])
                for r in self.conn.execute(
                    """SELECT ar.*, d.file_path, m.full_name AS mention_name, c.full_name AS candidate_name,
                              m.normalized_name AS mention_norm, c.normalized_name AS candidate_norm,
                              (SELECT COUNT(*) FROM document_authors WHERE author_id = ar.candidate_id) AS n
                       FROM author_review ar JOIN documents d ON d.id = ar.document_id
                       JOIN authors m ON m.id = ar.author_id JOIN authors c ON c.id = ar.candidate_id
                       WHERE ar.status = 'pending' ORDER BY ar.id""")]

    def pending_duplicates(self) -> list[DuplicateRow]:
        return [DuplicateRow(r["doc_a"], r["doc_b"], r["reason"], r["fa"], r["fb"], r["ta"], r["tb"])
                for r in self.conn.execute(
                    """SELECT dc.*, a.file_path AS fa, b.file_path AS fb, a.title AS ta, b.title AS tb
                       FROM duplicate_candidates dc JOIN documents a ON a.id = dc.doc_a
                       JOIN documents b ON b.id = dc.doc_b WHERE dc.status = 'pending'""")]

    def document_summaries(self) -> list[DocSummary]:
        out = []
        for r in self.conn.execute("SELECT id, title, doi FROM documents WHERE parse_status = 'ok'").fetchall():
            names = {x[0] for x in self.conn.execute(
                """SELECT au.normalized_name FROM document_authors da JOIN authors au ON au.id = da.author_id
                   WHERE da.document_id = ?""", (r["id"],))}
            out.append(DocSummary(r["id"], r["title"], r["doi"], names))
        return out

    def stats(self) -> dict[str, int]:
        q = lambda sql: self.conn.execute(sql).fetchone()[0]  # noqa: E731
        return {
            "documents": q("SELECT COUNT(*) FROM documents WHERE superseded_by IS NULL"),
            "failed": q("SELECT COUNT(*) FROM documents WHERE parse_status = 'failed'"),
            "authors": q("SELECT COUNT(*) FROM authors"),
            "pending_reviews": q("SELECT COUNT(*) FROM author_review WHERE status = 'pending'"),
            "pending_duplicates": q("SELECT COUNT(*) FROM duplicate_candidates WHERE status = 'pending'"),
        }
