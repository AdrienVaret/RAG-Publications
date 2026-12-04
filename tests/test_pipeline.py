import pytest

from rag_publications.ingest.pipeline import GrobidUnavailable, run_ingest
from rag_publications.overrides import DocumentOverride, Overrides, load_overrides, save_overrides
from rag_publications.parsing.base import ParseError

YES = lambda removed: True  # noqa: E731
NO = lambda removed: False  # noqa: E731


class FakeParser:
    name = "fake"

    def __init__(self, make_doc, alive=True, fail_on=(), docs=None):
        self.make_doc = make_doc
        self.alive = alive
        self.fail_on = set(fail_on)
        self.docs = docs or {}
        self.calls = []

    def is_alive(self):
        return self.alive

    def parse(self, pdf_path, doc_id):
        self.calls.append(pdf_path.name)
        if pdf_path.name in self.fail_on:
            raise ParseError("GROBID a répondu 500 : boom")
        return self.docs.get(pdf_path.name) or self.make_doc(title=pdf_path.stem, authors=[("Jean", pdf_path.stem)])


@pytest.fixture
def pdfs(tmp_settings):
    def _write(name, content):
        p = tmp_settings.paths.pdf_dir / name
        p.write_bytes(b"%PDF-1.4 " + content)
        return p

    _write("a.pdf", b"aaa")
    _write("b.pdf", b"bbb")
    _write("b (1).pdf", b"bbb")  # doublon exact
    return _write


def test_first_ingest_then_idempotent(tmp_settings, store, make_doc, pdfs):
    parser = FakeParser(make_doc)
    r1 = run_ingest(tmp_settings, parser, store, confirm_removals=YES)
    assert len(r1.processed) == 2 and len(r1.plan.exact_duplicates) == 1
    assert any("doublon exact" in w for w in r1.warnings)
    r2 = run_ingest(tmp_settings, parser, store, confirm_removals=YES)
    assert r2.processed == [] and len(parser.calls) == 2


def test_parse_failure_is_recorded_and_retried(tmp_settings, store, make_doc, pdfs):
    r1 = run_ingest(tmp_settings, FakeParser(make_doc, fail_on={"a.pdf"}), store, confirm_removals=YES)
    assert len(r1.failed) == 1 and "500" in r1.failed[0][1] and len(r1.processed) == 1
    assert store.stats()["failed"] == 1
    r2 = run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=YES)
    assert len(r2.processed) == 1 and store.stats()["failed"] == 0


def test_grobid_down_changes_nothing(tmp_settings, store, make_doc, pdfs):
    with pytest.raises(GrobidUnavailable):
        run_ingest(tmp_settings, FakeParser(make_doc, alive=False), store, confirm_removals=YES)
    assert store.stats()["documents"] == 0


def test_grobid_down_is_fine_when_nothing_to_parse(tmp_settings, store, make_doc, pdfs):
    run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=YES)
    r = run_ingest(tmp_settings, FakeParser(make_doc, alive=False), store, confirm_removals=YES)
    assert r.processed == []


def test_single_removal_needs_no_confirmation(tmp_settings, store, make_doc, pdfs):
    run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=YES)
    (tmp_settings.paths.pdf_dir / "a.pdf").unlink()
    r = run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=NO)
    assert not r.aborted and len(r.removed) == 1 and store.stats()["documents"] == 1


def test_mass_removal_needs_confirmation(tmp_settings, store, make_doc, pdfs):
    run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=YES)
    for name in ("a.pdf", "b.pdf", "b (1).pdf"):
        (tmp_settings.paths.pdf_dir / name).unlink()
    r = run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=NO)
    assert r.aborted and store.stats()["documents"] == 2
    raw = list(tmp_settings.paths.parsed_dir.iterdir())
    r = run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=YES)
    assert not r.aborted and store.stats()["documents"] == 0
    assert list(tmp_settings.paths.parsed_dir.iterdir()) == raw  # sorties brutes conservées


def test_replaced_file_is_reprocessed(tmp_settings, store, make_doc, pdfs):
    run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=YES)
    pdfs("a.pdf", b"nouvelle version")
    r = run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=NO)
    assert len(r.processed) == 1 and store.stats()["documents"] == 2


def test_overrides_applied_and_survive_force(tmp_settings, store, make_doc, pdfs):
    run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=YES)
    a_id = next(r.id for r in store.list_documents() if r.file_path == "a.pdf")
    save_overrides(Overrides(documents={a_id: DocumentOverride(year=1999, doc_type="thesis")}),
                   tmp_settings.paths.overrides_path)
    run_ingest(tmp_settings, FakeParser(make_doc), store, force=True, confirm_removals=YES)
    d = store.get_document(a_id)
    assert (d.year, d.doc_type) == (1999, "thesis")
    assert store.get_extracted(a_id).year == 2020  # valeur extraite conservée


def test_unknown_override_key_is_a_warning(tmp_settings, store, make_doc, pdfs):
    save_overrides(Overrides(documents={"zz": DocumentOverride(year=1)}), tmp_settings.paths.overrides_path)
    r = run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=YES)
    assert any("zz" in w for w in r.warnings)


def test_duplicate_detected_but_not_merged(tmp_settings, store, make_doc, pdfs):
    same = make_doc(title="Same paper", doi="10.1/x")
    parser = FakeParser(make_doc, docs={"a.pdf": same, "b.pdf": same})
    r = run_ingest(tmp_settings, parser, store, confirm_removals=YES)
    assert len(r.new_duplicates) == 1 and r.new_duplicates[0][2] == "doi"
    assert len(store.pending_duplicates()) == 1 and store.stats()["documents"] == 2


def test_ignored_and_merged_decisions_reapplied_after_force(tmp_settings, store, make_doc, pdfs):
    same = make_doc(title="Same paper", doi="10.1/x")
    parser = FakeParser(make_doc, docs={"a.pdf": same, "b.pdf": same})
    run_ingest(tmp_settings, parser, store, confirm_removals=YES)
    ids = sorted(r.id for r in store.list_documents())
    save_overrides(Overrides(merged=[(ids[0], ids[1])]), tmp_settings.paths.overrides_path)
    run_ingest(tmp_settings, parser, store, force=True, confirm_removals=YES)
    assert [r.id for r in store.list_documents()] == [ids[0]] and store.pending_duplicates() == []


def test_author_decisions_from_overrides_are_used(tmp_settings, store, make_doc, pdfs):
    docs = {"a.pdf": make_doc(authors=[("Adrien", "Varet")]), "b.pdf": make_doc(title="B", authors=[("A.", "Varet")])}
    save_overrides(Overrides(author_aliases={"a varet": "adrien varet"}), tmp_settings.paths.overrides_path)
    r = run_ingest(tmp_settings, FakeParser(make_doc, docs=docs), store, confirm_removals=YES)
    assert r.new_author_reviews == 0 and store.list_authors("varet")[0].document_count == 2
    assert load_overrides(tmp_settings.paths.overrides_path).author_aliases  # fichier intact


def test_force_with_missing_files_still_needs_confirmation(tmp_settings, store, make_doc, pdfs):
    run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=YES)
    for name in ("a.pdf", "b.pdf", "b (1).pdf"):
        (tmp_settings.paths.pdf_dir / name).unlink()
    r = run_ingest(tmp_settings, FakeParser(make_doc), store, force=True, confirm_removals=NO)
    assert r.aborted and store.stats()["documents"] == 2


def test_reapply_keeps_merge_decision(tmp_settings, store, make_doc, pdfs):
    from rag_publications.ingest.pipeline import reapply_document

    run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=YES)
    keep, drop = sorted(r.id for r in store.list_documents())
    save_overrides(Overrides(merged=[(keep, drop)]), tmp_settings.paths.overrides_path)
    store.set_superseded(drop, keep)
    reapply_document(tmp_settings, store, drop)
    assert [r.id for r in store.list_documents()] == [keep]


def test_force_reports_only_really_removed_files(tmp_settings, store, make_doc, pdfs):
    # Avec --force, les documents retraités sont effacés puis réinsérés : ce ne sont pas des suppressions.
    run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=YES)
    (tmp_settings.paths.pdf_dir / "a.pdf").unlink()
    r = run_ingest(tmp_settings, FakeParser(make_doc), store, force=True, confirm_removals=YES)
    assert r.removed == ["a.pdf"]


def test_force_from_cache_does_not_need_grobid(tmp_settings, store, make_doc, pdfs):
    run_ingest(tmp_settings, FakeParser(make_doc), store, confirm_removals=YES)
    offline = FakeParser(make_doc, alive=False)
    offline.has_cached = lambda doc_id: True
    r = run_ingest(tmp_settings, offline, store, force=True, confirm_removals=YES)
    assert len(r.processed) == 2
