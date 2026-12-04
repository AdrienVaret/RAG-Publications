# Jalon 1 — constats de la validation sur le corpus réel (tâche 12)

Validation faite les 3 et 4 décembre 2026 sur la machine perso (Windows, Docker Desktop, GROBID 0.8.2 CRF).
Corpus : 28 PDF, dont une copie exacte (`these_CHERIF (1).pdf`) → 27 documents analysés, 26 après fusion d'un doublon.

## Résultat des étapes

| Étape | Résultat |
|---|---|
| 1. Première ingestion | 27 traités, 0 échec ; copie exacte ignorée |
| 2. Réingestion | 0 traité, 27 inchangés : l'identité par SHA-256 fonctionne |
| 3. Fixture TEI réelle | `tests/fixtures/real_ecai2004.tei.xml` ; `test_real_grobid_output_parses` et `pytest -m grobid` passent |
| 4. Rapport de qualité | 28 anomalies au départ (surtout « pas d'année ») → 1 après corrections (poster d'une page, normal) |
| 5. Doublons | 0 paire au départ (faux négatif, voir plus bas) ; après correctif DOI : `CHB.pdf` = `heuristics21.pdf`, fusionnés |
| 6. Corrections + `--force` | 24 fiches corrigées par `rag docs set` ; fusion et corrections survivent à `rag ingest --force` |
| 7. Listes par auteur | Jégou 6, Varet 8, Terrioux 16 : confirmées complètes par l'utilisateur |

## Ce que GROBID fait bien

- **Pages** : les 3 586 paragraphes et 823 sections ont une page (`teiCoordinates` respecté).
- **Résumé** : jamais préfixé par « Abstract ».
- **Corps et bibliographie** des articles : sections et références extraites sur tous les documents.

## Ce que GROBID fait mal (sans consolidation)

1. **Année absente pour 24 documents sur 27.** GROBID ne lit que la date imprimée dans l'en-tête ; elle manque
   presque toujours dans les versions auteur et les actes. Notre parseur n'est pas en cause (`<date/>` vide).
2. **En-tête des thèses raté.** Le modèle d'en-tête, appris sur des articles, prend la « liste des publications »
   pour l'en-tête : titre « List of Publications… », auteurs fabriqués en recollant les co-auteurs
   (« Djamal Habet Cherif », « Matthieu Py Habet », « Proof »), ou rien du tout (`these_adrien_varet`).
3. **Noms mal découpés** : prénom/nom inversés quand le PDF écrit « Jégou Philippe » ; auteurs avalés par le
   titre quand celui-ci porte des appels de note et des ORCID (`cp2020b`, `Article_CP`) ; auteurs coupés
   (« Achref El » / « Mouelhi Philippe Jégou ») ; co-auteurs perdus (`aij2003`, `heuristics21`).
4. **Titre = nom de la revue** pour une version éditeur (`ejorUB2019`).
5. **DOI avec le point final de la phrase** (« …-z. ») : faisait échouer la détection de doublon par DOI.
   → **corrigé** (commit `42f04f6`) : le parseur TEI retire la ponctuation finale.
6. **Début de résumé perdu** sur `ecai2004` (« 22] presents… »).
7. Le DOI de `these_CHERIF` était celui d'un article de sa liste de publications.

Conséquence : la revue des auteurs faite après la première ingestion portait sur des noms fabriqués, et ses
deux décisions étaient **fausses**, pas seulement inutiles. L'alias « djamal mohamed sami cherif » →
« djamal habet cherif » et le couple distinct « a habet » / « andre abrame habet » reposaient sur des noms qui
recollaient trois personnes distinctes (Djamal Habet, Mohamed Sami Cherif, André Abramé). L'alias aurait
rattaché un futur « Djamal Mohamed Sami Cherif » à un auteur mêlant Habet et Cherif. Les deux décisions ont été
retirées de `overrides.toml` le 2026-12-04.

**Leçon — ordre des opérations après une ingestion :** relire `rag docs report`, corriger les fiches
(`rag docs set --authors`) **avant** de trancher `rag authors review`. Sinon on statue sur des noms inventés par
GROBID, et ces décisions survivent à `--force` alors que les noms ont disparu.

## Sources de métadonnées comparées

- **Consolidation CrossRef de GROBID** (`consolidateHeader=1`, essai sur 14 PDF hors cache) : 5 fiches remises
  d'aplomb (auteurs, titre, année, revue, DOI), toutes des articles de revue. Échecs : actes de conférence,
  preprints arXiv (DOI DataCite), documents sans titre extrait, DOI ponctués. Envoie titres et auteurs à CrossRef.
- **Page de garde HAL** (« To cite this version ») : présente sur 15 PDF, donne auteurs, titre, revue ou
  conférence et année exacts, thèses comprises. **Meilleure source pour ce corpus.**
- Nom de fichier (`aij2003`, `cp2014a`…) : indice d'année, fragile.

## Correctifs faits pendant la tâche 12

- DOI sans ponctuation finale (document et références).
- Bilan de `--force` : les documents retraités n'étaient plus comptés comme « supprimés ».

## Pistes (à discuter, rien n'est décidé)

1. **Extracteur de page de garde HAL** : prioritaire sur l'en-tête GROBID quand la page existe.
2. **Consolidation CrossRef** pour les articles de revue (le réglage `grobid.consolidate_header` existe déjà).
   Problème : refaire l'analyse remplace le TEI en cache, alors que les sorties brutes ne doivent jamais être
   supprimées → il faudrait conserver plusieurs versions du TEI.
3. Retirer l'astérisque d'appel de note en fin de titre (« … CSPs * »).
4. Détection de doublons : un document sans titre n'est comparé que par DOI.
5. Les décisions d'auteurs devenues sans objet (alias ou couple distinct dont aucun nom n'existe plus en base)
   pourraient être signalées par `rag status`.

## Remarques d'ergonomie

- `rag docs report` est illisible dans un terminal de 80 colonnes (colonnes tronquées).
- `rag docs merge` sur un document déjà retiré répond « aucun document ne correspond » au lieu de dire qu'il
  est déjà fusionné.
- `rag authors list` compte aussi les documents retirés comme doublons (Djamal Habet : 4, dont `CHB.pdf`),
  alors que `rag authors show` ne les affiche pas (3).
