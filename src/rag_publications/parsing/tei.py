"""Conversion du TEI XML produit par GROBID en ParsedDocument."""

from __future__ import annotations

from lxml import etree

from rag_publications.parsing.base import ParseError
from rag_publications.parsing.models import (
    Author,
    FigureTable,
    Paragraph,
    ParsedDocument,
    Reference,
    Section,
)

NS = {"t": "http://www.tei-c.org/ns/1.0"}
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


def _clean(text: str | None) -> str:
    return " ".join((text or "").split())


def _text(el) -> str:
    return _clean("".join(el.itertext())) if el is not None else ""


def _first(el, path: str):
    if el is None:
        return None
    found = el.xpath(path, namespaces=NS)
    return found[0] if found else None


def _page(el) -> int | None:
    coords = el.get("coords") if el is not None else None
    if not coords:
        return None
    try:
        return int(float(coords.split(",")[0]))
    except ValueError:
        return None


def _year(el) -> int | None:
    if el is None:
        return None
    when = el.get("when") or _text(el)
    return int(when[:4]) if when[:4].isdigit() else None


def _doi(el) -> str | None:
    """DOI sans la ponctuation de fin de phrase que GROBID laisse parfois (« …-z. »)."""
    return _text(el).rstrip(".,;:") or None


def _person(pers) -> tuple[str, str]:
    forenames = [_text(f) for f in pers.xpath("t:forename", namespaces=NS)]
    return " ".join(f for f in forenames if f), _text(_first(pers, "t:surname"))


def _authors(analytic) -> list[Author]:
    authors: list[Author] = []
    if analytic is None:
        return authors
    for author in analytic.xpath("t:author", namespaces=NS):
        pers = _first(author, "t:persName")
        if pers is None:
            continue
        forename, surname = _person(pers)
        if not surname:
            continue
        orgs = [_text(o) for o in author.xpath("t:affiliation/t:orgName", namespaces=NS)]
        authors.append(
            Author(
                forename=forename,
                surname=surname,
                full_name=f"{forename} {surname}".strip(),
                affiliation=", ".join(o for o in orgs if o) or None,
                position=len(authors),
            )
        )
    return authors


def _sections(body) -> list[Section]:
    """Sections à plat dans l'ordre ; niveau déduit de la numérotation (« 2.1 » → 2)."""
    sections: list[Section] = []
    if body is None:
        return sections
    for div in body.xpath("t:div", namespaces=NS):
        head = _first(div, "t:head")
        paragraphs = [p for p in div.xpath("t:p", namespaces=NS) if _text(p)]
        if head is not None:
            number = head.get("n") or None
            level = len(number.strip(".").split(".")) if number else 1
            parent = next((s.key for s in reversed(sections) if s.level < level), None)
            sections.append(
                Section(key=len(sections), parent_key=parent, level=level, number=number,
                        title=_text(head), order=len(sections))
            )
        elif not paragraphs:
            continue
        elif not sections:
            sections.append(Section(key=0, level=1, title="Introduction", order=0))
        current = sections[-1]
        for p in paragraphs:
            current.paragraphs.append(Paragraph(text=_text(p), page=_page(p), order=len(current.paragraphs)))
        pages = [x for x in (_page(head), current.page_start, current.page_end) if x is not None]
        pages += [p.page for p in current.paragraphs if p.page is not None]
        if pages:
            current.page_start, current.page_end = min(pages), max(pages)
    return sections


def _figures(body) -> list[FigureTable]:
    figures: list[FigureTable] = []
    if body is None:
        return figures
    for fig in body.xpath(".//t:figure", namespaces=NS):
        caption = _clean(f"{_text(_first(fig, 't:head'))} {_text(_first(fig, 't:figDesc'))}")
        if not caption:
            continue
        figures.append(
            FigureTable(
                kind="table" if fig.get("type") == "table" else "figure",
                label=_text(_first(fig, "t:label")) or None,
                caption=caption,
                page=_page(fig),
            )
        )
    return figures


def _references(root) -> list[Reference]:
    refs: list[Reference] = []
    for bib in root.xpath("//t:back//t:listBibl/t:biblStruct", namespaces=NS):
        title = _text(_first(bib, "t:analytic/t:title"))
        venue = _text(_first(bib, "t:monogr/t:title"))
        if not title:
            title, venue = venue, ""
        names = [" ".join(x for x in _person(p) if x) for p in bib.xpath(".//t:author/t:persName", namespaces=NS)]
        refs.append(
            Reference(
                title=title or None,
                authors_raw="; ".join(n for n in names if n),
                year=_year(_first(bib, ".//t:imprint/t:date")),
                venue=venue or None,
                doi=_doi(_first(bib, ".//t:idno[@type='DOI']")),
            )
        )
    return refs


def tei_to_document(tei: bytes) -> ParsedDocument:
    try:
        root = etree.fromstring(tei)
    except etree.XMLSyntaxError as e:
        raise ParseError(f"TEI invalide : {e}") from e
    header = _first(root, "t:teiHeader")
    source = _first(root, "t:teiHeader/t:fileDesc/t:sourceDesc/t:biblStruct")
    body = _first(root, "t:text/t:body")
    lang = (header.get(XML_LANG) if header is not None else None) or root.get(XML_LANG)
    doc = ParsedDocument(
        title=_text(_first(root, "t:teiHeader/t:fileDesc/t:titleStmt/t:title[@type='main']")) or None,
        authors=_authors(_first(source, "t:analytic")),
        year=_year(_first(source, ".//t:imprint/t:date[@when]")),
        venue=_text(_first(source, "t:monogr/t:title")) or None,
        doi=_doi(_first(source, ".//t:idno[@type='DOI']")),
        abstract=_text(_first(root, "t:teiHeader/t:profileDesc/t:abstract")) or None,
        keywords=[_text(k) for k in root.xpath("//t:profileDesc//t:keywords/t:term", namespaces=NS)],
        language=lang,
        sections=_sections(body),
        figures=_figures(body),
        references=_references(root),
    )
    if not (doc.title or doc.sections or doc.abstract):
        raise ParseError("document vide : ni titre, ni section, ni résumé")
    return doc
