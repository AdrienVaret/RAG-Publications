import pytest
from typer.testing import CliRunner

from rag_publications.cli import app
from rag_publications.config import load_settings
from rag_publications.overrides import load_overrides
from rag_publications.store.db import Store

BENZAI = "3fa9c1" + "0" * 58
VARET = "8b21e0" + "0" * 58
NOAUTH = "c7d402" + "0" * 58


@pytest.fixture
def runner():
    return CliRunner(env={"COLUMNS": "200"})


def _config(tmp_path, grobid_url="http://127.0.0.1:1"):
    cfg = tmp_path / "config.toml"
    cfg.write_text(f'[grobid]\nurl = "{grobid_url}"\ntimeout_s = 2\n', encoding="utf-8")
    return cfg


@pytest.fixture
def cfg_with_docs(tmp_path, parsed_doc, make_doc):
    cfg = _config(tmp_path)
    s = load_settings(cfg)
    store = Store(s.paths.db_path)
    common = dict(page_count=10, parser="grobid", author_aliases={}, author_distinct=set())
    store.save_document(BENZAI, "benzai_jcim.pdf", parsed_doc, parsed_doc, doc_type="article", **common)
    thesis = make_doc(title="Une thèse sur les benzénoïdes", authors=[("Adrien", "Varet")])
    store.save_document(VARET, "these_adrien_varet.pdf", thesis, thesis, doc_type="thesis", **common)
    empty = make_doc(title="Sans auteur", authors=[], year=None)
    store.save_document(NOAUTH, "HAL-deposit.pdf", empty, empty, doc_type="other", **common)
    store.close()
    return str(cfg)


def run(runner, cfg, *args, **kw):
    return runner.invoke(app, ["--config", cfg, *args], **kw)


def test_docs_list(runner, cfg_with_docs):
    r = run(runner, cfg_with_docs, "docs", "list")
    assert r.exit_code == 0, r.output
    assert "benzai_jcim" in r.output and "3fa9c100" in r.output


def test_docs_list_filters(runner, cfg_with_docs):
    r = run(runner, cfg_with_docs, "docs", "list", "--type", "thesis")
    assert "these_adrien_varet" in r.output and "benzai_jcim" not in r.output


def test_docs_show(runner, cfg_with_docs):
    r = run(runner, cfg_with_docs, "docs", "show", "benzai_jcim")
    assert r.exit_code == 0, r.output
    assert "Solving CSP with Decomposition" in r.output and "Introduction" in r.output and "10.1/abc" in r.output


def test_docs_set_persists_and_unset_restores(runner, cfg_with_docs, tmp_path):
    r = run(runner, cfg_with_docs, "docs", "set", "benzai_jcim", "--year", "1999", "--authors", "Jean Dupont; Marie Curie")
    assert r.exit_code == 0, r.output
    shown = run(runner, cfg_with_docs, "docs", "show", "benzai_jcim").output
    assert "1999" in shown and "Marie Curie" in shown
    ov = load_overrides(tmp_path / "data" / "overrides.toml")
    assert ov.documents[BENZAI].year == 1999
    run(runner, cfg_with_docs, "docs", "unset", "benzai_jcim", "--year")
    shown = run(runner, cfg_with_docs, "docs", "show", "benzai_jcim").output
    assert "1999" not in shown and "2021" in shown and "Marie Curie" in shown
    run(runner, cfg_with_docs, "docs", "unset", "benzai_jcim")
    assert "Philippe Jégou" in run(runner, cfg_with_docs, "docs", "show", "benzai_jcim").output


def test_ambiguous_doc_exits_2_and_lists_candidates(runner, cfg_with_docs):
    r = run(runner, cfg_with_docs, "docs", "show", "s")  # présent dans les trois titres
    assert r.exit_code == 2 and "Précisez" in r.output


def test_unknown_doc_exits_2(runner, cfg_with_docs):
    assert run(runner, cfg_with_docs, "docs", "show", "zzzz").exit_code == 2


def test_report_flags_missing_authors(runner, cfg_with_docs):
    r = run(runner, cfg_with_docs, "docs", "report")
    assert r.exit_code == 0 and "0 auteur" in r.output and "anomalie" in r.output


def test_merge_hides_dropped_doc_and_is_recorded(runner, cfg_with_docs, tmp_path):
    r = run(runner, cfg_with_docs, "docs", "merge", "benzai_jcim", "HAL-deposit")
    assert r.exit_code == 0, r.output
    assert "HAL-deposit" not in run(runner, cfg_with_docs, "docs", "list").output
    assert load_overrides(tmp_path / "data" / "overrides.toml").merged == [(BENZAI, NOAUTH)]


def test_ignore_is_recorded(runner, cfg_with_docs, tmp_path):
    assert run(runner, cfg_with_docs, "docs", "ignore", "benzai_jcim", "HAL-deposit").exit_code == 0
    assert load_overrides(tmp_path / "data" / "overrides.toml").ignored_duplicates == [(BENZAI, NOAUTH)]


def test_status(runner, cfg_with_docs):
    r = run(runner, cfg_with_docs, "status")
    assert r.exit_code == 0 and "3" in r.output and "injoignable" in r.output


def test_ingest_grobid_down_message(runner, tmp_path):
    cfg = _config(tmp_path)
    pdf_dir = tmp_path / "data" / "pdf"
    pdf_dir.mkdir(parents=True)
    (pdf_dir / "a.pdf").write_bytes(b"%PDF-1.4 x")
    r = run(runner, str(cfg), "ingest")
    assert r.exit_code == 1 and "GROBID injoignable" in r.output


def test_ingest_malformed_overrides(runner, tmp_path):
    cfg = _config(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "overrides.toml").write_text("[x", encoding="utf-8")
    r = run(runner, str(cfg), "ingest")
    assert r.exit_code == 1 and "overrides.toml" in r.output


def test_merge_same_document_is_refused(runner, cfg_with_docs):
    r = run(runner, cfg_with_docs, "docs", "merge", "benzai_jcim", "3fa9c1")
    assert r.exit_code == 1 and "benzai_jcim" in run(runner, cfg_with_docs, "docs", "list").output


def test_cli_output_survives_non_utf8_pipe(cfg_with_docs):
    import subprocess
    import sys

    env = {k: v for k, v in __import__("os").environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    env["PYTHONIOENCODING"] = "cp1252"
    r = subprocess.run(
        [sys.executable, "-c", "from rag_publications.cli import app; app()", "--config", cfg_with_docs, "docs", "report"],
        capture_output=True, env=env,
    )
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[-500:]


def test_help_accents_are_utf8_on_pipe():
    import os
    import subprocess
    import sys

    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    env["PYTHONIOENCODING"] = "cp1252"
    r = subprocess.run([sys.executable, "-c", "from rag_publications.cli import run; run()", "--help"],
                       capture_output=True, env=env)
    assert "Ingestion incrémentale" in r.stdout.decode("utf-8")
