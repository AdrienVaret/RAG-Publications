import pytest

from rag_publications.ingest.names import KnownAuthor, match_author, normalize_name, normalize_title


@pytest.mark.parametrize(
    "fn,sn,exp",
    [
        ("A.", "Varet", "a varet"),
        ("Philippe", "Jégou", "philippe jegou"),
        ("Jean-Charles", "Régin", "jean charles regin"),
        ("", "Cooper", "cooper"),
        ("  Cyril ", "TERRIOUX", "cyril terrioux"),
    ],
)
def test_normalize_name(fn, sn, exp):
    assert normalize_name(fn, sn) == exp


def test_normalize_title():
    assert normalize_title("BenzAI : A Program — to Design  Benzénoïdes!") == "benzai a program to design benzenoides"


def test_match_exact():
    m = match_author("adrien varet", [KnownAuthor(1, "adrien varet")], {}, set())
    assert (m.kind, m.author_id) == ("exact", 1)


def test_match_initial_is_ambiguous_not_merged():
    m = match_author("a varet", [KnownAuthor(1, "adrien varet")], {}, set())
    assert (m.kind, m.author_id, m.candidates) == ("ambiguous", None, [1])


def test_match_full_name_against_known_initial_is_ambiguous():
    m = match_author("adrien varet", [KnownAuthor(1, "a varet")], {}, set())
    assert (m.kind, m.candidates) == ("ambiguous", [1])


def test_match_typo_is_ambiguous():
    m = match_author("philippe jegoux", [KnownAuthor(1, "philippe jegou")], {}, set())
    assert m.kind == "ambiguous"


def test_match_alias_resolves():
    m = match_author("a varet", [KnownAuthor(1, "adrien varet")], {"a varet": "adrien varet"}, set())
    assert (m.kind, m.author_id) == ("exact", 1)


def test_match_distinct_pair_is_new():
    m = match_author("a varet", [KnownAuthor(1, "adrien varet")], {}, {frozenset({"a varet", "adrien varet"})})
    assert m.kind == "new"


def test_match_other_surname_is_new():
    assert match_author("a varet", [KnownAuthor(1, "adrien martin")], {}, set()).kind == "new"


def test_match_different_forename_same_surname_is_new():
    assert match_author("cyril varet", [KnownAuthor(1, "adrien varet")], {}, set()).kind == "new"


def test_match_alias_chain_is_followed():
    aliases = {"a varet": "adrien varet", "adrien varet": "adrien p varet"}
    m = match_author("a varet", [KnownAuthor(7, "adrien p varet")], aliases, set())
    assert (m.kind, m.author_id) == ("exact", 7)


def test_match_alias_cycle_does_not_hang():
    m = match_author("x y", [], {"x y": "z y", "z y": "x y"}, set())
    assert m.kind in ("new", "ambiguous")
