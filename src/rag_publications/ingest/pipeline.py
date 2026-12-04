"""Orchestration de `rag ingest` : inventaire, analyse, enregistrement."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from rag_publications.config import Settings
from rag_publications.ingest.doctype import guess_doc_type
from rag_publications.ingest.duplicates import find_duplicates
from rag_publications.ingest.files import pdf_info, scan_pdfs, sha256_file
from rag_publications.ingest.plan import IngestPlan, plan_ingest, rel_path
from rag_publications.overrides import (
    Overrides,
    apply_document_override,
    load_overrides,
    unknown_document_keys,
)
from rag_publications.parsing.base import ParseError, Parser
from rag_publications.store.db import Store


class GrobidUnavailable(Exception):
    """Le parseur ne répond pas alors qu'il y a des PDF à analyser."""


@dataclass
class IngestReport:
    plan: IngestPlan
    processed: list[str] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)  # (chemin, erreur)
    removed: list[str] = field(default_factory=list)
    new_duplicates: list[tuple[str, str, str]] = field(default_factory=list)  # (doc, autre, raison)
    new_author_reviews: int = 0
    warnings: list[str] = field(default_factory=list)
    aborted: bool = False


def _pair_set(pairs) -> set[frozenset[str]]:
    return {frozenset(p) for p in pairs}


class NotReapplicable(Exception):
    """Pas de fiche extraite à corriger (document en échec d'analyse)."""


def reapply_document(settings: Settings, store: Store, doc_id: str) -> None:
    """Recalcule la fiche d'un document à partir de sa version extraite et des corrections actuelles.

    Utilisé par `rag docs set/unset`. Au jalon 2, c'est ici qu'on réindexera les chunks du document.
    """
    extracted = store.get_extracted(doc_id)
    if extracted is None:
        raise NotReapplicable(doc_id)
    detail = store.get_document(doc_id)
    overrides = load_overrides(settings.paths.overrides_path)
    pdf_path = settings.paths.pdf_dir / detail.file_path
    page_count, first_page = pdf_info(pdf_path) if pdf_path.exists() else (detail.page_count or 0, "")
    guessed = guess_doc_type(extracted.title, extracted.venue, Path(detail.file_path).name, page_count, first_page)
    doc, doc_type = apply_document_override(extracted, guessed, overrides.documents.get(doc_id))
    store.save_document(
        doc_id, detail.file_path, doc, extracted, doc_type, page_count, store_parser(store, doc_id),
        dict(overrides.author_aliases), _pair_set(overrides.author_distinct),
    )
    for keep, drop in overrides.merged:
        if doc_id in (keep, drop):
            store.set_superseded(drop, keep)


def store_parser(store: Store, doc_id: str) -> str:
    row = store.conn.execute("SELECT parser FROM documents WHERE id = ?", (doc_id,)).fetchone()
    return row["parser"] if row and row["parser"] else "grobid"


def run_ingest(
    settings: Settings,
    parser: Parser,
    store: Store,
    *,
    force: bool = False,
    confirm_removals: Callable[[list[tuple[str, str]]], bool],
    on_progress: Callable[[str, int, int], None] | None = None,
) -> IngestReport:
    overrides: Overrides = load_overrides(settings.paths.overrides_path)
    pdf_dir = settings.paths.pdf_dir
    on_disk = [(p, sha256_file(p)) for p in scan_pdfs(pdf_dir)]
    plan = plan_ingest(on_disk, store.known_documents(), pdf_dir, force)
    report = IngestReport(plan=plan)
    report.warnings += [f"doublon exact ignoré : {rel_path(p, pdf_dir)}" for p, _ in plan.exact_duplicates]

    todo = plan.to_process
    is_alive = getattr(parser, "is_alive", None)
    has_cached = getattr(parser, "has_cached", lambda doc_id: False)
    needs_parser = [h for _, h in todo if not has_cached(h)]
    if needs_parser and is_alive is not None and not is_alive():
        raise GrobidUnavailable()

    to_remove = list(plan.removed)
    on_disk_hashes = {h for _, h in on_disk}
    really_gone = [(h, p) for h, p in to_remove if h not in on_disk_hashes]  # avec --force, le reste est retraité
    if len(really_gone) > 1 and not confirm_removals(really_gone):
        report.aborted = True
        return report

    for doc_id, path in to_remove:
        store.delete_document(doc_id)
    report.removed = [path for _, path in really_gone]
    for _, _, old in plan.replaced:
        store.delete_document(old)
    for doc_id, path in plan.moved:
        store.update_path(doc_id, path)

    reviews_before = store.stats()["pending_reviews"]
    aliases = dict(overrides.author_aliases)
    distinct = _pair_set(overrides.author_distinct)
    decided = _pair_set(overrides.ignored_duplicates) | _pair_set(overrides.merged)

    for i, (path, doc_id) in enumerate(todo, start=1):
        rel = rel_path(path, pdf_dir)
        if on_progress:
            on_progress(rel, i, len(todo))
        try:
            extracted = parser.parse(Path(path), doc_id)
        except ParseError as e:
            store.save_failure(doc_id, rel, str(e))
            report.failed.append((rel, str(e)))
            continue
        page_count, first_page = pdf_info(path)
        doc_type = guess_doc_type(extracted.title, extracted.venue, Path(path).name, page_count, first_page)
        doc, doc_type = apply_document_override(extracted, doc_type, overrides.documents.get(doc_id))
        store.save_document(doc_id, rel, doc, extracted, doc_type, page_count, parser.name, aliases, distinct)
        report.processed.append(rel)

        summaries = store.document_summaries()
        me = next(s for s in summaries if s.id == doc_id)
        for other_id, reason in find_duplicates(me, summaries):
            if frozenset({doc_id, other_id}) in decided:
                continue
            store.add_duplicate(doc_id, other_id, reason)
            report.new_duplicates.append((doc_id, other_id, reason))

    for keep, drop in overrides.merged:
        store.set_superseded(drop, keep)
        store.set_duplicate_status(keep, drop, "merged")
    for a, b in overrides.ignored_duplicates:
        store.set_duplicate_status(a, b, "ignored")

    report.new_author_reviews = store.stats()["pending_reviews"] - reviews_before
    report.warnings += [
        f"overrides.toml : document {k[:8]}… inconnu (fichier supprimé ?)"
        for k in unknown_document_keys(overrides, set(store.known_documents()))
    ]
    return report
