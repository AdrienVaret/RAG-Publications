# RAG-Publications — Spécifications de conception

*Date : 2026-12-02 · Statut : **validé** par l'utilisateur le 2026-12-02 (toutes sections)*

Légende : les points marqués **[décidé]** viennent de l'utilisateur ; les points marqués **[proposition]** sont des choix de conception faits pendant la rédaction, à corriger si besoin.

---

## 1. Intention

Construire un système RAG personnel permettant d'interroger un corpus de publications scientifiques au format PDF (articles, thèses, chapitres de livre).

Le projet est aussi un **projet d'apprentissage** : l'objectif est de comprendre les problèmes posés par un RAG sur documents scientifiques (PDF en double colonne, formules, tableaux, bibliographies, multilinguisme) et les solutions d'architecture qui y répondent. **[décidé]** Le défi porte sur l'architecture, pas sur la réécriture d'un parseur PDF : on s'appuie sur des briques existantes reconnues.

## 2. Objectifs, non-objectifs, anti-objectifs

### Objectifs
- **[décidé]** Usages de départ :
  1. Obtenir des informations sur un article précis (« quelle méthode est utilisée dans l'article X ? »).
  2. Obtenir la liste des articles traitant d'un sujet (« quels articles parlent de Max-SAT ? »).
  3. Obtenir la liste des articles d'un auteur.
- **[décidé]** Ces usages ne sont pas exhaustifs : l'architecture doit permettre d'en ajouter sans re-parser le corpus ni réécrire le cœur.
- Toute réponse générée cite ses sources (document + section + page).
- Chaque composant majeur (parseur, modèle d'embeddings, LLM, stockage vectoriel) est remplaçable derrière une interface, pour pouvoir comparer des alternatives.

### Non-objectifs
- Multi-utilisateur, authentification, déploiement serveur. **[décidé]** Outil personnel, un seul utilisateur.
- Interface graphique dans un premier temps. **[décidé]** Ligne de commande d'abord ; une UI web pourra venir plus tard au-dessus du même cœur.
- Écrire son propre parseur PDF.
- Passage à l'échelle au-delà de quelques milliers de documents.

### Anti-objectifs (ce qui ferait échouer le projet même s'il « marche »)
- Des réponses non sourcées ou des citations inventées.
- Une liste « articles de l'auteur X » incomplète ou contenant des faux positifs parce qu'elle passerait par une recherche vectorielle approximative au lieu d'un filtre exact.
- Un framework qui cache les mécanismes au point qu'on ne comprend plus pourquoi le système répond ce qu'il répond.
- Devoir re-traiter tous les PDF pour chaque nouvel usage.

## 3. Contraintes

| Élément | Valeur | Conséquence |
|---|---|---|
| OS | Windows 11 (poste de travail ; migration prévue vers une machine perso) | GROBID ne tourne pas nativement sous Windows ; tout ce qui dépend de la machine passe par `config.toml` |
| Docker Desktop | **[décidé]** interdit sur le poste de travail | — |
| WSL2 | Ubuntu 22.04, ~7 Go de RAM alloués, **Docker Engine 29.8 déjà fonctionnel** (sans Docker Desktop) | GROBID tourne en conteneur dans WSL, joignable depuis Windows sur `localhost:8070` |
| GPU | RTX A2000 Laptop, 8 Go VRAM | embeddings locaux OK ; LLM local de qualité limité |
| RAM | 16 Go | suffisant |
| Python système | 3.14 | trop récent pour certaines libs ML → venv **Python 3.12** **[décidé]** |
| Corpus initial | 28 PDF dans `data/pdf/`, ~57 Mo | voir §4 |
| LLM | **[décidé]** via API, Claude (Anthropic), interface interchangeable | **Budget API très limité** : modèle économique par défaut, coût mesuré et plafonné (§11) |
| Embeddings | **[décidé]** en local | voir §8 |

## 4. Corpus

État constaté au 2026-12-02 :
- 28 fichiers, informatique principalement (programmation par contraintes, SAT/Max-SAT, heuristiques), avec des incursions en chimie computationnelle (PAH, benzénoïdes). **[décidé]** Informatique principale, autres disciplines secondaires possibles.
- **Langues mélangées** : anglais majoritaire, français pour JFPC et thèses → embeddings multilingues obligatoires.
- **Types variés** : articles de conférence/journal, 3–4 thèses (150+ pages), un chapitre de livre, un preprint arXiv.
- **Doublon exact** : `these_CHERIF.pdf` = `these_CHERIF (1).pdf` (même MD5).
- **Doublon logique possible** : `Manuscrit_de_these.pdf` / `these_adrien_varet.pdf`.
- Noms de fichiers non informatifs (`02x04.pdf`, `HAL-deposit-…pdf`) → l'identité et le titre doivent venir du contenu.

## 5. Approches considérées

| | A. Pipeline assemblé à la main **(retenue)** | B. Framework RAG (LlamaIndex / LangChain) |
|---|---|---|
| Principe | Bibliothèques ciblées (client GROBID, sentence-transformers, LanceDB, SQLite, SDK Anthropic) reliées par notre propre code | Abstractions prêtes à l'emploi pour chaque étape |
| Pour | Chaque mécanisme (découpage, fusion, routage) est du code lisible ; composants interchangeables et comparables ; colle à l'objectif d'apprentissage | Prototype très rapide |
| Contre | Plus de code au départ | Mécanismes cachés ; on apprend le framework plutôt que l'architecture ; la double représentation fiche + chunks devient pénible hors des chemins prévus |

Écartée d'emblée : RAG entièrement managé (SaaS), contraire à l'objectif de compréhension.

**[décidé]** Approche A. On s'autorise à emprunter ponctuellement une brique isolée (ex. un découpeur de texte) si elle ne masque rien d'important.

## 6. Architecture générale

```
                         ┌──────────────── INGESTION (rag ingest) ────────────────┐
data/pdf/*.pdf ──hash──▶ │ Parser (GROBID) ─▶ Normalisation ─▶ Dédoublonnage      │
                         │        │                                   │           │
                         │        ▼                                   ▼           │
                         │  data/parsed/<id>.tei.xml          Store relationnel   │
                         │  (sortie brute conservée)          SQLite (source de   │
                         │                                    vérité)             │
                         │                                         │              │
                         │                          Chunking ◀─────┘              │
                         │                             │                          │
                         │              ┌──────────────┴─────────────┐            │
                         │              ▼                            ▼            │
                         │      Embeddings bge-m3             Index plein texte   │
                         │      → LanceDB (vecteurs)          SQLite FTS5 (BM25)  │
                         └────────────────────────────────────────────────────────┘

                         ┌──────────────── REQUÊTE (rag ask) ─────────────────────┐
question ──────────────▶ │ Agent LLM (Claude, tool use)                           │
                         │   outils : find_documents · search_passages ·          │
                         │            search_documents · get_document ·           │
                         │            read_section                                │
                         │         │                                              │
                         │         ▼                                              │
                         │ Récupération hybride : vecteurs + BM25 → fusion RRF    │
                         │   + filtres de métadonnées                             │
                         │         │                                              │
                         │         ▼                                              │
                         │ Réponse rédigée + citations [doc, section, page]       │
                         └────────────────────────────────────────────────────────┘
```

Principe structurant **[décidé]** : **deux représentations complémentaires**.
- Une **fiche structurée par document** (SQLite) pour tout ce qui est exact : auteurs, année, venue, type, liste de sections, références.
- Des **chunks indexés** (vecteurs + plein texte) pour tout ce qui relève du sens du contenu.

SQLite est la source de vérité : l'index vectoriel et l'index plein texte sont **reconstructibles** à partir de lui (`rag reindex`) sans re-parser les PDF. Les sorties brutes du parseur sont également conservées pour pouvoir re-normaliser sans relancer GROBID.

## 7. Ingestion

### 7.1 Détection et identité
- `rag ingest` parcourt `data/pdf/` (récursivement).
- Chaque fichier est identifié par le **SHA-256 de son contenu**. Un fichier déjà connu (même hash) est ignoré → règle le doublon exact sans action.
- L'ingestion est **incrémentale** et **idempotente** : seul ce qui a changé est recalculé.

| Situation | Comportement de `rag ingest` |
|---|---|
| Nouveau PDF (hash inconnu) | Parsing, chunking, ajout des vecteurs et de l'entrée FTS ; rien d'autre n'est recalculé |
| PDF supprimé du dossier | Suppression de la fiche, des chunks, des vecteurs et de l'entrée FTS ; la sortie brute du parseur (`data/parsed/`) est conservée |
| PDF remplacé (même chemin, nouveau hash) | Suppression de l'ancienne version puis ajout de la nouvelle |
| Doublon exact (hash connu) | Ignoré |

- Garde-fou **[décidé]** : si plus d'un document doit être supprimé, la liste est affichée et une confirmation est demandée (`--yes` pour passer outre).
- `rag reindex` : recalcule chunks et index depuis SQLite (changement de modèle d'embeddings ou de paramètres de chunking), sans relancer le parseur.
- `rag ingest --force` : retraite tout depuis les PDF (changement de parseur).

### 7.2 Parsing
- Interface `Parser` : `parse(pdf_path) -> ParsedDocument` (modèle normalisé, §7.3).
- Implémentation par défaut : **GROBID** (service HTTP local, `processFulltextDocument`, avec coordonnées pour retrouver les pages). Il fournit en-tête (titre, auteurs, affiliations, résumé, mots-clés), corps structuré en sections, légendes de figures/tableaux, formules repérées, bibliographie structurée.
- Implémentation secondaire prévue (jalon 5) : **Marker** (Markdown + LaTeX pour les formules), pour comparer la qualité sur le corpus.
- Si le parsing échoue ou rend un résultat vide (ex. PDF scanné), le document est marqué `parse_status = failed` avec le message d'erreur ; l'ingestion continue sur les autres fichiers.

### 7.3 Normalisation (modèle `ParsedDocument`)
Indépendant du parseur. Contient : métadonnées, auteurs (nom complet, prénom, nom, affiliation, ordre), résumé, arbre de sections (titre, niveau, numéro, texte des paragraphes avec page de début/fin), légendes figures/tableaux, références bibliographiques (titre, auteurs, année, venue, DOI si présent), langue détectée.

### 7.4 Dédoublonnage logique
Après normalisation, si un document existant a un DOI identique, ou un titre normalisé quasi identique et les mêmes auteurs, il est **signalé** comme doublon probable (pas fusionné automatiquement). `rag docs duplicates` les liste ; l'utilisateur décide (`rag docs merge` / `rag docs ignore`).

### 7.5 Type de document
Champ `doc_type` ∈ {`article`, `thesis`, `book_chapter`, `preprint`, `other`}, déduit par heuristique (nombre de pages, mots-clés « thèse », « manuscrit », « chapter », motif arXiv) et **corrigeable** via la CLI.

### 7.6 Correction manuelle des métadonnées
GROBID se trompera parfois (surtout sur les thèses et les en-têtes atypiques). Un fichier `data/overrides.toml` **[décidé]** permet de corriger titre, auteurs, année, type pour un document (clé = hash). Les surcharges sont réappliquées à chaque ré-ingestion. Toutes les **décisions manuelles** (corrections de métadonnées, types de documents, décisions sur les doublons, alias d'auteurs validés) vivent dans ce fichier, hors de la base, pour survivre à `rag ingest --force` qui reconstruit SQLite de zéro.

## 8. Modèle de données (SQLite)

Schéma indicatif — le constructeur peut l'affiner :

- `documents` : `id` (hash), `file_path`, `title`, `year`, `venue`, `doi`, `doc_type`, `language`, `abstract`, `page_count`, `parser`, `parse_status`, `ingested_at`
- `authors` : `id`, `full_name`, `normalized_name`
- `author_aliases` : `alias`, `author_id` (ex. « A. Varet » → Adrien Varet)
- `document_authors` : `document_id`, `author_id`, `position`, `affiliation`
- `sections` : `id`, `document_id`, `parent_id`, `level`, `number`, `title`, `page_start`, `page_end`, `order`
- `paragraphs` : `id`, `section_id`, `text`, `page`, `order`
- `figures_tables` : `id`, `document_id`, `kind`, `label`, `caption`, `page`
- `references` : `id`, `document_id`, `title`, `authors_raw`, `year`, `venue`, `doi`, `resolved_document_id` (si la référence pointe vers un document du corpus)
- `chunks` : `id`, `document_id`, `section_id`, `text`, `context_header`, `page_start`, `page_end`, `token_count`
- `chunks_fts` : table virtuelle FTS5 sur `chunks` (BM25)

### Normalisation des noms d'auteurs
Indispensable pour l'usage 3. `normalized_name` = minuscules, sans accents, « prénom nom » ; rapprochement des variantes (initiales vs prénom complet, ordre inversé) par règle + similarité, avec table d'alias éditable. Les rapprochements ambigus sont listés (`rag authors review`), pas fusionnés en silence.

## 9. Découpage (chunking)

**[décidé]**
- Découpage **respectant la structure** : un chunk ne traverse jamais une frontière de section. Les paragraphes sont regroupés jusqu'à une cible de ~450 tokens (max ~800) **[décidé]**. Un paragraphe plus long que le maximum est découpé sur des frontières de phrases, avec le même chevauchement d'une phrase. La détection des phrases utilise un segmenteur qui gère les abréviations scientifiques (« et al. », « Fig. 3 », « e.g. », nombres décimaux), par exemple `pysbd`, plutôt qu'un découpage naïf sur les points.
- **Chevauchement léger [décidé]** : chaque chunk reprend la **dernière phrase** du chunk précédent de la même section. Comme le découpage suit les paragraphes, un chevauchement plus large dupliquerait l'information dans le top-k et gonflerait l'index sans bénéfice attendu.
- Le compromis précision/contexte est en partie découplé : la recherche se fait sur des chunks moyens, et l'agent peut appeler `read_section` pour obtenir le contexte complet.
- Chaque chunk porte un **en-tête de contexte** concaténé avant vectorisation : `Titre du document > Chapitre > Section`. Il améliore fortement la recherche pour les passages qui ne nomment pas leur sujet.
- Le **résumé** forme un chunk dédié (marqué `kind = abstract`), utile pour l'usage 2.
- Les **légendes** de figures/tableaux forment des chunks courts dédiés.
- La **bibliographie n'est pas vectorisée** (elle polluerait la recherche par sujet) ; elle reste interrogeable via la table `references`.
- Les thèses suivent la même logique ; la hiérarchie chapitre > section > sous-section est conservée dans l'en-tête de contexte.

Les paramètres (taille, chevauchement) sont dans la configuration pour pouvoir les comparer. Comparaison prévue au jalon 5 : 256 / 512 / 1024 / 2000 tokens, avec et sans chevauchement (bge-m3 accepte jusqu'à 8192 tokens).

## 10. Indexation et recherche

### 10.1 Embeddings
- **[décidé]** Locaux. Modèle **[décidé]** : **BAAI/bge-m3** via sentence-transformers (multilingue FR/EN, 8192 tokens de contexte, tient en 8 Go de VRAM). Vecteurs denses uniquement dans un premier temps.
- Interface `Embedder` : `embed_documents(texts)`, `embed_query(text)`.
- Le nom du modèle est stocké avec l'index ; changer de modèle impose un `rag reindex` (détecté et signalé).

### 10.2 Stockage vectoriel
- **[décidé]** **LanceDB** (embarqué, fichiers dans `data/index/`, fonctionne sous Windows, supporte les filtres sur colonnes). Chaque vecteur porte `chunk_id`, `document_id`, `doc_type`, `year`, `language` pour le pré-filtrage.
- **Métrique : similarité cosinus [décidé]**. Les embeddings sont normalisés à la sortie de bge-m3 (`normalize_embeddings=True`), donc cosinus = produit scalaire. La métrique est fixée explicitement (`metric="cosine"`) car LanceDB utilise L2 par défaut.
- **Recherche exacte** (comparaison à tous les vecteurs) : suffisante et instantanée jusqu'à ~100 000 chunks. Un index approximatif (ANN, IVF-PQ) est hors périmètre.
- Interface `VectorStore` pour rester remplaçable.

### 10.3 Recherche plein texte
- **SQLite FTS5** (BM25 intégré, persistant, zéro dépendance). Indispensable pour les noms propres, acronymes, noms d'algorithmes ou de solveurs que les embeddings captent mal.

### 10.4 Recherche hybride
- Les deux recherches tournent en parallèle (top-k chacune, k ≈ 30), puis **fusion par Reciprocal Rank Fusion** (RRF, k = 60).
- Filtres de métadonnées appliqués **avant** classement quand ils sont fournis (document, auteur, années, type, langue).
- Un **reranker** (cross-encoder, ex. bge-reranker-v2-m3) est prévu comme amélioration optionnelle, activable par configuration, une fois l'évaluation en place pour mesurer son apport.

### 10.5 Recherche au niveau document (usage 2)
`search_documents(query)` : recherche hybride sur les chunks, puis **agrégation par document**.
1. Recherche hybride large : ~100 chunks candidats (configurable), pour que plusieurs documents distincts apparaissent.
2. Regroupement des chunks par `document_id`.
3. Score du document **[décidé]** = **somme des scores RRF de ses 3 meilleurs chunks** (méthode et N configurables). Alternatives écartées par défaut : *max* (un article qui mentionne le sujet une seule fois se classe aussi haut qu'un article dédié) et *somme de tous les chunks* (favorise les documents longs, en particulier les thèses).
4. Chaque document est renvoyé avec ses 1–2 meilleurs passages, qui justifient sa présence.

Le résultat est un classement par pertinence, **non exhaustif** (contrairement à `find_documents`) ; son rappel est mesuré au jalon 4.

## 11. Génération : agent à outils

**[décidé]** Pas de routeur codé en dur par intention. Le LLM reçoit la question et un jeu d'outils, et décide lesquels appeler et dans quel ordre (boucle de *tool use* de l'API Anthropic).

| Outil | Rôle | Source |
|---|---|---|
| `find_documents(author?, title?, year_from?, year_to?, venue?, doc_type?)` | Filtre exact sur métadonnées → liste de fiches | SQLite |
| `search_documents(query, filters?)` | Documents qui traitent d'un sujet, avec passages justificatifs | Hybride + agrégation |
| `search_passages(query, document_id?, filters?, k?)` | Passages les plus pertinents | Hybride |
| `get_document(document_id)` | Fiche complète : métadonnées, résumé, plan des sections | SQLite |
| `read_section(document_id, section_id)` | Texte intégral d'une section | SQLite |

Ajouter un usage = ajouter un outil (ex. plus tard : `find_citing_documents`, `compare_documents`).

Règles de génération :
- Le prompt système impose de **ne répondre qu'à partir des résultats d'outils** et de dire explicitement quand l'information n'est pas dans le corpus.
- Citations au format `[Titre court, §Section, p. N]`, chacune rattachée à un `chunk_id` réel ; la CLI vérifie que chaque citation correspond à un passage effectivement renvoyé par un outil pendant la conversation.
- Langue de la réponse = langue de la question.
- Garde-fous : nombre maximal d'appels d'outils par question (ex. 8), taille maximale de contexte renvoyé par outil.
- Modèle **[décidé]** : **`claude-haiku-5-5` par défaut** (budget limité ; ~0,003 $ par question typique estimée), `claude-sonnet-5-5` à la demande via `--model sonnet` pour les questions difficiles. Modèle par défaut configurable. Clé API via la variable d'environnement `ANTHROPIC_API_KEY`.
- **Maîtrise des coûts [décidé]** :
  - chaque appel enregistre les tokens réellement consommés (`usage` de la réponse) et le coût calculé, dans une table SQLite `llm_usage` ;
  - la CLI affiche le coût de chaque question, et `rag status` le cumul du mois ;
  - **plafond mensuel** (`llm.monthly_budget_usd` dans `config.toml`) : au-delà, `rag ask` / `rag chat` refusent avec un message explicite ; `rag eval --answers` affiche le coût estimé et demande confirmation avant de lancer ;
  - mise en cache des parties stables du prompt (consignes système, définitions d'outils) pour réduire le coût des tours successifs ;
  - le choix Haiku / Sonnet sera tranché par `rag eval --answers` une fois le jalon 4 en place.
- Seules `rag ask`, `rag chat` et `rag eval --answers` appellent l'API ; tout le reste (ingestion, embeddings, recherche, évaluation de la recherche) est local et gratuit.
- Interface `LLMClient` pour pouvoir brancher plus tard un modèle local (Ollama) et comparer.

## 12. Interface en ligne de commande

**[décidé]** CLI d'abord. Outil **[décidé]** : Typer. Commande `rag` :

| Commande | Effet |
|---|---|
| `rag ingest [--force]` | Ingestion incrémentale de `data/pdf/` |
| `rag reindex` | Reconstruit chunks + index depuis SQLite (sans re-parser) |
| `rag ask "question" [--doc ID] [--verbose] [--model haiku\|sonnet]` | Réponse de l'agent ; `--verbose` affiche les appels d'outils et passages récupérés |
| `rag chat` | Session interactive avec historique |
| `rag search "requête" [--docs] [--mode vector\|bm25\|hybrid] [--doc NOM] [-k N]` | Même recherche que les outils de l'agent (sur les chunks), **sans LLM** : outil de diagnostic du retrieval. Affiche pour chaque passage le score RRF et son rang dans chaque méthode ; `--mode` isole une méthode pour comparer ; `--docs` applique l'agrégation par document |
| `rag docs list [--type] [--author] [--failed]` | Liste des documents (id court, fichier, type, année, titre, auteurs) |
| `rag docs show DOC` | Fiche complète : métadonnées, auteurs, résumé, plan des sections, nb de chunks/références, statut de parsing |
| `rag docs report` | Contrôle qualité du parsing sur tout le corpus, anomalies signalées (0 auteur, pas d'année, 1 seule section…) |
| `rag docs set DOC [--title] [--year] [--type] [--venue] [--doi] [--authors "A; B"]` | Correction de la **fiche** (jamais du PDF) : écrite dans `data/overrides.toml`, appliquée à SQLite, puis **réindexation automatique des chunks de ce document** (le titre entre dans l'en-tête de contexte ; année et type servent de filtres). `--authors` remplace la liste entière, dans l'ordre donné |
| `rag docs unset DOC [--champ]` | Retire une correction (ou toutes) ; la valeur extraite par le parseur revient |
| `rag docs duplicates` / `merge GARDER RETIRER` / `ignore DOC1 DOC2` | Gestion des doublons probables ; décisions enregistrées dans `overrides.toml` |
| `rag authors list [--sort docs] [filtre]` | Auteurs avec nombre de documents et variantes connues |
| `rag authors show NOM` | Variantes, affiliations et liste des documents de l'auteur (usage 3 sans LLM) |
| `rag authors review` | Revue interactive des rapprochements ambigus (« A. Varet » = « Adrien Varet » ?) |
| `rag authors merge NOM1 NOM2` / `split ALIAS AUTEUR` | Fusion manuelle / annulation d'un rapprochement erroné ; décisions enregistrées dans `overrides.toml` |
| `rag eval [--answers] [--only IDS] [--type T]` | Lance le jeu d'évaluation (§13) : par défaut la recherche seule (sans LLM) ; `--answers` évalue aussi les réponses de l'agent (coût estimé affiché avant) |
| `rag eval --compare RUN1 RUN2` | Compare deux exécutions : métriques globales et questions gagnées/perdues ; avertit si le corpus diffère |
| `rag eval review` | Revue guidée des questions ouvertes après ajout de documents |
| `rag status` | Nombre de documents, échecs de parsing, état des index, modèles utilisés |

**Désigner un document** (`--doc` et commandes `rag docs …`) **[décidé]** : l'identifiant interne (SHA-256) est illisible, donc on accepte au choix le nom de fichier (avec ou sans `.pdf`), un préfixe de hash (≥ 6 caractères, comme git) ou un fragment de titre. En cas d'ambiguïté, la commande liste les correspondances et s'arrête. Avec `--doc`, tous les outils de recherche de l'agent sont restreints à ce document ; sans `--doc`, l'agent peut identifier lui-même un document cité dans la question via `find_documents`.

**`rag chat` [décidé]** : boucle interactive dans le terminal, avec mémoire de la conversation (l'historique est renvoyé à Claude à chaque tour, ce qui permet les références comme « le premier article »).
- Commandes : `/doc <nom>` (restreint le périmètre ; `/doc` seul le lève), `/verbose`, `/reset` (efface la mémoire), `/quit`, `/help`.
- Gestion de l'historique : on conserve questions, réponses et références des passages cités, mais **pas le texte intégral des résultats d'outils** des tours précédents (l'agent relance un outil s'il en a besoin). Avertissement au-delà d'un seuil de taille, avec suggestion de `/reset`.
- Pas de persistance entre deux sessions (hors périmètre initial).

`--verbose` est important pour l'objectif d'apprentissage : il rend visibles les décisions de l'agent et les passages réellement utilisés.

Le cœur est une **bibliothèque Python** ; la CLI n'en est qu'un client mince, pour qu'une UI web puisse s'y brancher plus tard.

## 13. Évaluation

Sans mesure, impossible de comparer GROBID/Marker, tailles de chunks ou reranker. **[décidé]**
- **Qualité du parsing** : `rag docs show` + un rapport listant pour chaque document titre, auteurs, année, nombre de sections et de références extraites, pour une vérification manuelle rapide sur les 28 documents.
- **Jeu de questions de référence** : `eval/questions.yaml`, 20–30 questions écrites par l'utilisateur sur ses propres articles (il connaît les réponses). Champs : `id`, `question`, `type` (`auteur` / `sujet` / `article` / autre), `expected_docs`, et facultativement `expected_section`, `expected_answer`. Mélange des trois usages, FR et EN.
- **Niveau 1 — recherche (par défaut, sans LLM)** : rappel@k et MRR au niveau document et section. Les questions `auteur` passent par `find_documents` et sont mesurées en précision/rappel, avec un objectif de 100 %.
- **Niveau 2 — réponses (`--answers`)** : outils appelés par l'agent (le bon outil pour le bon type de question), citations pointant vers les documents attendus, présence de `expected_answer` (jugement manuel ou LLM juge).
- Chaque exécution enregistre la configuration utilisée, **l'état du corpus** (liste des hashes de documents) et les scores par question dans `eval/runs/`.
- **Évolution du corpus [décidé]** :
  - `--compare` avertit si les deux exécutions n'ont pas été faites sur le même corpus (l'effet du réglage serait mélangé à celui des nouveaux documents).
  - Une question dont un document attendu a été supprimé est **exclue et signalée**, pas comptée comme un échec.
  - Les ajouts ne faussent pas le rappel mais faussent la précision des questions ouvertes (sujet, auteur). `rag eval review` montre, pour chaque question ouverte, les documents ajoutés depuis sa dernière revue que le système fait remonter ; l'utilisateur décide s'ils sont attendus, et `expected_docs` est mis à jour. Chaque question retient l'état du corpus contre lequel elle a été revue.
  - Les réponses attendues ne sont **jamais calculées automatiquement** à partir de la base (ce serait circulaire : les erreurs d'extraction passeraient pour justes).

## 14. Stack et organisation

**[décidé]**
- Python 3.12, environnement géré par **uv**.
- GROBID dans un conteneur Docker exécuté par le **Docker Engine de WSL2** (pas Docker Desktop), lancé à la demande ; l'URL du service est configurable (`grobid.url` dans `config.toml`), ce qui rend la migration vers la machine perso triviale.
  - Image **[décidé]** : la variante **CRF** (légère, ~2–3 Go de RAM, rapide sur CPU) plutôt que l'image complète à modèles deep learning (~4 Go+ de RAM et idéalement un GPU dans WSL), car WSL ne dispose que de ~7 Go partagés avec d'autres conteneurs. L'image complète pourra être comparée plus tard sur la machine perso.
  - Un script `scripts/grobid.sh` (start/stop/status) encapsule la commande `docker run`.
- Le code Python tourne côté **Windows** (accès direct au GPU pour bge-m3) et appelle GROBID par HTTP.
- Dépendances principales : `grobid-client-python` (ou requêtes HTTP directes), `lxml` (lecture TEI), `sentence-transformers`, `torch` (CUDA), `lancedb`, `anthropic`, `typer`, `rich`, `pydantic`, `pymupdf` (comptage de pages, extraction de secours).
- Configuration : `config.toml` à la racine (chemins, modèles, paramètres de chunking et de recherche) ; secrets uniquement par variables d'environnement.

```
RAG-Publications/
├── config.toml
├── pyproject.toml
├── data/                  # hors gestion de version
│   ├── pdf/               # PDF sources (déposés par l'utilisateur)
│   ├── parsed/            # sorties brutes du parseur
│   ├── index/             # LanceDB
│   ├── rag.sqlite
│   └── overrides.toml
├── eval/
│   ├── questions.yaml
│   └── runs/
├── src/rag_publications/
│   ├── ingest/            # scan, hash, orchestration
│   ├── parsing/           # Parser (interface), grobid.py, marker.py
│   ├── store/             # schéma SQLite, accès
│   ├── chunking/
│   ├── index/             # Embedder, VectorStore, FTS, hybride
│   ├── agent/             # outils, boucle LLM, citations
│   ├── eval/
│   └── cli.py
└── tests/
```

## 15. Jalons

1. **Ingestion & métadonnées** : GROBID opérationnel, `rag ingest`, SQLite peuplé, `rag docs`/`rag authors`. *Usage 3 fonctionnel sans LLM.*
2. **Chunking & recherche** : chunks, embeddings bge-m3, LanceDB, FTS5, fusion RRF, `rag search`. *Usage 2 fonctionnel sans LLM.*
3. **Agent** : outils, boucle Claude, citations vérifiées, `rag ask` / `rag chat`. *Les trois usages en langage naturel.*
4. **Évaluation** : jeu de questions, métriques, historique des exécutions.
5. **Comparaisons** : parseur Marker, reranker, variantes de chunking, mesurées via le jalon 4.

## 16. Laissé au constructeur

- Le détail du schéma SQLite et des index.
- Les heuristiques exactes de détection du type de document et de rapprochement des auteurs, dans le cadre du §8.
- La formulation des prompts système et des descriptions d'outils.
- La stratégie de tests (tests unitaires sur normalisation, chunking, fusion RRF ; quelques PDF du corpus comme fixtures d'intégration).
- Le format exact d'affichage CLI.
