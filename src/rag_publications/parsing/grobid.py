"""Client du service GROBID (HTTP), avec cache des sorties TEI brutes."""

from __future__ import annotations

from pathlib import Path

import httpx

from rag_publications.config import GrobidSettings
from rag_publications.parsing.base import ParseError
from rag_publications.parsing.models import ParsedDocument
from rag_publications.parsing.tei import tei_to_document

_COORD_ELEMENTS = ("head", "p", "figure", "biblStruct")


class GrobidParser:
    name = "grobid"

    def __init__(self, settings: GrobidSettings, raw_dir: Path, client: httpx.Client | None = None):
        self.settings = settings
        self.raw_dir = Path(raw_dir)
        self.client = client or httpx.Client()
        self.base_url = settings.url.rstrip("/")

    def is_alive(self) -> bool:
        try:
            r = self.client.get(f"{self.base_url}/api/isalive", timeout=5)
        except httpx.HTTPError:
            return False
        return r.status_code == 200 and "true" in r.text.lower()

    def has_cached(self, doc_id: str) -> bool:
        return (self.raw_dir / f"{doc_id}.tei.xml").exists()

    def parse(self, pdf_path: Path, doc_id: str) -> ParsedDocument:
        tei = self.fetch_tei(pdf_path, doc_id)
        try:
            return tei_to_document(tei)
        except ParseError:
            # Sortie inexploitable : on ne la garde pas, pour que le document soit vraiment retenté.
            (self.raw_dir / f"{doc_id}.tei.xml").unlink(missing_ok=True)
            raise

    def fetch_tei(self, pdf_path: Path, doc_id: str) -> bytes:
        """Renvoie le TEI du PDF ; réutilise le cache data/parsed/<doc_id>.tei.xml s'il existe."""
        cached = self.raw_dir / f"{doc_id}.tei.xml"
        if cached.exists():
            return cached.read_bytes()
        data = {
            "consolidateHeader": str(self.settings.consolidate_header),
            "teiCoordinates": list(_COORD_ELEMENTS),
        }
        try:
            with Path(pdf_path).open("rb") as f:
                r = self.client.post(
                    f"{self.base_url}/api/processFulltextDocument",
                    files={"input": (Path(pdf_path).name, f, "application/pdf")},
                    data=data,
                    timeout=self.settings.timeout_s,
                )
        except httpx.HTTPError as e:
            raise ParseError(f"GROBID : {e}") from e
        if r.status_code != 200 or not r.content:
            raise ParseError(f"GROBID a répondu {r.status_code} : {r.text[:200]}")
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(r.content)
        return r.content
