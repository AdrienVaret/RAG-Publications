"""Interface en ligne de commande `rag` (client mince de la bibliothèque)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from rag_publications.config import Settings, load_settings
from rag_publications.ingest.doctype import DOC_TYPES
from rag_publications.ingest.names import normalize_title
from rag_publications.ingest.pipeline import GrobidUnavailable, NotReapplicable, reapply_document, run_ingest
from rag_publications.overrides import DocumentOverride, OverridesError, load_overrides, save_overrides
from rag_publications.parsing.grobid import GrobidParser
from rag_publications.resolve import AmbiguousDocument, DocumentNotFound, resolve_document
from rag_publications.store.db import DocRow, Store

app = typer.Typer(help="RAG sur vos publications scientifiques.", no_args_is_help=True)
docs_app = typer.Typer(help="Inspecter et corriger les documents.", no_args_is_help=True)
authors_app = typer.Typer(help="Inspecter et corriger les auteurs.", no_args_is_help=True)
app.add_typer(docs_app, name="docs")
app.add_typer(authors_app, name="authors")

GROBID_HINT = "wsl -d Ubuntu-22.04 -- bash scripts/grobid.sh start"


def console() -> Console:
    return Console(highlight=False, soft_wrap=False)


@app.callback()
def main(
    ctx: typer.Context,
    config: Optional[Path] = typer.Option(None, "--config", help="Fichier de configuration (défaut : config.toml)."),
):
    _force_utf8()
    ctx.obj = load_settings(config)


def _force_utf8() -> None:
    # Sous Windows, une sortie redirigée (pipe, fichier, Git Bash) est en cp1252 :
    # on force l'UTF-8 pour que les accents et symboles (→, ↔, ≤) ne fassent pas planter Rich.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def run() -> None:
    """Point d'entrée de la commande `rag` (l'aide s'affiche avant le callback)."""
    _force_utf8()
    app()


def _open(ctx: typer.Context) -> tuple[Settings, Store]:
    settings: Settings = ctx.obj
    return settings, Store(settings.paths.db_path)


def _short(doc_id: str) -> str:
    return doc_id[:8]


def _resolve(store: Store, query: str) -> str:
    try:
        return resolve_document(store, query)
    except AmbiguousDocument as e:
        c = console()
        c.print(f"« {query} » correspond à plusieurs documents :")
        _docs_table(c, e.candidates)
        c.print("Précisez (nom complet ou id).")
        raise typer.Exit(2)
    except DocumentNotFound as e:
        console().print(str(e))
        raise typer.Exit(2)


def _authors_text(authors: list[str]) -> str:
    return ", ".join(authors[:3]) + (" …" if len(authors) > 3 else "")


def _docs_table(c: Console, rows: list[DocRow]) -> None:
    t = Table("id", "fichier", "type", "année", "titre", "auteurs")
    for r in rows:
        status = " [red](échec)[/red]" if r.parse_status == "failed" else ""
        t.add_row(_short(r.id), r.file_path, r.doc_type, str(r.year or "—"),
                  (r.title or "—")[:70] + status, _authors_text(r.authors))
    c.print(t)


def _load_overrides_or_exit(settings: Settings):
    try:
        return load_overrides(settings.paths.overrides_path)
    except OverridesError as e:
        console().print(f"[red]{e}[/red]")
        raise typer.Exit(1)


# ---------------------------------------------------------------- ingest / status


@app.command()
def ingest(
    ctx: typer.Context,
    force: bool = typer.Option(False, "--force", help="Tout retraiter depuis les PDF."),
    yes: bool = typer.Option(False, "--yes", help="Confirmer les suppressions sans demander."),
):
    """Ingestion incrémentale des PDF de data/pdf/."""
    settings, store = _open(ctx)
    c = console()
    parser = GrobidParser(settings.grobid, settings.paths.parsed_dir)

    def confirm(removed: list[tuple[str, str]]) -> bool:
        c.print(f"{len(removed)} documents ne sont plus dans le dossier et seraient supprimés :")
        for _, path in removed:
            c.print(f"  - {path}")
        if yes:
            return True
        if not sys.stdin.isatty():
            c.print("Suppression annulée (relancez avec --yes pour confirmer).")
            return False
        return typer.confirm("Supprimer ces documents de la base ?", default=False)

    def progress(path: str, i: int, n: int) -> None:
        c.print(f"[{i}/{n}] {path}")

    try:
        report = run_ingest(settings, parser, store, force=force, confirm_removals=confirm, on_progress=progress)
    except GrobidUnavailable:
        c.print(f"[red]GROBID injoignable sur {settings.grobid.url}[/red] : lancez `{GROBID_HINT}`.")
        raise typer.Exit(1)
    except OverridesError as e:
        c.print(f"[red]{e}[/red]")
        raise typer.Exit(1)
    finally:
        store.close()

    if report.aborted:
        c.print("Ingestion annulée : rien n'a été modifié.")
        raise typer.Exit(1)
    p = report.plan
    c.print(
        f"\nBilan : {len(report.processed)} traités, {len(p.unchanged)} inchangés, "
        f"{len(report.removed)} supprimés, {len(report.failed)} échecs."
    )
    for path, err in report.failed:
        c.print(f"  [red]échec[/red] {path} : {err}")
    for w in report.warnings:
        c.print(f"  [yellow]![/yellow] {w}")
    if report.new_duplicates:
        c.print(f"  {len(report.new_duplicates)} doublon(s) probable(s) → rag docs duplicates")
    if report.new_author_reviews:
        c.print(f"  {report.new_author_reviews} rapprochement(s) d'auteurs à revoir → rag authors review")


@app.command()
def status(ctx: typer.Context):
    """État de la base et de GROBID."""
    settings, store = _open(ctx)
    s = store.stats()
    store.close()
    alive = GrobidParser(settings.grobid, settings.paths.parsed_dir).is_alive()
    c = console()
    c.print(f"Documents          : {s['documents']} (dont {s['failed']} en échec)")
    c.print(f"Auteurs            : {s['authors']}")
    c.print(f"Auteurs à revoir   : {s['pending_reviews']}")
    c.print(f"Doublons à trancher: {s['pending_duplicates']}")
    c.print(f"GROBID ({settings.grobid.url}) : {'joignable' if alive else 'injoignable'}")


# ---------------------------------------------------------------- docs


@docs_app.command("list")
def docs_list(
    ctx: typer.Context,
    type: Optional[str] = typer.Option(None, "--type", help=f"Filtrer par type : {', '.join(DOC_TYPES)}."),
    author: Optional[str] = typer.Option(None, "--author", help="Filtrer par auteur."),
    failed: bool = typer.Option(False, "--failed", help="Seulement les documents en échec."),
):
    """Liste des documents."""
    _, store = _open(ctx)
    rows = store.list_documents(doc_type=type, author=author, failed=failed)
    store.close()
    c = console()
    _docs_table(c, rows)
    c.print(f"{len(rows)} document(s).")


@docs_app.command("show")
def docs_show(ctx: typer.Context, doc: str = typer.Argument(..., help="Nom de fichier, début de hash ou titre.")):
    """Fiche complète d'un document."""
    _, store = _open(ctx)
    d = store.get_document(_resolve(store, doc))
    store.close()
    c = console()
    c.print(f"[bold]{d.title or '(sans titre)'}[/bold]")
    c.print(f"  id       {d.id}")
    c.print(f"  fichier  {d.file_path}")
    c.print(f"  type     {d.doc_type} · {d.year or '—'} · {d.venue or '—'}")
    c.print(f"  DOI      {d.doi or '—'}")
    c.print(f"  auteurs  {', '.join(d.authors) or '—'}")
    c.print(f"  langue   {d.language or '—'} · {d.page_count or '?'} pages")
    if d.parse_status == "failed":
        c.print(f"  [red]analyse en échec[/red] : {d.parse_error}")
    if d.superseded_by:
        c.print(f"  retiré comme doublon de {_short(d.superseded_by)}")
    if d.abstract:
        c.print(f"  résumé   {d.abstract[:600]}{'…' if len(d.abstract) > 600 else ''}")
    if d.sections:
        c.print("  plan")
        for s in d.sections:
            pages = f"p.{s.page_start}" if s.page_start else ""
            c.print(f"  {'  ' * s.level}{s.number or '•'} {s.title} {pages}")
    c.print(f"  {d.reference_count} références · {d.figure_count} légendes")


@docs_app.command("report")
def docs_report(ctx: typer.Context):
    """Contrôle qualité de l'analyse sur tout le corpus."""
    _, store = _open(ctx)
    t = Table("id", "fichier", "type", "titre", "auteurs", "année", "sections", "réf.", "anomalies")
    total = 0
    for r in store.list_documents():
        d = store.get_document(r.id)
        issues = []
        if d.parse_status == "failed":
            issues.append("analyse en échec")
        else:
            if not d.title:
                issues.append("pas de titre")
            if not d.authors:
                issues.append("0 auteur")
            if not d.year:
                issues.append("pas d'année")
            if len(d.sections) <= 1:
                issues.append("≤ 1 section")
            if d.reference_count == 0:
                issues.append("0 référence")
        total += len(issues)
        t.add_row(_short(d.id), d.file_path, d.doc_type, "oui" if d.title else "[red]non[/red]",
                  str(len(d.authors)), str(d.year or "—"), str(len(d.sections)), str(d.reference_count),
                  f"[red]{', '.join(issues)}[/red]" if issues else "")
    store.close()
    c = console()
    c.print(t)
    c.print(f"{total} anomalie(s) au total.")


def _reapply(settings: Settings, store: Store, doc_id: str) -> None:
    try:
        reapply_document(settings, store, doc_id)
    except NotReapplicable:
        console().print("[red]Ce document n'a pas de fiche extraite (analyse en échec) : rien à corriger.[/red]")
        raise typer.Exit(1)


@docs_app.command("set")
def docs_set(
    ctx: typer.Context,
    doc: str,
    title: Optional[str] = typer.Option(None, "--title"),
    year: Optional[int] = typer.Option(None, "--year"),
    type: Optional[str] = typer.Option(None, "--type", help=f"Un de : {', '.join(DOC_TYPES)}."),
    venue: Optional[str] = typer.Option(None, "--venue"),
    doi: Optional[str] = typer.Option(None, "--doi"),
    authors: Optional[str] = typer.Option(None, "--authors", help='Liste complète, séparée par « ; ».'),
):
    """Corrige la fiche d'un document (le PDF n'est jamais modifié)."""
    settings, store = _open(ctx)
    doc_id = _resolve(store, doc)
    if store.get_extracted(doc_id) is None:
        _reapply(settings, store, doc_id)
    if type is not None and type not in DOC_TYPES:
        console().print(f"[red]Type inconnu « {type} »[/red] : choisir parmi {', '.join(DOC_TYPES)}.")
        raise typer.Exit(1)
    ov = _load_overrides_or_exit(settings)
    current = ov.documents.get(doc_id, DocumentOverride()).model_dump()
    changes = {"title": title, "year": year, "doc_type": type, "venue": venue, "doi": doi,
               "authors": [a.strip() for a in authors.split(";") if a.strip()] if authors is not None else None}
    current.update({k: v for k, v in changes.items() if v is not None})
    ov.documents[doc_id] = DocumentOverride(**current)
    save_overrides(ov, settings.paths.overrides_path)
    _reapply(settings, store, doc_id)
    store.close()
    console().print(f"Fiche {_short(doc_id)} corrigée (enregistré dans overrides.toml).")


@docs_app.command("unset")
def docs_unset(
    ctx: typer.Context,
    doc: str,
    title: bool = typer.Option(False, "--title"),
    year: bool = typer.Option(False, "--year"),
    type: bool = typer.Option(False, "--type"),
    venue: bool = typer.Option(False, "--venue"),
    doi: bool = typer.Option(False, "--doi"),
    authors: bool = typer.Option(False, "--authors"),
):
    """Retire une correction (ou toutes) : la valeur extraite revient."""
    settings, store = _open(ctx)
    doc_id = _resolve(store, doc)
    ov = _load_overrides_or_exit(settings)
    fields = {"title": title, "year": year, "doc_type": type, "venue": venue, "doi": doi, "authors": authors}
    if doc_id in ov.documents:
        if any(fields.values()):
            current = ov.documents[doc_id].model_dump()
            current.update({k: None for k, flag in fields.items() if flag})
            ov.documents[doc_id] = DocumentOverride(**current)
            if not any(v is not None for v in current.values()):
                del ov.documents[doc_id]
        else:
            del ov.documents[doc_id]
        save_overrides(ov, settings.paths.overrides_path)
    _reapply(settings, store, doc_id)
    store.close()
    console().print(f"Corrections retirées pour {_short(doc_id)}.")


@docs_app.command("duplicates")
def docs_duplicates(ctx: typer.Context):
    """Doublons probables à trancher."""
    _, store = _open(ctx)
    rows = store.pending_duplicates()
    store.close()
    c = console()
    t = Table("doc A", "doc B", "raison")
    for r in rows:
        t.add_row(f"{_short(r.doc_a)} {r.file_a}", f"{_short(r.doc_b)} {r.file_b}", r.reason)
    c.print(t)
    c.print(f"{len(rows)} paire(s). Trancher avec `rag docs merge GARDER RETIRER` ou `rag docs ignore DOC1 DOC2`.")


@docs_app.command("merge")
def docs_merge(ctx: typer.Context, keep: str, drop: str):
    """Garde KEEP et retire DROP (doublon)."""
    settings, store = _open(ctx)
    keep_id, drop_id = _resolve(store, keep), _resolve(store, drop)
    if keep_id == drop_id:
        console().print("[red]Les deux arguments désignent le même document : rien à fusionner.[/red]")
        raise typer.Exit(1)
    ov = _load_overrides_or_exit(settings)
    if (keep_id, drop_id) not in ov.merged:
        ov.merged.append((keep_id, drop_id))
        save_overrides(ov, settings.paths.overrides_path)
    store.set_superseded(drop_id, keep_id)
    store.set_duplicate_status(keep_id, drop_id, "merged")
    store.close()
    console().print(f"{_short(drop_id)} retiré, {_short(keep_id)} conservé.")


@docs_app.command("ignore")
def docs_ignore(ctx: typer.Context, doc1: str, doc2: str):
    """Déclare deux documents distincts (pas des doublons)."""
    settings, store = _open(ctx)
    a, b = _resolve(store, doc1), _resolve(store, doc2)
    ov = _load_overrides_or_exit(settings)
    if (a, b) not in ov.ignored_duplicates and (b, a) not in ov.ignored_duplicates:
        ov.ignored_duplicates.append((a, b))
        save_overrides(ov, settings.paths.overrides_path)
    store.set_duplicate_status(a, b, "ignored")
    store.close()
    console().print("Documents déclarés distincts.")


# ---------------------------------------------------------------- authors


def _find_author(store: Store, name: str):
    """Auteur par nom (exact, alias, puis fragment) ; ambiguïté ou absence → sortie 2."""
    q = normalize_title(name)
    rows = store.list_authors()
    for level in (
        [a for a in rows if a.normalized_name == q],
        [a for a in rows if q in a.aliases],
        [a for a in rows if q and q in a.normalized_name],
    ):
        if len(level) == 1:
            return level[0]
        if len(level) > 1:
            c = console()
            c.print(f"« {name} » correspond à plusieurs auteurs :")
            for a in level:
                c.print(f"  - {a.full_name} ({a.document_count} docs)")
            c.print("Précisez le nom.")
            raise typer.Exit(2)
    console().print(f"Aucun auteur ne correspond à « {name} ».")
    raise typer.Exit(2)


@authors_app.command("list")
def authors_list(
    ctx: typer.Context,
    filter: Optional[str] = typer.Argument(None, help="Fragment de nom."),
    sort: str = typer.Option("name", "--sort", help="name ou docs."),
):
    """Auteurs, nombre de documents et variantes connues."""
    _, store = _open(ctx)
    rows = store.list_authors(filter)
    store.close()
    if sort == "docs":
        rows.sort(key=lambda a: (-a.document_count, a.normalized_name))
    t = Table("auteur", "documents", "variantes")
    for a in rows:
        t.add_row(a.full_name, str(a.document_count), ", ".join(a.aliases))
    c = console()
    c.print(t)
    c.print(f"{len(rows)} auteur(s).")


@authors_app.command("show")
def authors_show(ctx: typer.Context, name: str):
    """Variantes, affiliations et documents d'un auteur."""
    _, store = _open(ctx)
    a = _find_author(store, name)
    docs = store.get_author_documents(a.id)
    store.close()
    c = console()
    c.print(f"[bold]{a.full_name}[/bold] — {len(docs)} document(s)")
    if a.aliases:
        c.print(f"  variantes     {', '.join(a.aliases)}")
    if a.affiliations:
        c.print(f"  affiliations  {'; '.join(a.affiliations)}")
    _docs_table(c, docs)


@authors_app.command("review")
def authors_review(ctx: typer.Context):
    """Revue des rapprochements d'auteurs ambigus."""
    settings, store = _open(ctx)
    c = console()
    skipped: set[int] = set()
    seen_any = False
    while True:
        pending = [r for r in store.pending_author_reviews() if r.id not in skipped]
        if not pending:
            break
        seen_any = True
        r = pending[0]
        c.print(f"« {r.mention_name} » ({r.document_file}) ↔ « {r.candidate_name} » "
                f"({r.candidate_doc_count} docs) — même personne ?")
        answer = typer.prompt("[o]ui / [n]on / [p]asser", default="p").strip().lower()[:1]
        ov = _load_overrides_or_exit(settings)
        if answer == "o":
            ov.author_aliases[r.mention_normalized] = r.candidate_normalized
            save_overrides(ov, settings.paths.overrides_path)
            store.merge_authors(r.candidate_id, r.mention_id)
            c.print("  → fusionnés.")
        elif answer == "n":
            pair = (r.mention_normalized, r.candidate_normalized)
            if pair not in ov.author_distinct:
                ov.author_distinct.append(pair)
                save_overrides(ov, settings.paths.overrides_path)
            store.set_review_status(r.id, "rejected")
            c.print("  → distincts.")
        else:
            skipped.add(r.id)
    store.close()
    if not seen_any:
        c.print("Aucun rapprochement à revoir.")


@authors_app.command("merge")
def authors_merge(ctx: typer.Context, keep: str, drop: str):
    """Fusionne DROP dans KEEP (KEEP est conservé)."""
    settings, store = _open(ctx)
    k, d = _find_author(store, keep), _find_author(store, drop)
    ov = _load_overrides_or_exit(settings)
    ov.author_aliases[d.normalized_name] = k.normalized_name
    save_overrides(ov, settings.paths.overrides_path)
    store.merge_authors(k.id, d.id)
    store.close()
    console().print(f"« {d.full_name} » fusionné dans « {k.full_name} ».")


@authors_app.command("split")
def authors_split(ctx: typer.Context, alias: str, author: str):
    """Annule un rapprochement : ALIAS n'est plus une variante d'AUTHOR."""
    settings, store = _open(ctx)
    a = _find_author(store, author)
    alias_norm = normalize_title(alias)
    ov = _load_overrides_or_exit(settings)
    ov.author_aliases.pop(alias_norm, None)
    pair = (alias_norm, a.normalized_name)
    if pair not in ov.author_distinct:
        ov.author_distinct.append(pair)
    save_overrides(ov, settings.paths.overrides_path)
    store.remove_alias(alias_norm)
    store.close()
    console().print(f"« {alias} » n'est plus rattaché à « {a.full_name} ». "
                    "Relancez `rag ingest --force` pour réattribuer les documents.")
