# Reprise sur la machine perso — état au 2026-12-03

Ce document remplace la conversation Claude Code tenue sur le PC de travail (non transférable). Il suffit de le lire avec `CLAUDE.md` pour reprendre.

## Où on en est

- **Conception** : validée intégralement (`docs/superpowers/specs/2026-12-02-rag-publications-design.md`).
- **Jalon 1 (ingestion & métadonnées)** : tâches 1 à 11 du plan faites, sur la branche `jalon1-ingestion` (pas encore fusionnée dans `main`). 123 tests passent. Une revue indépendante de tout le code a été faite ; ses remarques critiques et importantes sont corrigées.
- **Reste** : la **tâche 12** (validation sur le corpus réel), impossible sur le PC de travail car le proxy d'entreprise bloque le téléchargement de l'image Docker GROBID. Ensuite : fusion dans `main`, puis jalon 2.

## Installer la machine perso (Windows)

1. Docker Desktop (active WSL2 lui-même), Git, uv, Claude Code.
2. `git clone https://github.com/AdrienVaret/RAG-Publications.git` puis `git switch jalon1-ingestion`, et configurer `git config user.email "31927248+AdrienVaret@users.noreply.github.com"`. Les PDF (`data/pdf/`, non versionnés) sont à retélécharger depuis leurs sources (HAL, theses.fr, éditeurs, arXiv) : seul leur contenu compte, pas leur nom.
3. Dans le dossier du projet :
   - `uv sync`
   - `docker run -d --name rag-grobid -p 8070:8070 --restart unless-stopped grobid/grobid:0.8.2-crf` (si ce tag n'existe pas, prendre la dernière image CRF de GROBID ; `scripts/grobid.sh` fait la même chose sous Linux/WSL)
   - `uv run rag status` → GROBID doit être « joignable »

## Tâche 12 — à faire ensemble

1. `uv run rag ingest` → attendu : 27 documents traités, `these_CHERIF (1).pdf` signalé comme doublon exact ignoré. Noter les échecs et le temps total.
2. Relancer `uv run rag ingest` → rien à traiter.
3. **Capturer une sortie GROBID réelle comme fixture de test** : copier `data/parsed/<hash de ecai2004.pdf>.tei.xml` vers `tests/fixtures/real_ecai2004.tei.xml` ; le test `test_real_grobid_output_parses` cessera d'être ignoré. Vérifier aussi `uv run pytest -m grobid`.
4. `uv run rag docs report` → relever les anomalies (thèses, `HAL-deposit-…`, `02x04`).
5. `uv run rag docs duplicates` → attendu : `Manuscrit_de_these.pdf` / `these_adrien_varet.pdf` si ce sont deux versions du même document.
6. Corriger 2–3 fiches (`rag docs set`), traiter `rag authors review`, puis `uv run rag ingest --force --yes` → les décisions doivent toujours être appliquées.
7. `uv run rag authors show "jegou"` et `"varet"` → l'utilisateur confirme que les listes sont complètes (usage 3).
8. Consigner les constats dans `docs/notes/jalon1-constats.md`.

**Points à vérifier sur la sortie GROBID réelle** (non vérifiables sans GROBID, signalés par la revue) :
- les pages des paragraphes sont-elles renseignées (GROBID respecte-t-il `teiCoordinates=p`) ?
- le résumé commence-t-il par le mot « Abstract » (titre de `div` inclus) ?
- texte perdu dans les `<formula>`, `<list>` et les annexes de `<back>` (important pour les thèses ?) ;
- type de document deviné correct pour chaque fichier.

## Décisions prises pendant l'implémentation (à connaître)

1. « these » sans accent n'est un indice de thèse que dans le **nom de fichier** (mot anglais courant) ; titre et 1re page exigent « thèse », thesis, manuscrit, doctorat ou phd ; ≥ 100 pages → thèse.
2. Tables SQL `bib_references` et colonne `ord` (mots réservés `references`, `order`).
3. Fusionner deux auteurs supprime l'auteur absorbé et ses lignes de revue ; la décision vit dans `overrides.toml` (alias).
4. Les alias d'auteurs sont suivis en chaîne (a → b → c) et appliqués quel que soit l'ordre de traitement des PDF.
5. Un PDF déplacé/renommé mais identique n'est pas réanalysé : seul son chemin change.
6. Entre copies identiques, on garde le chemin déjà connu, sinon le nom le plus court.
7. Le garde-fou des suppressions (> 1 document disparu → confirmation) s'applique aussi avec `--force`.
8. `--force` relit le TEI en cache au lieu de relancer GROBID (spec §6) ; pour forcer une nouvelle analyse d'un PDF, supprimer `data/parsed/<hash>.tei.xml`. Une sortie GROBID inexploitable n'est jamais mise en cache.
9. `rag docs set/unset` réécrit la fiche : les doublons « en attente » de ce document disparaissent jusqu'au prochain `--force` ; les décisions de fusion sont conservées.
10. La réapplication d'une fiche est dans `ingest/pipeline.py` (`reapply_document`) : c'est là qu'il faudra réindexer les chunks au jalon 2.
11. La sortie console est forcée en UTF-8 (`cli.run`), sinon Windows plante sur les accents et `→ ↔ ≤` dès que la sortie est redirigée.

## Remarques mineures laissées de côté

- GROBID qui s'arrête en cours d'ingestion : tous les documents restants sont marqués en échec (puis retentés) au lieu d'interrompre.
- Ctrl-C entre l'enregistrement d'un document et la détection de doublons : ce document n'est plus comparé.
- Un document retiré comme doublon ne peut plus être désigné en CLI (annuler une fusion = éditer `overrides.toml`).
- Ouvrir la base crée un `rag.sqlite` vide.
- Un nom de fichier ressemblant à une date (`2021.0315.pdf`) serait pris pour un preprint arXiv.

## Contexte utilisateur

- Le PC de travail (Windows Enterprise, proxy) ne peut pas lancer GROBID : y développer uniquement avec GROBID simulé.
- Budget API très limité : Haiku par défaut, coût affiché et plafonné (jalon 3).
