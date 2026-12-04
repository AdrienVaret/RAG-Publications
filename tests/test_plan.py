from rag_publications.ingest.files import pdf_info, scan_pdfs, sha256_file
from rag_publications.ingest.plan import plan_ingest
from rag_publications.store.db import KnownDoc


def test_plan_cases(tmp_path):
    d = tmp_path
    known = {
        "h_ok": KnownDoc("a.pdf", "ok"),
        "h_fail": KnownDoc("b.pdf", "failed"),
        "h_old": KnownDoc("c.pdf", "ok"),
        "h_gone": KnownDoc("d.pdf", "ok"),
    }
    disk = [
        (d / "a.pdf", "h_ok"),
        (d / "b.pdf", "h_fail"),
        (d / "c.pdf", "h_new_c"),
        (d / "e.pdf", "h_e"),
        (d / "these_CHERIF (1).pdf", "h_e"),
    ]
    p = plan_ingest(disk, known, d, force=False)
    assert p.unchanged == ["h_ok"]
    assert p.retry_failed == [(d / "b.pdf", "h_fail")]
    assert p.replaced == [(d / "c.pdf", "h_new_c", "h_old")]
    assert p.removed == [("h_gone", "d.pdf")]
    assert p.new == [(d / "e.pdf", "h_e")]
    assert p.exact_duplicates == [(d / "these_CHERIF (1).pdf", "h_e")]


def test_moved_file_is_unchanged(tmp_path):
    p = plan_ingest([(tmp_path / "sub" / "a.pdf", "h1")], {"h1": KnownDoc("a.pdf", "ok")}, tmp_path, force=False)
    assert p.unchanged == ["h1"] and p.removed == [] and p.new == []
    assert p.moved == [("h1", "sub/a.pdf")]


def test_force_reprocesses_everything(tmp_path):
    known = {"h1": KnownDoc("a.pdf", "ok"), "h2": KnownDoc("gone.pdf", "ok")}
    p = plan_ingest([(tmp_path / "a.pdf", "h1")], known, tmp_path, force=True)
    assert p.new == [(tmp_path / "a.pdf", "h1")]
    assert sorted(p.removed) == [("h1", "a.pdf"), ("h2", "gone.pdf")]
    assert p.unchanged == [] and p.replaced == []


def test_scan_and_hash_windows_names(tmp_path):
    f = tmp_path / "sous dossier" / "thèse_CHERIF (1).PDF"
    f.parent.mkdir()
    f.write_bytes(b"%PDF-1.4 x")
    (tmp_path / "notes.txt").write_text("x")
    assert scan_pdfs(tmp_path) == [f]
    assert len(sha256_file(f)) == 64 and sha256_file(f) == sha256_file(f)


def test_scan_missing_dir_is_empty(tmp_path):
    assert scan_pdfs(tmp_path / "absent") == []


def test_pdf_info(sample_pdf, tmp_path):
    pages, text = pdf_info(sample_pdf)
    assert pages == 1 and "Solving CSP" in text
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    assert pdf_info(bad) == (0, "")


def test_exact_duplicate_keeps_shortest_name(tmp_path):
    p = plan_ingest([(tmp_path / "x (1).pdf", "h"), (tmp_path / "x.pdf", "h")], {}, tmp_path, force=False)
    assert p.new == [(tmp_path / "x.pdf", "h")] and p.exact_duplicates == [(tmp_path / "x (1).pdf", "h")]


def test_exact_duplicate_keeps_known_path(tmp_path):
    known = {"h": KnownDoc("x (1).pdf", "ok")}
    p = plan_ingest([(tmp_path / "x (1).pdf", "h"), (tmp_path / "x.pdf", "h")], known, tmp_path, force=False)
    assert p.unchanged == ["h"] and p.moved == [] and p.exact_duplicates == [(tmp_path / "x.pdf", "h")]
