import pytest
from typer.testing import CliRunner

from rag_publications.cli import app
from rag_publications.config import load_settings
from rag_publications.overrides import load_overrides
from rag_publications.store.db import Store


@pytest.fixture
def runner():
    return CliRunner(env={"COLUMNS": "200"})


@pytest.fixture
def cfg(tmp_path, make_doc):
    cfg = tmp_path / "config.toml"
    cfg.write_text('[grobid]\nurl = "http://127.0.0.1:1"\n', encoding="utf-8")
    store = Store(load_settings(cfg).paths.db_path)
    common = dict(doc_type="article", page_count=1, parser="t", author_aliases={}, author_distinct=set())
    for doc_id, path, title, authors in [
        ("a" * 64, "benzai.pdf", "BenzAI", [("Adrien", "Varet"), ("Philippe", "Jégou")]),
        ("b" * 64, "constraints22.pdf", "Benzenoids", [("A.", "Varet")]),
        ("c" * 64, "cp2014a.pdf", "Decomposition", [("Philippe", "Jégou")]),
    ]:
        d = make_doc(title=title, authors=authors)
        store.save_document(doc_id, path, d, d, **common)
    store.close()
    return str(cfg)


def run(runner, cfg, *args, **kw):
    return runner.invoke(app, ["--config", cfg, *args], **kw)


def test_list(runner, cfg):
    r = run(runner, cfg, "authors", "list", "--sort", "docs")
    assert r.exit_code == 0, r.output
    lines = [l for l in r.output.splitlines() if "Jégou" in l or "Varet" in l]
    assert "Philippe Jégou" in lines[0]  # 2 documents, en tête


def test_show_lists_documents_of_author(runner, cfg):
    r = run(runner, cfg, "authors", "show", "jegou")
    assert r.exit_code == 0, r.output
    assert "BenzAI" in r.output and "Decomposition" in r.output and "Benzenoids" not in r.output


def test_show_ambiguous_name_exits_2(runner, cfg):
    assert run(runner, cfg, "authors", "show", "varet").exit_code == 2


def test_review_yes_merges_and_persists_alias(runner, cfg, tmp_path):
    r = run(runner, cfg, "authors", "review", input="o\n")
    assert r.exit_code == 0, r.output
    assert load_overrides(tmp_path / "data" / "overrides.toml").author_aliases == {"a varet": "adrien varet"}
    shown = run(runner, cfg, "authors", "show", "adrien varet").output
    assert "BenzAI" in shown and "Benzenoids" in shown


def test_review_no_records_distinct(runner, cfg, tmp_path):
    run(runner, cfg, "authors", "review", input="n\n")
    assert load_overrides(tmp_path / "data" / "overrides.toml").author_distinct == [("a varet", "adrien varet")]
    assert "Aucun" in run(runner, cfg, "authors", "review").output


def test_review_skip_keeps_pending(runner, cfg):
    run(runner, cfg, "authors", "review", input="p\n")
    assert "Varet" in run(runner, cfg, "authors", "review", input="p\n").output


def test_merge_and_split(runner, cfg, tmp_path):
    r = run(runner, cfg, "authors", "merge", "adrien varet", "a varet")
    assert r.exit_code == 0, r.output
    ov_path = tmp_path / "data" / "overrides.toml"
    assert load_overrides(ov_path).author_aliases == {"a varet": "adrien varet"}
    r = run(runner, cfg, "authors", "split", "a varet", "adrien varet")
    assert r.exit_code == 0 and "ingest --force" in r.output
    ov = load_overrides(ov_path)
    assert ov.author_aliases == {} and ov.author_distinct == [("a varet", "adrien varet")]
