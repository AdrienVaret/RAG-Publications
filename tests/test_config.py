from rag_publications.config import load_settings


def test_defaults_when_file_missing(tmp_path):
    s = load_settings(tmp_path / "config.toml")
    assert s.paths.pdf_dir == tmp_path / "data" / "pdf"
    assert s.paths.db_path == tmp_path / "data" / "rag.sqlite"
    assert s.grobid.url == "http://localhost:8070"
    assert s.grobid.consolidate_header == 0


def test_relative_paths_resolved_against_config_dir(tmp_path):
    (tmp_path / "config.toml").write_text(
        '[paths]\npdf_dir = "corpus"\n[grobid]\nurl = "http://h:9"\n', encoding="utf-8"
    )
    s = load_settings(tmp_path / "config.toml")
    assert s.paths.pdf_dir == tmp_path / "corpus"
    assert s.paths.parsed_dir == tmp_path / "data" / "parsed"
    assert s.grobid.url == "http://h:9"
