"""Modèle normalisé d'un document, indépendant du parseur."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class Author(BaseModel):
    forename: str = ""
    surname: str
    full_name: str
    affiliation: str | None = None
    position: int


class Paragraph(BaseModel):
    text: str
    page: int | None = None
    order: int


class Section(BaseModel):
    key: int
    parent_key: int | None = None
    level: int
    number: str | None = None
    title: str
    page_start: int | None = None
    page_end: int | None = None
    order: int
    paragraphs: list[Paragraph] = []


class FigureTable(BaseModel):
    kind: Literal["figure", "table"]
    label: str | None = None
    caption: str
    page: int | None = None


class Reference(BaseModel):
    title: str | None = None
    authors_raw: str = ""
    year: int | None = None
    venue: str | None = None
    doi: str | None = None


class ParsedDocument(BaseModel):
    title: str | None = None
    authors: list[Author] = []
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    abstract: str | None = None
    keywords: list[str] = []
    language: str | None = None
    sections: list[Section] = []
    figures: list[FigureTable] = []
    references: list[Reference] = []
