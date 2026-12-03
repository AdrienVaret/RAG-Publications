import pytest

from rag_publications.overrides import (
    DocumentOverride,
    Overrides,
    OverridesError,
    apply_document_override,
    load_overrides,
    save_overrides,
    unknown_document_keys,
)


def test_missing_file_is_empty(tmp_path):
    assert load_overrides(tmp_path / "o.toml") == Overrides()


def test_roundtrip(tmp_path):
    o = Overrides(
        documents={"h": DocumentOverride(year=2023, authors=["Adrien Varet"])},
        author_aliases={"a varet": "adrien varet"},
        author_distinct=[("a martin", "alain martin")],
        merged=[("h1", "h2")],
        ignored_duplicates=[("h3", "h4")],
    )
    save_overrides(o, tmp_path / "o.toml")
    assert load_overrides(tmp_path / "o.toml") == o


def test_file_is_readable_toml_with_documented_sections(tmp_path):
    save_overrides(Overrides(documents={"h": DocumentOverride(year=2023)}, merged=[("a", "b")]), tmp_path / "o.toml")
    text = (tmp_path / "o.toml").read_text(encoding="utf-8")
    assert '[documents.h]' in text and "[duplicates]" in text


def test_malformed_toml_reports_path_and_line(tmp_path):
    p = tmp_path / "o.toml"
    p.write_text("[documents\nx=1", encoding="utf-8")
    with pytest.raises(OverridesError, match=r"o\.toml.*line 1"):
        load_overrides(p)


def test_invalid_value_reports_error(tmp_path):
    p = tmp_path / "o.toml"
    p.write_text('[documents.h]\nyear = "deux mille"\n', encoding="utf-8")
    with pytest.raises(OverridesError):
        load_overrides(p)


def test_apply_replaces_only_given_fields(parsed_doc):
    d, t = apply_document_override(
        parsed_doc, "article", DocumentOverride(year=1999, doc_type="thesis", authors=["Jean Charles Régin"])
    )
    assert (d.year, t, d.title) == (1999, "thesis", parsed_doc.title)
    assert [(a.forename, a.surname, a.position) for a in d.authors] == [("Jean Charles", "Régin", 0)]
    assert parsed_doc.year == 2021  # l'original n'est pas modifié


def test_apply_none_is_identity(parsed_doc):
    assert apply_document_override(parsed_doc, "article", None) == (parsed_doc, "article")


def test_unknown_keys():
    assert unknown_document_keys(Overrides(documents={"zz": DocumentOverride()}), {"aa"}) == ["zz"]


@pytest.mark.parametrize("content", ["duplicates = 5\n", 'authors = "x"\n', "documents = [1]\n"])
def test_wrong_shape_reports_error(tmp_path, content):
    p = tmp_path / "o.toml"
    p.write_text(content, encoding="utf-8")
    with pytest.raises(OverridesError):
        load_overrides(p)
