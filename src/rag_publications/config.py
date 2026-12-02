"""Chargement de la configuration (config.toml)."""

from __future__ import annotations

import tomllib
from pathlib import Path

from pydantic import BaseModel

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class PathsSettings(BaseModel):
    pdf_dir: Path
    parsed_dir: Path
    db_path: Path
    overrides_path: Path


class GrobidSettings(BaseModel):
    url: str = "http://localhost:8070"
    timeout_s: float = 300
    consolidate_header: int = 0


class Settings(BaseModel):
    paths: PathsSettings
    grobid: GrobidSettings = GrobidSettings()


_DEFAULT_PATHS = {
    "pdf_dir": "data/pdf",
    "parsed_dir": "data/parsed",
    "db_path": "data/rag.sqlite",
    "overrides_path": "data/overrides.toml",
}


def load_settings(config_path: Path | None = None) -> Settings:
    """Lit config.toml ; chemins relatifs résolus par rapport au dossier du fichier."""
    config_path = Path(config_path) if config_path else PROJECT_ROOT / "config.toml"
    raw: dict = {}
    if config_path.exists():
        with config_path.open("rb") as f:
            raw = tomllib.load(f)
    base = config_path.parent
    paths = {**_DEFAULT_PATHS, **raw.get("paths", {})}
    resolved = {k: (base / v) if not Path(v).is_absolute() else Path(v) for k, v in paths.items()}
    return Settings(paths=PathsSettings(**resolved), grobid=GrobidSettings(**raw.get("grobid", {})))
