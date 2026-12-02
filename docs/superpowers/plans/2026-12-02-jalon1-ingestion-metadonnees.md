# Jalon 1 — Ingestion & métadonnées : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** transformer les PDF de `data/pdf/` en fiches structurées dans SQLite (métadonnées, auteurs, sections, paragraphes, légendes, références), avec ingestion incrémentale, corrections manuelles persistantes, et les commandes `rag ingest`, `rag status`, `rag docs …`, `rag authors …`. À la fin, l'usage 3 (« articles de l'auteur X ») fonctionne sans LLM.

**Architecture :** GROBID (conteneur Docker dans WSL2) analyse chaque PDF et renvoie du TEI XML, conservé tel quel dans `data/parsed/`. Le TEI est converti en un modèle `ParsedDocument` indépendant du parseur, enrichi (type de document, normalisation des auteurs, corrections de `overrides.toml`), puis écrit dans SQLite, document par document, dans une transaction. La CLI Typer est un client mince de la bibliothèque `rag_publications`.

**Tech Stack :** Python 3.12, uv, httpx, lxml, pydantic v2, pymupdf, rapidfuzz, tomli-w, Typer, Rich, pytest. SQLite (module standard `sqlite3`).

**Spec :** `docs/superpowers/specs/2026-12-02-rag-publications-design.md` (§3, §4, §7, §8, §12, §14). Lire le spec avant chaque tâche.

**Hors périmètre de ce jalon :** chunking, embeddings, LanceDB, FTS5, `rag search`, `rag reindex`, l'agent, l'évaluation (jalons 2 à 4). Là où le spec demande une action sur les chunks (ex. `docs set` → réindexation), le jalon 1 ne fait rien et le jalon 2 ajoutera l'appel.

## Global Constraints

- Python **3.12** (pas la 3.14 système), environnement géré par **uv** ; commande CLI `rag` déclarée dans `pyproject.toml` (`[project.scripts] rag = "rag_publications.cli:app"`), lancée par `uv run rag …`.
- Code dans `src/rag_publications/` ; tests dans `tests/` ; `data/` exclu de git ; `eval/` versionné.
- Identifiant d'un document = **SHA-256 du contenu du fichier** (hex, 64 caractères).
- GROBID : service HTTP, URL configurable (`grobid.url`, défaut `http://localhost:8070`), image **CRF** lancée dans le Docker Engine de WSL2 (**jamais Docker Desktop**).
- Sorties brutes du parseur conservées dans `data/parsed/<hash>.tei.xml`, **jamais supprimées** par l'ingestion.
- Toutes les décisions manuelles (corrections de fiche, types, doublons, alias et distinctions d'auteurs) vivent dans `data/overrides.toml` (clé document = hash) et sont réappliquées à chaque ingestion, y compris `--force`.
- `doc_type` ∈ {`article`, `thesis`, `book_chapter`, `preprint`, `other`}.
- Doublons logiques : **signalés, jamais fusionnés automatiquement**. Rapprochements d'auteurs ambigus : **listés pour revue, jamais fusionnés en silence**.
- Suppressions à l'ingestion : si **plus d'un** document doit être supprimé, afficher la liste et demander confirmation (`--yes` pour passer outre).
- Le PDF n'est jamais modifié.
- Aucun appel réseau autre que GROBID local (consolidation CrossRef de GROBID **désactivée** par défaut : `grobid.consolidate_header = 0`).
- Désignation d'un document dans la CLI : nom de fichier (avec ou sans `.pdf`), préfixe de hash ≥ 6 caractères, ou fragment de titre ; ambiguïté → liste des correspondances et sortie en erreur.
- Messages de la CLI en **français**.

## Review Focus

1. **GROBID non démarré** au lancement de `rag ingest` → message clair (« GROBID injoignable sur … : lancez `scripts/grobid.sh start` »), code de sortie non nul, **aucune** modification de la base. → tests dans les tâches 8 et 10.
2. **PDF que GROBID n'arrive pas à lire** (corrompu, scanné, timeout sur une thèse) → document marqué `failed` avec le message, les autres continuent, et **un document en échec est retenté** à l'ingestion suivante. → tests dans les tâches 2, 7 et 8.
3. **Ingestion interrompue** (Ctrl-C, exception au milieu d'un document) → base cohérente : chaque document est écrit dans une seule transaction ; relancer `rag ingest` reprend là où ça s'est arrêté. → test dans la tâche 6.
4. **Noms de fichiers Windows réels** (espaces, parenthèses, accents : `these_CHERIF (1).pdf`) → scan, hash et désignation par nom fonctionnent. → tests dans les tâches 7 et 9.
5. **`overrides.toml` invalide ou obsolète** (TOML mal formé, hash qui n'existe plus) → TOML mal formé : erreur claire avec la ligne ; hash inconnu : avertissement, pas de plantage. → test dans la tâche 5.

---

## Structure des fichiers

```
pyproject.toml, config.toml, .gitignore
scripts/grobid.sh                      # start | stop | status du conteneur GROBID (WSL)
src/rag_publications/
  __init__.py
  config.py                            # Settings + load_settings
  parsing/
    __init__.py
    models.py                          # ParsedDocument & co (pydantic)
    base.py                            # Parser (Protocol), ParseError
    tei.py                             # TEI XML -> ParsedDocument
    grobid.py                          # GrobidParser (HTTP + cache data/parsed/)
  ingest/
    __init__.py
    files.py                           # scan_pdfs, sha256_file, page_count
    plan.py                            # plan_ingest (diff disque <-> base)
    names.py                           # normalize_name, normalize_title, match_author
    doctype.py                         # guess_doc_type
    duplicates.py                      # find_duplicates
    pipeline.py                        # run_ingest (orchestration)
  overrides.py                         # lecture/écriture/application de overrides.toml
  store/
    __init__.py
    schema.sql
    db.py                              # Store : tout accès SQLite
  resolve.py                           # resolve_document
  cli.py                               # Typer : ingest, status, docs, authors
tests/
  conftest.py
  fixtures/sample.tei.xml
  test_config.py, test_tei.py, test_grobid.py, test_names.py, test_doctype.py,
  test_duplicates.py, test_overrides.py, test_store.py, test_plan.py,
  test_pipeline.py, test_resolve.py, test_cli_docs.py, test_cli_authors.py
```

---

### Task 1 : socle du projet (uv, git, config)

**Files :**
- Create : `pyproject.toml`, `config.toml`, `.gitignore`, `src/rag_publications/__init__.py`, `src/rag_publications/config.py`, `tests/conftest.py`, `tests/test_config.py`

**Interfaces :**
- Produces :
  - `class Settings(BaseModel)` avec sous-modèles `PathsSettings(pdf_dir, parsed_dir, db_path, overrides_path: Path)` et `GrobidSettings(url: str = "http://localhost:8070", timeout_s: float = 300, consolidate_header: int = 0)` ; attributs `settings.paths`, `settings.grobid`.
  - `load_settings(config_path: Path | None = None) -> Settings` : lit `config.toml` (défaut : à la racine du projet) ; les chemins relatifs sont résolus par rapport au dossier du fichier de config ; clés absentes → valeurs par défaut (`data/pdf`, `data/parsed`, `data/rag.sqlite`, `data/overrides.toml`).
  - Fixture pytest `tmp_settings(tmp_path) -> Settings` (tous les chemins sous `tmp_path`, dossiers créés).

- [ ] **Step 1 : installer uv et initialiser git**

Run : `python -m pip install --user uv` puis `uv --version` (si `uv` n'est pas dans le PATH, utiliser `python -m uv`).
Run : `git init` à la racine, puis `git add docs/ && git commit -m "docs: spec et plan du jalon 1"` (message terminé par la ligne d'attribution `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`).

- [ ] **Step 2 : créer `pyproject.toml` et l'environnement**

`requires-python = ">=3.12,<3.13"`, build backend hatchling, package `src/rag_publications`, dépendances : `httpx`, `lxml`, `pydantic>=2`, `pymupdf`, `rapidfuzz`, `tomli-w`, `typer`, `rich` ; groupe dev : `pytest`. Script `rag = "rag_publications.cli:app"`. `.gitignore` : `data/`, `.venv/`, `__pycache__/`, `*.egg-info/`.
Run : `uv python install 3.12 && uv sync`
Expected : `.venv` créé, `uv run python --version` → `Python 3.12.x`.

- [ ] **Step 3 : écrire le test de config**

```python
def test_defaults_when_file_missing(tmp_path):
    s = load_settings(tmp_path / "config.toml")
    assert s.paths.pdf_dir == tmp_path / "data" / "pdf"
    assert s.grobid.url == "http://localhost:8070"
    assert s.grobid.consolidate_header == 0

def test_relative_paths_resolved_against_config_dir(tmp_path):
    (tmp_path / "config.toml").write_text('[paths]\npdf_dir = "corpus"\n[grobid]\nurl = "http://h:9"\n', encoding="utf-8")
    s = load_settings(tmp_path / "config.toml")
    assert s.paths.pdf_dir == tmp_path / "corpus"
    assert s.grobid.url == "http://h:9"
```

- [ ] **Step 4 : vérifier l'échec** — Run : `uv run pytest tests/test_config.py -v` → FAIL (import).

- [ ] **Step 5 : implémenter `config.py`** (`tomllib` pour la lecture) et `config.toml` à la racine avec les valeurs par défaut explicites (sections `[paths]`, `[grobid]`), plus la fixture `tmp_settings` dans `conftest.py`.

- [ ] **Step 6 : vérifier** — Run : `uv run pytest -v` → PASS.

- [ ] **Step 7 : commit** — `git add -A && git commit -m "chore: socle du projet (uv, config)"`

---

### Task 2 : GROBID dans WSL + client HTTP

**Files :**
- Create : `scripts/grobid.sh`, `src/rag_publications/parsing/__init__.py`, `parsing/base.py`, `parsing/grobid.py` (partie HTTP), `tests/test_grobid.py`

**Interfaces :**
- Produces :
  - `class ParseError(Exception)`.
  - `class Parser(Protocol)` : `name: str` ; `def parse(self, pdf_path: Path, doc_id: str) -> ParsedDocument`.
  - `class GrobidParser` : `__init__(self, settings: GrobidSettings, raw_dir: Path, client: httpx.Client | None = None)` ; `name = "grobid"` ; `is_alive(self) -> bool` (GET `/api/isalive`, `False` sur toute erreur réseau) ; `fetch_tei(self, pdf_path: Path, doc_id: str) -> bytes`.
  - `fetch_tei` : si `raw_dir/<doc_id>.tei.xml` existe, le renvoie sans appel réseau ; sinon POST multipart `input=<pdf>` sur `/api/processFulltextDocument` avec `consolidateHeader=<settings>`, `teiCoordinates` répété pour `head`, `p`, `figure`, `biblStruct`, timeout `settings.timeout_s` ; écrit la réponse dans le cache puis la renvoie. Statut HTTP ≠ 200, réponse vide ou exception httpx → `ParseError` avec le message (statut + début du corps).

- [ ] **Step 1 : script `scripts/grobid.sh`**

Sous-commandes `start` (`docker run -d --name rag-grobid -p 8070:8070 --restart unless-stopped $GROBID_IMAGE`, ou `docker start rag-grobid` si le conteneur existe), `stop`, `status` (`curl -s localhost:8070/api/isalive`). `GROBID_IMAGE` surchargeable, défaut : la dernière image **CRF** officielle (vérifier le tag sur Docker Hub : `grobid/grobid:<version>-crf`, sinon `lfoppiano/grobid:<version>`).
Run (PowerShell) : `wsl -d Ubuntu-22.04 -- bash scripts/grobid.sh start` puis `... status`
Expected : `true` (le premier démarrage télécharge l'image et peut prendre plusieurs minutes). Vérifier depuis Windows : `curl http://localhost:8070/api/isalive` → `true`.

- [ ] **Step 2 : tests (avec `httpx.MockTransport`, sans réseau)**

```python
def test_is_alive_false_when_unreachable(tmp_path):
    p = GrobidParser(GrobidSettings(url="http://127.0.0.1:1"), tmp_path)
    assert p.is_alive() is False

def test_fetch_tei_writes_cache_and_reuses_it(tmp_path, sample_pdf):
    calls = []
    def handler(req):
        calls.append(req.url.path)
        return httpx.Response(200, content=b"<TEI/>")
    p = GrobidParser(GrobidSettings(), tmp_path, httpx.Client(transport=httpx.MockTransport(handler)))
    assert p.fetch_tei(sample_pdf, "abc") == b"<TEI/>"
    assert (tmp_path / "abc.tei.xml").read_bytes() == b"<TEI/>"
    p.fetch_tei(sample_pdf, "abc")
    assert calls == ["/api/processFulltextDocument"]

def test_fetch_tei_raises_parse_error_on_500(tmp_path, sample_pdf):
    handler = lambda req: httpx.Response(500, text="boom")
    p = GrobidParser(GrobidSettings(), tmp_path, httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(ParseError, match="500"):
        p.fetch_tei(sample_pdf, "x")
    assert not (tmp_path / "x.tei.xml").exists()

@pytest.mark.grobid
def test_live_grobid_on_real_pdf(tmp_path):   # ignoré si GROBID ne répond pas
    ...  # fetch_tei sur data/pdf/ecai2004.pdf → commence par b"<?xml" et contient b"<TEI"
```

Fixture `sample_pdf` dans `conftest.py` : un PDF d'une page généré avec pymupdf (`fitz.open(); page.insert_text(...)`). Marqueur `grobid` déclaré dans `pyproject.toml` ; le test est `skip` si `is_alive()` est faux.

- [ ] **Step 3 : vérifier l'échec**, **Step 4 : implémenter**, **Step 5 : vérifier** — `uv run pytest tests/test_grobid.py -v` → PASS (le test live passe si GROBID tourne).

- [ ] **Step 6 : capturer une fixture réelle** — copier `data/parsed/<hash>.tei.xml` produit par le test live (ecai2004) vers `tests/fixtures/real_ecai2004.tei.xml` (utilisée en tâche 3).

- [ ] **Step 7 : commit** — `feat: client GROBID et script de lancement WSL`

---

### Task 3 : modèle `ParsedDocument` et conversion TEI

**Files :**
- Create : `parsing/models.py`, `parsing/tei.py`, `tests/fixtures/sample.tei.xml`, `tests/test_tei.py`
- Modify : `parsing/grobid.py` (ajout de `parse`)

**Interfaces :**
- Produces (pydantic, `models.py`) :
  - `Author(forename: str = "", surname: str, full_name: str, affiliation: str | None = None, position: int)`
  - `Paragraph(text: str, page: int | None, order: int)`
  - `Section(key: int, parent_key: int | None, level: int, number: str | None, title: str, page_start: int | None, page_end: int | None, order: int, paragraphs: list[Paragraph])` — `key` est un index local au document (0, 1, …).
  - `FigureTable(kind: Literal["figure", "table"], label: str | None, caption: str, page: int | None)`
  - `Reference(title: str | None, authors_raw: str, year: int | None, venue: str | None, doi: str | None)`
  - `ParsedDocument(title: str | None, authors: list[Author], year: int | None, venue: str | None, doi: str | None, abstract: str | None, keywords: list[str], language: str | None, sections: list[Section], figures: list[FigureTable], references: list[Reference])`
- Produces (`tei.py`) : `tei_to_document(tei: bytes) -> ParsedDocument` (lève `ParseError` si le XML est invalide ou si le document n'a ni titre ni section ni résumé).
- Produces (`grobid.py`) : `GrobidParser.parse(self, pdf_path: Path, doc_id: str) -> ParsedDocument` = `tei_to_document(self.fetch_tei(...))`.

Règles de conversion (namespace TEI `http://www.tei-c.org/ns/1.0`) :
- titre : `teiHeader//titleStmt/title[@type='main']` ; auteurs : `sourceDesc/biblStruct/analytic/author/persName` (`forename[@type='first']` + `forename[@type='middle']`, `surname`), affiliation = premier `affiliation/orgName` concaténé ; auteurs sans `surname` ignorés ; `position` à partir de 0 dans l'ordre du TEI.
- année : premier `date[@when]` de `sourceDesc//imprint` (4 premiers caractères) ; venue : `monogr/title` ; DOI : `idno[@type='DOI']` ; résumé : texte de `profileDesc/abstract` ; mots-clés : `textClass/keywords/term` ; langue : `@xml:lang` de `teiHeader` ou de la racine.
- sections : chaque `text/body/div` ayant un `head` ; `number` = `head/@n` ; `level` = nombre de composants de `number` (`"3.2"` → 2), 1 si absent ; `parent_key` = dernière section précédente de niveau inférieur ; les `p` d'un `div` sans `head` sont rattachés à la section précédente (ou à une section `"Introduction"` de niveau 1 si aucune).
- page : premier nombre de l'attribut `coords` (`"3,72.0,..."` → 3) ; `page_start`/`page_end` d'une section = min/max des pages de ses paragraphes et de son titre.
- figures : `text/body//figure` ; `kind = "table"` si `@type="table"` ; `label` = `label`, `caption` = `head` + `figDesc`.
- références : `back//listBibl/biblStruct` ; `authors_raw` = « Prénom Nom » séparés par `; `.
- espaces normalisés (`" ".join(text.split())`) partout.

- [ ] **Step 1 : écrire `tests/fixtures/sample.tei.xml`** — TEI minimal à la main contenant : titre « Solving CSP with Decomposition », 2 auteurs (« Philippe » « Jégou », « A. » « Varet »), date `2021`, DOI `10.1/abc`, résumé, `xml:lang="en"`, 3 `div` (`head n="1"` Introduction avec 2 `p` coords page 1 ; `head n="2"` Method coords page 2 ; `head n="2.1"` Details coords page 3), une `figure type="table"`, 2 `biblStruct`.

- [ ] **Step 2 : tests**

```python
def test_header(sample_tei):
    d = tei_to_document(sample_tei)
    assert d.title == "Solving CSP with Decomposition"
    assert [(a.forename, a.surname, a.position) for a in d.authors] == [("Philippe", "Jégou", 0), ("A.", "Varet", 1)]
    assert (d.year, d.doi, d.language) == (2021, "10.1/abc", "en")

def test_section_tree_and_pages(sample_tei):
    s = tei_to_document(sample_tei).sections
    assert [(x.number, x.level, x.parent_key) for x in s] == [("1", 1, None), ("2", 1, None), ("2.1", 2, 1)]
    assert (s[0].page_start, s[0].page_end, len(s[0].paragraphs)) == (1, 1, 2)

def test_figures_and_references(sample_tei):
    d = tei_to_document(sample_tei)
    assert d.figures[0].kind == "table" and len(d.references) == 2

def test_invalid_xml_raises():
    with pytest.raises(ParseError):
        tei_to_document(b"not xml")

def test_real_grobid_output_parses():
    d = tei_to_document((FIXTURES / "real_ecai2004.tei.xml").read_bytes())
    assert d.title and d.authors and len(d.sections) >= 3
```

- [ ] **Step 3 : échec**, **Step 4 : implémenter** (`lxml.etree`), **Step 5 : vérifier** — `uv run pytest tests/test_tei.py -v` → PASS.

- [ ] **Step 6 : commit** — `feat: conversion TEI -> ParsedDocument`

---

### Task 4 : heuristiques — noms d'auteurs, type de document, doublons

**Files :**
- Create : `ingest/__init__.py`, `ingest/names.py`, `ingest/doctype.py`, `ingest/duplicates.py`, `tests/test_names.py`, `tests/test_doctype.py`, `tests/test_duplicates.py`

**Interfaces :**
- Produces (`names.py`) :
  - `normalize_name(forename: str, surname: str) -> str` : « prénom nom », minuscules, sans accents (NFKD), ponctuation retirée (points supprimés, tirets → espace), espaces compactés. `("A.", "Varet")` → `"a varet"` ; `("Philippe", "Jégou")` → `"philippe jegou"`.
  - `normalize_title(title: str) -> str` : minuscules, sans accents, sans ponctuation, espaces compactés.
  - `@dataclass KnownAuthor(id: int, normalized_name: str)`
  - `@dataclass AuthorMatch(kind: Literal["exact", "ambiguous", "new"], author_id: int | None, candidates: list[int])`
  - `match_author(normalized: str, known: list[KnownAuthor], aliases: dict[str, str], distinct: set[frozenset[str]]) -> AuthorMatch`
- Produces (`doctype.py`) : `DocType = Literal["article", "thesis", "book_chapter", "preprint", "other"]` ; `guess_doc_type(title: str | None, venue: str | None, filename: str, page_count: int, first_page_text: str) -> DocType`.
- Produces (`duplicates.py`) : `@dataclass DocSummary(id: str, title: str | None, doi: str | None, author_names: set[str])` ; `find_duplicates(doc: DocSummary, others: list[DocSummary]) -> list[tuple[str, str]]` → liste de `(autre_id, raison)` avec raison `"doi"` ou `"titre+auteurs"`.

Règles :
- `match_author` : (1) si `normalized` est une clé de `aliases`, on cherche sa valeur à la place ; (2) nom identique à un auteur connu → `exact` ; (3) sinon, candidats = auteurs connus de **même nom de famille** (dernier mot) dont les prénoms sont compatibles (initiale ↔ prénom complet : `"a"` compatible avec `"adrien"`) **ou** similarité `rapidfuzz.fuzz.ratio ≥ 90` ; on retire les paires présentes dans `distinct` ; ≥ 1 candidat → `ambiguous` ; aucun → `new`.
- `guess_doc_type` (premier critère vérifié) : motif arXiv dans le nom de fichier (`\d{4}\.\d{4,5}(v\d+)?`) → `preprint` ; « thèse », « these », « thesis », « manuscrit », « doctorat », « phd » dans titre/nom de fichier/texte de la 1ʳᵉ page, ou `page_count ≥ 100` → `thesis` ; « chapter »/« chapitre » dans le nom de fichier ou la venue → `book_chapter` ; venue ou titre présent → `article` ; sinon `other`.
- `find_duplicates` : DOI égal (insensible à la casse) → `"doi"` ; sinon `fuzz.ratio(normalize_title(a), normalize_title(b)) ≥ 92` **et** au moins un nom d'auteur normalisé commun → `"titre+auteurs"`. Titres vides → jamais doublon.

- [ ] **Step 1 : tests**

```python
@pytest.mark.parametrize("fn,sn,exp", [("A.", "Varet", "a varet"), ("Philippe", "Jégou", "philippe jegou"),
                                         ("Jean-Charles", "Régin", "jean charles regin"), ("", "Cooper", "cooper")])
def test_normalize_name(fn, sn, exp): assert normalize_name(fn, sn) == exp

def test_match_exact():
    assert match_author("adrien varet", [KnownAuthor(1, "adrien varet")], {}, set()).kind == "exact"
def test_match_initial_is_ambiguous_not_merged():
    m = match_author("a varet", [KnownAuthor(1, "adrien varet")], {}, set())
    assert (m.kind, m.candidates) == ("ambiguous", [1])
def test_match_alias_resolves():
    m = match_author("a varet", [KnownAuthor(1, "adrien varet")], {"a varet": "adrien varet"}, set())
    assert (m.kind, m.author_id) == ("exact", 1)
def test_match_distinct_pair_is_new():
    m = match_author("a varet", [KnownAuthor(1, "adrien varet")], {}, {frozenset({"a varet", "adrien varet"})})
    assert m.kind == "new"
def test_match_other_surname_is_new():
    assert match_author("a varet", [KnownAuthor(1, "adrien martin")], {}, set()).kind == "new"

def test_doctype_rules():
    assert guess_doc_type(None, None, "2408.11181v1.pdf", 12, "") == "preprint"
    assert guess_doc_type("X", None, "these_CHERIF.pdf", 40, "") == "thesis"
    assert guess_doc_type("X", None, "a.pdf", 180, "") == "thesis"
    assert guess_doc_type("X", "Springer", "volume-1-chapitre-17-Springer.pdf", 20, "") == "book_chapter"
    assert guess_doc_type("X", "CP 2020", "cp2020b.pdf", 16, "") == "article"
    assert guess_doc_type(None, None, "x.pdf", 3, "") == "other"

def test_duplicates():
    a = DocSummary("a", "BenzAI: a program", "10.1/X", {"adrien varet"})
    assert find_duplicates(DocSummary("b", "Other", "10.1/x", set()), [a]) == [("a", "doi")]
    assert find_duplicates(DocSummary("c", "BenzAI : A program", None, {"adrien varet"}), [a]) == [("a", "titre+auteurs")]
    assert find_duplicates(DocSummary("d", "BenzAI: a program", None, {"someone else"}), [a]) == []
```

- [ ] **Step 2 : échec**, **Step 3 : implémenter**, **Step 4 : vérifier** — `uv run pytest tests/test_names.py tests/test_doctype.py tests/test_duplicates.py -v` → PASS.

- [ ] **Step 5 : commit** — `feat: normalisation des auteurs, type de document, doublons`

---

### Task 5 : `overrides.toml`

**Files :**
- Create : `src/rag_publications/overrides.py`, `tests/test_overrides.py`

**Interfaces :**
- Produces :
  - `class DocumentOverride(BaseModel)` : `title`, `year`, `venue`, `doi`, `doc_type`, `authors: list[str] | None` (tous optionnels, `None` = pas de correction).
  - `class Overrides(BaseModel)` : `documents: dict[str, DocumentOverride]`, `merged: list[tuple[str, str]]` (garder, retirer), `ignored_duplicates: list[tuple[str, str]]`, `author_aliases: dict[str, str]` (nom normalisé → nom normalisé canonique), `author_distinct: list[tuple[str, str]]`.
  - `class OverridesError(Exception)`.
  - `load_overrides(path: Path) -> Overrides` : fichier absent → `Overrides()` vide ; TOML invalide → `OverridesError` dont le message contient le chemin et le numéro de ligne.
  - `save_overrides(overrides: Overrides, path: Path) -> None` (`tomli_w`, écriture atomique : fichier temporaire puis `os.replace`).
  - `apply_document_override(doc: ParsedDocument, doc_type: DocType, ov: DocumentOverride | None) -> tuple[ParsedDocument, DocType]` : remplace les champs non `None` ; `authors` remplace toute la liste (chaque chaîne découpée en prénom = tout sauf le dernier mot, nom = dernier mot ; positions 0..n).
  - `unknown_document_keys(overrides: Overrides, known_ids: set[str]) -> list[str]` (pour avertir des hash obsolètes).

Format TOML :
```toml
[documents."<hash>"]
title = "…"
year = 2023
doc_type = "thesis"
authors = ["Adrien Varet", "Cyril Terrioux"]

[duplicates]
merged = [["<hash_garde>", "<hash_retire>"]]
ignored = [["<hash1>", "<hash2>"]]

[authors]
aliases = { "a varet" = "adrien varet" }
distinct = [["a martin", "alain martin"]]
```

- [ ] **Step 1 : tests**

```python
def test_missing_file_is_empty(tmp_path): assert load_overrides(tmp_path / "o.toml") == Overrides()
def test_roundtrip(tmp_path):
    o = Overrides(documents={"h": DocumentOverride(year=2023, authors=["Adrien Varet"])},
                  author_aliases={"a varet": "adrien varet"}, merged=[("h1", "h2")])
    save_overrides(o, tmp_path / "o.toml"); assert load_overrides(tmp_path / "o.toml") == o
def test_malformed_toml_reports_line(tmp_path):
    p = tmp_path / "o.toml"; p.write_text("[documents\nx=1", encoding="utf-8")
    with pytest.raises(OverridesError, match="ligne 1|line 1"): load_overrides(p)
def test_apply_replaces_only_given_fields(parsed_doc):
    d, t = apply_document_override(parsed_doc, "article", DocumentOverride(year=1999, doc_type="thesis", authors=["Jean Charles Régin"]))
    assert (d.year, t, d.title) == (1999, "thesis", parsed_doc.title)
    assert [(a.forename, a.surname) for a in d.authors] == [("Jean Charles", "Régin")]
def test_unknown_keys(): assert unknown_document_keys(Overrides(documents={"zz": DocumentOverride()}), {"aa"}) == ["zz"]
```

(`parsed_doc` : fixture dans `conftest.py` = `tei_to_document(sample.tei.xml)`.)

- [ ] **Step 2 : échec**, **Step 3 : implémenter**, **Step 4 : vérifier** — `uv run pytest tests/test_overrides.py -v` → PASS.

- [ ] **Step 5 : commit** — `feat: corrections manuelles persistantes (overrides.toml)`

---

### Task 6 : base SQLite (`Store`)

**Files :**
- Create : `store/__init__.py`, `store/schema.sql`, `store/db.py`, `tests/test_store.py`

**Interfaces :**
- Schéma (`schema.sql`, `PRAGMA foreign_keys = ON`, suppressions en `ON DELETE CASCADE`) : tables du §8 du spec **sauf `chunks`/`chunks_fts`** (jalon 2), avec ces ajustements :
  - `documents` : + `parse_error TEXT`, `superseded_by TEXT` (doublon retiré par `docs merge`), `extracted_json TEXT` (le `ParsedDocument` brut avant corrections, pour `docs unset`).
  - `sections` : + `key INTEGER` local ; `paragraphs.section_id` → `sections.id`.
  - `authors.normalized_name UNIQUE` ; `author_aliases(alias PRIMARY KEY, author_id)`.
  - `author_review(id, document_id, author_id, candidate_id, status CHECK IN ('pending','confirmed','rejected'))` : `author_id` = l'auteur créé pour la mention ambiguë, `candidate_id` = l'auteur connu qui pourrait être le même.
  - `duplicate_candidates(doc_a, doc_b, reason, status CHECK IN ('pending','ignored','merged'), PRIMARY KEY(doc_a, doc_b))` avec `doc_a < doc_b`.
- Produces (`db.py`) :
  - `@dataclass KnownDoc(path: str, parse_status: Literal["ok", "failed"])`
  - `class Store` : `__init__(self, db_path: Path)` (crée le schéma si besoin) ; méthodes :
    - `known_documents() -> dict[str, KnownDoc]`
    - `save_document(doc_id: str, file_path: str, doc: ParsedDocument, extracted: ParsedDocument, doc_type: DocType, page_count: int, parser: str, author_aliases: dict[str, str], author_distinct: set[frozenset[str]]) -> None` — **une seule transaction** : supprime une éventuelle ligne existante pour `doc_id`, insère document, sections, paragraphes, figures, références ; pour chaque auteur, `match_author` (tâche 4) sur les auteurs connus → `exact` : lien vers l'auteur ; `new` : crée l'auteur ; `ambiguous` : crée l'auteur **et** une ligne `author_review` `pending` par candidat.
    - `save_failure(doc_id: str, file_path: str, error: str) -> None`
    - `delete_document(doc_id: str) -> None` (cascade ; supprime aussi les auteurs devenus orphelins)
    - `document_summaries() -> list[DocSummary]` ; `add_duplicate(a: str, b: str, reason: str) -> None` (ignore si la paire existe déjà, quel que soit son statut)
    - lecture : `list_documents(doc_type: str | None = None, author: str | None = None, failed: bool = False) -> list[DocRow]`, `get_document(doc_id) -> DocDetail`, `list_authors(filter: str | None = None) -> list[AuthorRow]`, `get_author_documents(author_id: int) -> list[DocRow]`, `pending_author_reviews() -> list[ReviewRow]`, `pending_duplicates() -> list[DuplicateRow]`, `stats() -> dict[str, int]` (documents, failed, authors, pending_reviews, pending_duplicates).
    - écriture manuelle : `merge_authors(keep_id: int, drop_id: int) -> None` (déplace les liens, crée l'alias, supprime `drop`), `set_review_status(review_id: int, status: str) -> None`, `set_duplicate_status(a: str, b: str, status: str) -> None`, `set_superseded(drop_id: str, keep_id: str) -> None`.
  - `DocRow`, `DocDetail`, `AuthorRow`, `ReviewRow`, `DuplicateRow` : dataclasses définies dans `db.py` avec les colonnes nécessaires aux affichages du §12 (id, fichier, type, année, titre, auteurs, statut ; pour `DocDetail` : + résumé, venue, DOI, plan des sections avec pages, nb de références et de légendes, erreur de parsing).
  - `list_documents` exclut les documents `superseded_by` non nuls.

- [ ] **Step 1 : tests**

```python
def test_save_and_read_back(store, parsed_doc):
    store.save_document("h1", "a.pdf", parsed_doc, parsed_doc, "article", 10, "grobid", {}, set())
    d = store.get_document("h1")
    assert d.title == parsed_doc.title and len(d.sections) == 3 and d.reference_count == 2
    assert store.known_documents() == {"h1": KnownDoc("a.pdf", "ok")}

def test_same_author_across_documents_is_linked(store, parsed_doc):
    store.save_document("h1", "a.pdf", parsed_doc, parsed_doc, "article", 10, "grobid", {}, set())
    store.save_document("h2", "b.pdf", parsed_doc, parsed_doc, "article", 10, "grobid", {}, set())
    jegou = next(a for a in store.list_authors("jegou"))
    assert jegou.document_count == 2

def test_ambiguous_author_creates_pending_review(store, parsed_doc, make_doc):
    store.save_document("h1", "a.pdf", make_doc(authors=[("Adrien", "Varet")]), parsed_doc, "article", 1, "grobid", {}, set())
    store.save_document("h2", "b.pdf", make_doc(authors=[("A.", "Varet")]), parsed_doc, "article", 1, "grobid", {}, set())
    assert len(store.pending_author_reviews()) == 1
    assert len(store.list_authors("varet")) == 2          # pas fusionné en silence

def test_delete_cascades_and_removes_orphan_authors(store, parsed_doc):
    store.save_document("h1", "a.pdf", parsed_doc, parsed_doc, "article", 10, "grobid", {}, set())
    store.delete_document("h1")
    assert store.stats()["documents"] == 0 and store.list_authors() == []

def test_failure_in_save_rolls_back(store, parsed_doc, monkeypatch):     # Review Focus 3
    monkeypatch.setattr(store, "_insert_references", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        store.save_document("h1", "a.pdf", parsed_doc, parsed_doc, "article", 10, "grobid", {}, set())
    assert store.known_documents() == {} and store.list_authors() == []

def test_merge_authors(store, ...): ...  # après merge : 1 auteur, 2 documents, alias présent
```

(`store` : fixture `Store(tmp_path / "t.sqlite")` ; `make_doc` : fabrique un `ParsedDocument` minimal avec les auteurs donnés. La méthode privée `_insert_references` est le point d'insertion des références utilisé par `save_document`.)

- [ ] **Step 2 : échec**, **Step 3 : implémenter**, **Step 4 : vérifier** — `uv run pytest tests/test_store.py -v` → PASS.

- [ ] **Step 5 : commit** — `feat: schéma SQLite et accès aux données`

---

### Task 7 : fichiers et plan d'ingestion

**Files :**
- Create : `ingest/files.py`, `ingest/plan.py`, `tests/test_plan.py`

**Interfaces :**
- Produces (`files.py`) : `scan_pdfs(pdf_dir: Path) -> list[Path]` (récursif, extension `.pdf` insensible à la casse, trié) ; `sha256_file(path: Path) -> str` (lecture par blocs de 1 Mo) ; `pdf_info(path: Path) -> tuple[int, str]` (nombre de pages, texte de la 1ʳᵉ page, via pymupdf ; `(0, "")` si pymupdf échoue).
- Produces (`plan.py`) :
  - `@dataclass IngestPlan(new: list[tuple[Path, str]], replaced: list[tuple[Path, str, str]], removed: list[tuple[str, str]], retry_failed: list[tuple[Path, str]], unchanged: list[str], exact_duplicates: list[tuple[Path, str]])` — `replaced` = (chemin, nouveau hash, ancien hash), `removed` = (hash, chemin).
  - `plan_ingest(on_disk: list[tuple[Path, str]], known: dict[str, KnownDoc], pdf_dir: Path, force: bool) -> IngestPlan`.

Règles : chemins comparés en relatif à `pdf_dir` en notation POSIX ; même hash vu deux fois sur le disque → le premier (ordre trié) compte, les suivants vont dans `exact_duplicates` ; hash connu `ok` → `unchanged` ; hash connu `failed` → `retry_failed` ; hash inconnu dont le chemin correspond à un document connu → `replaced` ; sinon `new` ; document connu dont le hash n'est plus sur le disque et dont le chemin n'a pas été repris → `removed`. `force=True` → tous les fichiers du disque vont dans `new`, et tous les documents connus dans `removed`.

- [ ] **Step 1 : tests**

```python
def test_plan_cases(tmp_path):
    d = tmp_path
    known = {"h_ok": KnownDoc("a.pdf", "ok"), "h_fail": KnownDoc("b.pdf", "failed"),
             "h_old": KnownDoc("c.pdf", "ok"), "h_gone": KnownDoc("d.pdf", "ok")}
    disk = [(d / "a.pdf", "h_ok"), (d / "b.pdf", "h_fail"), (d / "c.pdf", "h_new_c"),
            (d / "e.pdf", "h_e"), (d / "these_CHERIF (1).pdf", "h_e")]
    p = plan_ingest(disk, known, d, force=False)
    assert p.unchanged == ["h_ok"] and p.retry_failed == [(d / "b.pdf", "h_fail")]
    assert p.replaced == [(d / "c.pdf", "h_new_c", "h_old")] and p.removed == [("h_gone", "d.pdf")]
    assert p.new == [(d / "e.pdf", "h_e")] and p.exact_duplicates == [(d / "these_CHERIF (1).pdf", "h_e")]

def test_force_reprocesses_everything(tmp_path): ...

def test_scan_and_hash_windows_names(tmp_path):                         # Review Focus 4
    f = tmp_path / "sous dossier" / "thèse_CHERIF (1).PDF"; f.parent.mkdir(); f.write_bytes(b"%PDF-1.4 x")
    assert scan_pdfs(tmp_path) == [f] and len(sha256_file(f)) == 64
```

- [ ] **Step 2 : échec**, **Step 3 : implémenter**, **Step 4 : vérifier** — `uv run pytest tests/test_plan.py -v` → PASS.

- [ ] **Step 5 : commit** — `feat: inventaire des PDF et plan d'ingestion`

---

### Task 8 : orchestration `run_ingest`

**Files :**
- Create : `ingest/pipeline.py`, `tests/test_pipeline.py`

**Interfaces :**
- Consumes : `Parser`, `ParseError` (t.2/3), `match_author` via `Store` (t.6), `guess_doc_type`, `find_duplicates` (t.4), `load_overrides`, `apply_document_override`, `unknown_document_keys` (t.5), `scan_pdfs`, `sha256_file`, `pdf_info`, `plan_ingest` (t.7).
- Produces :
  - `@dataclass IngestReport(plan: IngestPlan, processed: list[str], failed: list[tuple[str, str]], removed: list[str], new_duplicates: list[tuple[str, str, str]], new_author_reviews: int, warnings: list[str], aborted: bool)`
  - `class GrobidUnavailable(Exception)`
  - `run_ingest(settings: Settings, parser: Parser, store: Store, *, force: bool = False, confirm_removals: Callable[[list[tuple[str, str]]], bool], on_progress: Callable[[str, int, int], None] | None = None) -> IngestReport`

Déroulé :
1. charger `overrides.toml` (erreur → propagée telle quelle) ; scanner et hacher ; `plan_ingest`.
2. si `plan.new + plan.replaced + plan.retry_failed` non vide et que le parseur a une méthode `is_alive` qui renvoie `False` → `GrobidUnavailable` **avant toute écriture**.
3. si `len(removed) > 1` (en comptant les anciens hash de `replaced` exclus) et `confirm_removals(removed)` est faux → `aborted=True`, rien n'est écrit.
4. supprimer `removed` et les anciens hash de `replaced`.
5. pour chaque fichier à traiter : `parser.parse` → `ParseError` : `save_failure`, ajouté à `failed`, on continue ; sinon `pdf_info`, `guess_doc_type`, `apply_document_override` (corrections de `overrides.documents[hash]`), `save_document` (avec `author_aliases` et `author_distinct` des overrides), puis `find_duplicates` contre `store.document_summaries()` → `add_duplicate` pour chaque paire non listée dans `overrides.ignored_duplicates` ni `merged`.
6. réappliquer `overrides.merged` (`set_superseded`) et `ignored_duplicates` (`set_duplicate_status(..., "ignored")`).
7. `warnings` += hash de `overrides.documents` inconnus (`unknown_document_keys`), + fichiers de `exact_duplicates` (« doublon exact ignoré : … »).

- [ ] **Step 1 : tests** (parseur factice : classe de test implémentant `Parser`, renvoyant `parsed_doc` ou levant `ParseError` selon le nom de fichier ; `is_alive` configurable)

```python
def test_first_ingest_then_idempotent(tmp_settings, fake_parser, store, pdfs):   # pdfs: crée 3 PDF dont 1 doublon exact
    r1 = run_ingest(tmp_settings, fake_parser, store, confirm_removals=lambda _: True)
    assert len(r1.processed) == 2 and len(r1.plan.exact_duplicates) == 1
    r2 = run_ingest(tmp_settings, fake_parser, store, confirm_removals=lambda _: True)
    assert r2.processed == [] and fake_parser.calls == 2

def test_parse_failure_is_recorded_and_retried(...):                              # Review Focus 2
    # 1er run : "corrompu.pdf" lève ParseError -> failed, les autres OK
    # 2e run avec un parseur qui réussit -> le document passe à "ok"

def test_grobid_down_changes_nothing(tmp_settings, store, pdfs):                  # Review Focus 1
    with pytest.raises(GrobidUnavailable):
        run_ingest(tmp_settings, FakeParser(alive=False), store, confirm_removals=lambda _: True)
    assert store.stats()["documents"] == 0

def test_mass_removal_needs_confirmation(...):
    # ingest 3 docs, supprimer 2 fichiers, confirm_removals=lambda _: False -> aborted, toujours 3 docs

def test_overrides_applied_and_survive_force(...):
    # overrides.documents[hash].year = 1999 -> fiche en 1999 ; puis force=True -> toujours 1999

def test_duplicate_detected_but_not_merged(...):
    # deux PDF différents, même DOI -> 1 duplicate pending, 2 documents listés
```

- [ ] **Step 2 : échec**, **Step 3 : implémenter**, **Step 4 : vérifier** — `uv run pytest tests/test_pipeline.py -v` → PASS.

- [ ] **Step 5 : commit** — `feat: orchestration de l'ingestion incrémentale`

---

### Task 9 : désignation d'un document

**Files :**
- Create : `src/rag_publications/resolve.py`, `tests/test_resolve.py`

**Interfaces :**
- Produces : `class DocumentNotFound(Exception)` ; `class AmbiguousDocument(Exception)` avec attribut `candidates: list[DocRow]` ; `resolve_document(store: Store, query: str) -> str` (renvoie le hash).

Ordre : (1) nom de fichier exact, insensible à la casse, avec ou sans `.pdf` (comparaison sur le nom seul, sans dossier) ; (2) si `query` fait ≥ 6 caractères hexadécimaux : préfixe de hash ; (3) fragment de titre (comparaison sur `normalize_title`). Le premier niveau qui donne exactement 1 résultat gagne ; un niveau à plusieurs résultats → `AmbiguousDocument` ; aucun niveau → `DocumentNotFound`. Documents `superseded_by` exclus.

- [ ] **Step 1 : tests**

```python
def test_by_filename_with_or_without_ext(store_with_docs):
    assert resolve_document(store_with_docs, "benzai_jcim") == resolve_document(store_with_docs, "BENZAI_JCIM.pdf")
def test_by_hash_prefix(store_with_docs): assert resolve_document(store_with_docs, "3fa9c1") == "3fa9c1" + "0" * 58
def test_by_title_fragment_accent_insensitive(store_with_docs): assert resolve_document(store_with_docs, "benzenoides") == ...
def test_filename_with_spaces_and_parens(store_with_docs): assert resolve_document(store_with_docs, "these_CHERIF (1)") == ...
def test_ambiguous_lists_candidates(store_with_docs):
    with pytest.raises(AmbiguousDocument) as e: resolve_document(store_with_docs, "these")
    assert len(e.value.candidates) >= 2
def test_not_found(store_with_docs):
    with pytest.raises(DocumentNotFound): resolve_document(store_with_docs, "zzz")
```

- [ ] **Step 2 : échec**, **Step 3 : implémenter**, **Step 4 : vérifier** — `uv run pytest tests/test_resolve.py -v` → PASS.

- [ ] **Step 5 : commit** — `feat: désignation d'un document par nom, hash ou titre`

---

### Task 10 : CLI — `rag ingest`, `rag status`, `rag docs …`

**Files :**
- Create : `src/rag_publications/cli.py`, `tests/test_cli_docs.py`

**Interfaces :**
- Consumes : `load_settings`, `GrobidParser`, `Store`, `run_ingest`, `GrobidUnavailable`, `OverridesError`, `resolve_document`, `load_overrides`/`save_overrides`, `DocumentOverride`.
- Produces : `app: typer.Typer` avec sous-applications `docs` et `authors` (la seconde remplie en tâche 11) ; helper `_open(ctx) -> tuple[Settings, Store]` ; option globale `--config PATH`.

Commandes (affichage Rich ; textes en français ; codes de sortie : 0 succès, 1 erreur, 2 ambiguïté/non trouvé) :
- `rag ingest [--force] [--yes]` : barre de progression ; bilan (nouveaux, retraités, supprimés, échecs avec message, doublons exacts ignorés, doublons probables, rapprochements d'auteurs à revoir, avertissements) ; `GrobidUnavailable` → message « GROBID injoignable sur <url> : lancez `wsl -d Ubuntu-22.04 -- bash scripts/grobid.sh start` », sortie 1 ; `OverridesError` → message, sortie 1 ; confirmation des suppressions via `typer.confirm` (refusée automatiquement si stdin n'est pas interactif et sans `--yes`).
- `rag status` : `store.stats()` + GROBID joignable oui/non.
- `rag docs list [--type T] [--author A] [--failed]` : tableau id court (8 car.), fichier, type, année, titre (tronqué), auteurs (3 premiers + « … »).
- `rag docs show DOC` : fiche complète (`DocDetail`).
- `rag docs report` : une ligne par document avec titre ?, nb auteurs, année, nb sections, nb références ; anomalies en rouge : parsing en échec, 0 auteur, pas d'année, pas de titre, ≤ 1 section, 0 référence ; total des anomalies en bas.
- `rag docs set DOC [--title] [--year] [--type] [--venue] [--doi] [--authors "A; B"]` : refusé avec un message si le document est en échec de parsing (pas de fiche extraite à corriger) ; sinon met à jour `overrides.documents[hash]` (fusion avec l'existant), sauvegarde, puis réapplique : charge `extracted_json`, `apply_document_override`, `save_document` (le jalon 2 ajoutera ici la réindexation des chunks).
- `rag docs unset DOC [--title] [--year] [--type] [--venue] [--doi] [--authors]` : sans option → supprime toute l'entrée ; sinon remet les champs cités à `None` ; même réapplication.
- `rag docs duplicates` : paires `pending` avec raison.
- `rag docs merge GARDER RETIRER` : `overrides.merged` += paire, `set_superseded`, statut `merged`.
- `rag docs ignore DOC1 DOC2` : `overrides.ignored_duplicates` += paire, statut `ignored`.
- `AmbiguousDocument` → tableau des candidats + « Précisez (nom complet ou id) », sortie 2 ; `DocumentNotFound` → sortie 2.

- [ ] **Step 1 : tests** (`typer.testing.CliRunner`, base pré-remplie via `Store` + fichier de config temporaire)

```python
def test_docs_list_and_show(runner, cfg_with_docs):
    r = runner.invoke(app, ["--config", cfg_with_docs, "docs", "list"]); assert r.exit_code == 0 and "benzai_jcim" in r.stdout
    r = runner.invoke(app, ["--config", cfg_with_docs, "docs", "show", "benzai_jcim"]); assert "Introduction" in r.stdout

def test_docs_set_persists_and_unset_restores(runner, cfg_with_docs, overrides_path):
    runner.invoke(app, ["--config", cfg_with_docs, "docs", "set", "benzai_jcim", "--year", "1999"])
    assert "1999" in runner.invoke(app, ["--config", cfg_with_docs, "docs", "show", "benzai_jcim"]).stdout
    assert load_overrides(overrides_path).documents  # écrit sur disque
    runner.invoke(app, ["--config", cfg_with_docs, "docs", "unset", "benzai_jcim", "--year"])
    assert "1999" not in runner.invoke(app, ["--config", cfg_with_docs, "docs", "show", "benzai_jcim"]).stdout

def test_ambiguous_doc_exits_2(runner, cfg_with_docs):
    assert runner.invoke(app, ["--config", cfg_with_docs, "docs", "show", "these"]).exit_code == 2

def test_report_flags_missing_authors(runner, cfg_with_docs): ...
def test_merge_hides_dropped_doc(runner, cfg_with_docs): ...
def test_ingest_grobid_down_message(runner, cfg_empty):   # GROBID pointé sur un port fermé
    r = runner.invoke(app, ["--config", cfg_empty, "ingest"]); assert r.exit_code == 1 and "GROBID injoignable" in r.stdout
```

- [ ] **Step 2 : échec**, **Step 3 : implémenter**, **Step 4 : vérifier** — `uv run pytest tests/test_cli_docs.py -v` → PASS ; `uv run rag --help` affiche `ingest`, `status`, `docs`, `authors`.

- [ ] **Step 5 : commit** — `feat: CLI ingest, status et docs`

---

### Task 11 : CLI — `rag authors …`

**Files :**
- Modify : `src/rag_publications/cli.py`
- Create : `tests/test_cli_authors.py`

**Interfaces :**
- Consumes : `Store.list_authors`, `get_author_documents`, `pending_author_reviews`, `merge_authors`, `set_review_status` ; `load_overrides`/`save_overrides` ; `normalize_name`.

Commandes :
- `rag authors list [FILTRE] [--sort docs|name]` : nom, nb de documents, variantes connues (alias).
- `rag authors show NOM` : recherche par nom normalisé contenant `normalize`(NOM) ; plusieurs auteurs → liste et sortie 2 ; sinon variantes, affiliations, documents (id court, année, titre).
- `rag authors review` : pour chaque revue `pending` : « « A. Varet » (constraints22) ↔ « Adrien Varet » (6 docs) — même personne ? [o/n/p] » ; `o` → `merge_authors(candidat, mention)`, `overrides.author_aliases[mention] = candidat`, statut `confirmed` ; `n` → `overrides.author_distinct` += paire, statut `rejected` ; `p` → passer. Sauvegarde de `overrides.toml` après chaque réponse.
- `rag authors merge NOM1 NOM2` : NOM1 est gardé ; alias NOM2 → NOM1 dans les overrides ; `merge_authors`.
- `rag authors split ALIAS AUTEUR` : retire l'alias des overrides, ajoute la paire à `author_distinct`, puis affiche « relancez `rag ingest --force` pour réattribuer les documents » (la réattribution exige de relire les fiches).

- [ ] **Step 1 : tests**

```python
def test_review_yes_merges_and_persists_alias(runner, cfg_with_ambiguous_author, overrides_path):
    r = runner.invoke(app, ["--config", cfg_with_ambiguous_author, "authors", "review"], input="o\n")
    assert r.exit_code == 0
    assert load_overrides(overrides_path).author_aliases == {"a varet": "adrien varet"}
    assert "2" in runner.invoke(app, ["--config", cfg_with_ambiguous_author, "authors", "show", "adrien varet"]).stdout

def test_review_no_records_distinct(runner, cfg_with_ambiguous_author, overrides_path):
    runner.invoke(app, ["--config", cfg_with_ambiguous_author, "authors", "review"], input="n\n")
    assert load_overrides(overrides_path).author_distinct == [("a varet", "adrien varet")]

def test_show_lists_documents_of_author(runner, cfg_with_docs): ...   # usage 3
```

- [ ] **Step 2 : échec**, **Step 3 : implémenter**, **Step 4 : vérifier** — `uv run pytest -v` (toute la suite) → PASS.

- [ ] **Step 5 : commit** — `feat: CLI authors (liste, fiche, revue, fusion)`

---

### Task 12 : validation sur le corpus réel

Pas de nouveau code sauf correctifs ; c'est le critère de fin du jalon.

- [ ] **Step 1 :** `wsl -d Ubuntu-22.04 -- bash scripts/grobid.sh start` puis `uv run rag status` → GROBID joignable.
- [ ] **Step 2 :** `uv run rag ingest` sur les 28 PDF → attendu : 27 documents traités, `these_CHERIF (1).pdf` signalé comme doublon exact, temps total affiché ; noter les échecs éventuels.
- [ ] **Step 3 :** relancer `uv run rag ingest` → attendu : rien à traiter, aucun appel à GROBID.
- [ ] **Step 4 :** `uv run rag docs report` → relever les anomalies (thèses, `HAL-deposit-…`, `02x04`) ; `uv run rag docs duplicates` → attendu : la paire `Manuscrit_de_these` / `these_adrien_varet` si ce sont bien deux versions du même document.
- [ ] **Step 5 :** avec l'utilisateur : corriger 2 ou 3 fiches avec `rag docs set`, traiter `rag authors review`, puis `uv run rag ingest --force --yes` → les corrections et décisions sont toujours appliquées.
- [ ] **Step 6 :** `uv run rag authors show "jegou"` et `uv run rag authors show "varet"` → l'utilisateur confirme que les listes sont complètes et exactes (usage 3).
- [ ] **Step 7 :** consigner les constats (qualité GROBID par type de document, temps d'ingestion) dans `docs/notes/jalon1-constats.md` ; commit `docs: constats du jalon 1`.
