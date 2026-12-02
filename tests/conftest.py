from pathlib import Path

import pytest

from rag_publications.config import Settings, load_settings

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def tmp_settings(tmp_path) -> Settings:
    s = load_settings(tmp_path / "config.toml")
    s.paths.pdf_dir.mkdir(parents=True, exist_ok=True)
    s.paths.parsed_dir.mkdir(parents=True, exist_ok=True)
    return s
