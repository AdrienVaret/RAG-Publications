# RAG-Publications

Système RAG personnel sur des publications scientifiques PDF (informatique principalement, FR/EN, articles + thèses). Projet d'apprentissage : l'utilisateur veut **comprendre l'architecture** (problèmes en jeu et solutions), pas seulement obtenir du code.

## Comment travailler avec l'utilisateur

- Répondre **en français**. Expliquer les concepts avec des exemples tirés de son corpus ; il valide les choix section par section.
- **Budget API Anthropic très limité** : toujours signaler ce qui coûte (seuls `rag ask`, `rag chat`, `rag eval --answers` appellent l'API) ; modèle par défaut `claude-haiku-5-5`, plafond mensuel prévu.
- Ne pas passer outre une décision du document de conception : en discuter d'abord.

## Documents de référence (à lire avant de coder)

- Conception validée : `docs/superpowers/specs/2026-12-02-rag-publications-design.md` (fait foi).
- Plan du jalon 1 : `docs/superpowers/plans/2026-12-02-jalon1-ingestion-metadonnees.md`.
- État d'avancement et décisions prises en cours de route : `docs/notes/reprise-machine-perso.md`.

## Commandes

- Environnement : `uv sync` (Python 3.12, géré par uv).
- Tests : `uv run pytest -q` (les tests marqués `grobid` sont ignorés si GROBID ne répond pas).
- CLI : `uv run rag --help` (`ingest`, `status`, `docs …`, `authors …`).
- GROBID : conteneur Docker, image CRF, port 8070 (`grobid.url` dans `config.toml`).

## Règles du projet

- TDD : un test qui échoue d'abord, pour chaque comportement et chaque correctif.
- Les tests n'utilisent jamais le vrai GROBID (client HTTP simulé, `FakeParser`).
- Identité d'un document = SHA-256 du PDF. Le PDF n'est jamais modifié ; les sorties brutes de GROBID (`data/parsed/`) ne sont jamais supprimées.
- Toutes les décisions manuelles (corrections de fiche, doublons, alias d'auteurs) vivent dans `data/overrides.toml` et doivent survivre à `rag ingest --force`.
- Doublons et rapprochements d'auteurs ambigus : signalés, jamais fusionnés automatiquement.
- `data/` n'est pas versionné (PDF, base SQLite, overrides) ; `eval/` l'est.
- La CLI (`cli.py`) reste mince : la logique va dans la bibliothèque `src/rag_publications/`.
