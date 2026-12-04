-- Schéma SQLite de RAG-Publications (jalon 1 : fiches et métadonnées).
-- Les tables chunks / chunks_fts arrivent au jalon 2.

CREATE TABLE IF NOT EXISTS documents (
    id             TEXT PRIMARY KEY,          -- SHA-256 du PDF
    file_path      TEXT NOT NULL,             -- relatif à pdf_dir, notation POSIX
    title          TEXT,
    year           INTEGER,
    venue          TEXT,
    doi            TEXT,
    doc_type       TEXT NOT NULL DEFAULT 'other',
    language       TEXT,
    abstract       TEXT,
    page_count     INTEGER,
    parser         TEXT,
    parse_status   TEXT NOT NULL CHECK (parse_status IN ('ok', 'failed')),
    parse_error    TEXT,
    superseded_by  TEXT,                      -- doublon retiré par `rag docs merge`
    extracted_json TEXT,                      -- ParsedDocument avant corrections
    ingested_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS authors (
    id              INTEGER PRIMARY KEY,
    full_name       TEXT NOT NULL,
    normalized_name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS author_aliases (
    alias     TEXT PRIMARY KEY,               -- nom normalisé
    author_id INTEGER NOT NULL REFERENCES authors(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS document_authors (
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    author_id   INTEGER NOT NULL REFERENCES authors(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    affiliation TEXT,
    PRIMARY KEY (document_id, position)
);

CREATE TABLE IF NOT EXISTS sections (
    id          INTEGER PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    key         INTEGER NOT NULL,
    parent_id   INTEGER REFERENCES sections(id) ON DELETE CASCADE,
    level       INTEGER NOT NULL,
    number      TEXT,
    title       TEXT NOT NULL,
    page_start  INTEGER,
    page_end    INTEGER,
    ord         INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS paragraphs (
    id         INTEGER PRIMARY KEY,
    section_id INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    text       TEXT NOT NULL,
    page       INTEGER,
    ord        INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS figures_tables (
    id          INTEGER PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL CHECK (kind IN ('figure', 'table')),
    label       TEXT,
    caption     TEXT NOT NULL,
    page        INTEGER
);

CREATE TABLE IF NOT EXISTS bib_references (
    id                   INTEGER PRIMARY KEY,
    document_id          TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    title                TEXT,
    authors_raw          TEXT,
    year                 INTEGER,
    venue                TEXT,
    doi                  TEXT,
    resolved_document_id TEXT
);

CREATE TABLE IF NOT EXISTS author_review (
    id           INTEGER PRIMARY KEY,
    document_id  TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    author_id    INTEGER NOT NULL REFERENCES authors(id) ON DELETE CASCADE,  -- mention ambiguë
    candidate_id INTEGER NOT NULL REFERENCES authors(id) ON DELETE CASCADE,  -- auteur connu
    status       TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'rejected'))
);

CREATE TABLE IF NOT EXISTS duplicate_candidates (
    doc_a  TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    doc_b  TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ignored', 'merged')),
    PRIMARY KEY (doc_a, doc_b),
    CHECK (doc_a < doc_b)
);

CREATE INDEX IF NOT EXISTS idx_doc_authors_author ON document_authors(author_id);
CREATE INDEX IF NOT EXISTS idx_sections_doc ON sections(document_id);
CREATE INDEX IF NOT EXISTS idx_paragraphs_section ON paragraphs(section_id);
