# Mizan Dossier · ميزان

**Agent IA de rapprochement pour cabinet comptable tunisien** — INSIGHT 2.0, ESPRIM Monastir, 5–6 décembre 2026.

> « Trois paiements fournisseurs, deux factures. Combien peut-on justifier aujourd'hui ? »
> En apparence deux. En réalité **un seul**.

Un collaborateur de cabinet reçoit un relevé bancaire, un journal d'achats Excel et des factures éparpillées entre
PDF et photos. Pour chaque paiement fournisseur, **Mizan retrouve le justificatif, compare les trois sources
(banque · journal · facture), explique les écarts et prépare la relance**. Le client répond dans le même dossier,
l'agent reprend l'analyse. L'expert-comptable ouvre la preuve, corrige un champ, refuse ou approuve chaque action
sensible.

**L'IA lit et rédige · le code vérifie · le comptable décide.**

---

## Sommaire
1. [Ce que montre la démo](#1-ce-que-montre-la-démo)
2. [Démarrage rapide](#2-démarrage-rapide)
3. [Parcours de démonstration](#3-parcours-de-démonstration)
4. [Architecture](#4-architecture)
5. [Services IA et données transmises](#5-services-ia-et-données-transmises)
6. [Où le comptable valide](#6-où-le-comptable-valide)
7. [Règles métier vérifiées par le code](#7-règles-métier-vérifiées-par-le-code)
8. [Sécurité et confidentialité](#8-sécurité-et-confidentialité)
9. [Tests](#9-tests)
10. [Structure du dépôt](#10-structure-du-dépôt)
11. [Limites assumées](#11-limites-assumées)
12. [Équipe](#12-équipe)

---

## 1. Ce que montre la démo

| Débit bancaire (novembre 2026) | Journal Excel | Facture | Résultat Mizan |
|---|---:|---|---|
| 06/11 · `VIR ATLAS ATEL` · 1 191,000 | 1 191,000 | A-101 : HT 1 000,000 + TVA 190,000 + timbre 1,000 | ✓ **Justifié** |
| 13/11 · `PRLV SAHEL PAP` · 239,000 | 239,000 | aucune | ∅ **Pièce manquante** → relance citant date, libellé et montant |
| 23/11 · `VIR CAP SERVICES` · 596,000 | **696,000** | A-103 : 500,000 + 95,000 = **595,000 ≠ 695,000** imprimé | ≠ **Écart de 100,000** (facture et journal) |
| 30/11 · `FRAIS TENUE DE COMPTE` · 15,000 | — | — | ⊘ Hors périmètre (frais bancaires) |

**Départ : 1 paiement justifié sur 3.** Le client répond (photo de A-102, puis le même A-102 en PDF → doublon non
compté, rectificative A-103-R, journal v2) → **3 sur 3**, puis synthèse approuvée et export :

| HT | TVA | TTC hors timbre | Timbres | **Payé** |
|---:|---:|---:|---:|---:|
| 1 700,000 | 323,000 | 2 023,000 | 3,000 | **2 026,000 TND** |

Le jury peut changer une entrée (déposer une autre pièce, corriger un champ) et voir le résultat changer.

## 2. Démarrage rapide

Prérequis : **Python 3.12 (64 bits)**. Modèle IA : **Ollama** avec `qwen3:8b` (local), ou une API compatible
OpenAI, ou l'API Claude (voir `.env.example`). Sans modèle joignable, l'application reste utilisable : le dossier
passe en revue manuelle, rien n'est perdu.

**Windows (PowerShell)**
```powershell
py -3.12 -m venv .venv ; .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
copy .env.example .env            # puis renseigner MIZAN_SECRET_KEY (voir ci-dessous)
python -m app.seed_demo           # crée les comptes fictifs (idempotent)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Linux / macOS**
```bash
python3.12 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m app.seed_demo
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Ouvrir **http://127.0.0.1:8000**. Comptes fictifs : `sami` et `leila` (clients), `expert` (expert-comptable).
Les mots de passe sont générés au premier lancement dans `data/demo_credentials.txt` (non versionné), sauf si
`MIZAN_DEMO_PASSWORD` est défini dans `.env`.

Modèle local (optionnel) : `winget install Ollama.Ollama` puis `ollama pull qwen3:8b`. Vérifier l'accès :
`python scripts/check_llm.py`. Relancer sans effacer la base : il suffit de relancer `uvicorn` (les données sont
dans `data/`).

| Variable `.env` | Rôle |
|---|---|
| `MIZAN_SECRET_KEY` | Clé de signature des sessions — `python -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `MIZAN_LLM_PROVIDER` | `ollama` (défaut), `openai_compat` ou `anthropic` |
| `MIZAN_LLM_BASE_URL`, `MIZAN_MODEL` | Adresse et modèle (défaut `http://127.0.0.1:11434/v1`, `qwen3:8b`) |
| `MIZAN_LLM_API_KEY`, `ANTHROPIC_API_KEY` | Uniquement pour un fournisseur distant — jamais dans Git |
| `MIZAN_VISION_MODEL` | Modèle vision optionnel pour les photos |
| `MIZAN_LOCAL_OCR` | `1` = OCR local des photos (RapidOCR, hors ligne) ; `0` = le cabinet saisit les valeurs |
| `MIZAN_AGENT_TIMEOUT_S`, `MIZAN_AGENT_MAX_STEPS` | Délai maximal (180 s) et budget de pas de l'agent (12) |
| `MIZAN_DEMO_PASSWORD` | Mot de passe commun optionnel pour les comptes de démo |

## 3. Parcours de démonstration

Les fichiers sont dans [`demo/`](demo/) (100 % fictifs, régénérables avec `python scripts/make_demo_files.py`).

1. **Client `sami`** → *Nouvelle demande* : « Choufli novembre, chnouma les factures elli ne9sin ? » + les fichiers
   de `demo/01-depart/` (relevé CSV, journal XLSX, factures A-101 et A-103).
2. **Expert** → *File des dossiers* → ouvrir le dossier : **1 paiement justifié sur 3**. Cliquer une ligne : la
   preuve s'affiche juste en dessous (valeurs lues avec citation page par page, calculs, PDF original).
3. **Proposition de l'agent** : une seule relance groupée (pièce de 239,000 + écart de 100,000). *Refuser* (motif
   obligatoire) → la boîte du client reste vide. *Approuver et envoyer* (même en double clic) → **un** message.
4. **Client** : le message apparaît dans *Messages du cabinet*. Il dépose `demo/02-reponse/Photo_facture_Sahel.jpg`
   → 2/3 après revue ; puis `Facture_A-102_Sahel.pdf` → **doublon**, le compteur reste à 2.
5. `Facture_A-103-R_Cap_rectificative.pdf` → version à confirmer par l'expert → **3/3 côté banque**, mais l'écart
   du **journal reste ouvert** (696,000 ≠ 596,000).
6. `journal_achats_novembre_v2.xlsx` (ou correction documentée dans la vue cabinet, original conservé) → synthèse
   proposée → approuvée → **export CSV/XLSX** autorisé séparément, vérifiable par réimport.

Essais isolés dans `demo/tests/` : photo illisible, PDF contenant une instruction adressée à l'IA, fichier vide,
faux PDF, mauvais mois, TVA 13 %, taux hors périmètre, ligne Excel dupliquée, candidats ambigus.
Lot de 25 lignes pour la mesure de temps : `demo/batch/`.

Écrans : portail client (mobile), file du cabinet (tri par échéance), revue comptable, décision, historique de
l'agent, journal d'audit, **Données envoyées à l'IA** (`/cabinet/sent-data`), **Sécurité** (`/cabinet/security`).
Interface en **français, arabe (RTL) et anglais**, mode **A+ texte agrandi** pour le vidéoprojecteur.

## 4. Architecture

```
 Navigateur (client / comptable)
        │  HTTP 127.0.0.1:8000 · cookie de session signé (HttpOnly, SameSite=Lax) · CSRF · CSP 'self'
        v
 FastAPI — un seul processus, une seule origine
   app/core      config, authentification, sessions, droits, stockage privé, journal d'audit chaîné
   app/dossiers  contrôles déterministes, rapprochement, versions, propositions, décisions, export
   app/agent     lecture PDF/photo/tableur, masquage, boucle IA à outils fermés
   app/ui        pages Jinja (FR/AR/EN), revue côte à côte, dépôt des pièces
        │
        ├── SQLite (data/mizan.sqlite3) — dossiers, champs extraits avec source, décisions, événements
        ├── Fichiers privés (data/uploads/<id aléatoire>) — jamais servis directement, aperçu contrôlé par les droits
        └── Modèle IA — Ollama local (qwen3:8b) par défaut ; option API compatible OpenAI ou API Claude
```

Pile : Python 3.12, FastAPI, SQLAlchemy, SQLite, Jinja2, CSS et JavaScript léger (aucun script inline),
PyMuPDF (PDF), openpyxl (Excel), RapidOCR (photos, hors ligne), RapidFuzz (rapprochement de noms).
Montants stockés en **millimes entiers** ; affichage TND à trois décimales.

Flux : le navigateur envoie la pièce → le serveur valide le type réel, attribue un ID, conserve l'original →
l'adaptateur extrait pages, cellules ou image → l'agent propose champs et correspondances avec leurs sources →
le moteur métier calcule et persiste les contrôles → la vue cabinet réunit pièces et proposition → seul le service
de décision écrit dans la boîte du client ou libère un export. Toute nouvelle pièce crée une nouvelle révision et
relance l'analyse. Détails : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), contrat d'API :
[docs/CONTRACT.md](docs/CONTRACT.md).

## 5. Services IA et données transmises

**Ce que fait le modèle** : il interprète la demande libre (y compris en arabizi), choisit le prochain outil à
partir des résultats obtenus, rapproche les libellés abrégés des noms de fournisseurs et rédige l'introduction
des relances et synthèses. **Ce qu'il ne fait pas** : calculer, décider d'un statut ou envoyer quoi que ce soit.

Outils exposés au modèle (lecture et proposition uniquement, schémas fermés, IDs limités au dossier) :
`understand_request`, `list_bank_lines`, `list_documents`, `extract_invoice`, `find_candidates`, `link`,
`get_alerts`, `propose_reminder`, `propose_summary`, `propose_clarification`. Le code décide quelles propositions
sont permises ; le texte des pièces est traité comme donnée (une instruction cachée dans une facture est
signalée et ignorée). Budget : 12 appels du modèle, 180 s ; en cas de panne, les résultats intermédiaires sont
gardés et le dossier passe en revue manuelle ; aucun résultat tardif n'est publié sur une révision remplacée.

| | Pour la démo |
|---|---|
| **Fournisseur** | Ollama, modèle `qwen3:8b`, exécuté sur un laptop de l'équipe, joint par un réseau privé (port ouvert à une seule IP). Aucun appel vers Internet. |
| **Données transmises** | Texte utile des factures **fictives**, libellés bancaires nettoyés, noms commerciaux fictifs (nécessaires au rapprochement). |
| **Masqué avant l'envoi** | Matricule fiscal, RIB/IBAN, téléphone, adresse → remplacés par des jetons (`[MF_1]`, `[RIB_1]`…), traités localement. |
| **Pourquoi** | Comprendre la demande, choisir l'outil suivant, rapprocher des libellés, rédiger des phrases d'introduction. |
| **Où le vérifier** | Écran **Données envoyées à l'IA** : le contenu exact de chaque appel (hors clé). |

Le même code accepte une API compatible OpenAI ou l'API Claude en changeant le `.env` (`app/agent/llm.py`).

## 6. Où le comptable valide

**Cabinet → dossier → *Proposition de l'agent — à valider*.** L'expert voit le destinataire, la révision du
dossier, ce qui a changé depuis la proposition précédente, l'objet et le message (modifiable). Il clique
*Approuver et envoyer* ou *Refuser* (motif obligatoire, refus sans effet externe).

Le serveur vérifie, dans une seule transaction : rôle, dossier, **révision**, destinataire et **empreinte du
contenu**. Un double clic, un nouvel essai ou deux sessions concurrentes produisent **au plus un effet**. Si une
pièce arrive entre-temps, l'ancienne proposition est **périmée** (409) et l'écran explique pourquoi. L'export a sa
propre autorisation. Toute signature ou transmission fiscale reste du ressort de l'expert.

## 7. Règles métier vérifiées par le code

- Montants en millimes ; texte décimal analysé avant conversion ; format ambigu rejeté.
- Cohérence HT + TVA = TTC, taux 19 / 13 / 7 %, timbre fiscal imprimé, distinction TTC hors timbre / net à payer.
- Comparaison net à payer ↔ débit bancaire ↔ journal Excel ; « paiement justifié » et « journal cohérent » comptés
  séparément.
- Même fichier : empreinte SHA-256, renvoi tracé sans double comptage. Même facture en photo puis PDF : doublon
  proposé. Même référence au contenu divergent : version à comparer, rectificatif soumis à décision.
- Salaires, mouvements internes, frais bancaires : hors périmètre. Règlements groupés, devises, fournisseurs
  ambigus, taux multiples : revue humaine. Photo illisible : valeur inconnue et demande de copie lisible.
- Matricule fiscal : contrôle de format uniquement (ne prouve pas l'existence du fournisseur).

## 8. Sécurité et confidentialité

| Risque | Contrôle |
|---|---|
| Un client lit le dossier d'un autre | Accès vérifié sur chaque route, aperçus et téléchargements compris ; 404 identique |
| L'IA envoie seule | Aucun outil d'envoi ; seul `decide()` par un comptable écrit un message ou un export |
| Double clic / concurrence | Compare-and-set + contrainte d'unicité de l'effet |
| Contenu périmé approuvé | Proposition liée à la révision et à l'empreinte du texte |
| Injection dans une pièce | Texte = donnée ; outils fermés validés côté serveur ; validation humaine |
| Fichier malveillant | Type réel (octets magiques), limites taille/pages/pixels, nom aléatoire hors du répertoire statique |
| CSRF / XSS | Jeton CSRF sur toute mutation, échappement Jinja, CSP stricte sans script inline |
| Mots de passe | PBKDF2-SHA256 + sel, limitation des tentatives, mots de passe de démo hors Git |
| Journal altéré | Événements chaînés par hachage, bouton *Vérifier*, simulation d'altération sur une copie |
| Injection de formule dans l'export | Préfixe `'` devant `= + - @` |
| Fuite de secrets | `.env` ignoré par Git, `.env.example` vide, aucun texte de pièce dans les journaux |

## 9. Tests

```bash
python -m pytest -q
```
Au moment de la remise : **253 tests passent** (sécurité, isolation des clients, décision unique, proposition
périmée, doublons, rectificatifs, journal corrigé, totaux, export réimporté, langues, interface).

Mesure d'impact (temps manuel vs assisté sur `demo/batch/`, n = 1) : protocole dans
[pitch/mesure.md](pitch/mesure.md) — durées à compléter le jour de la présentation. Aucun gain n'est annoncé sans
mesure.

## 10. Structure du dépôt

```
app/            code de l'application (core, dossiers, agent, ui) — point d'entrée app/main.py
tests/          tests par module (core, dossiers, agent, ui)
demo/           pièces fictives : 01-depart, 02-reponse, tests isolés, lot de 25 lignes
docs/           architecture, contrat d'API, design
pitch/          script, recette, fiche de vérité, mesure, captures
scripts/        génération des pièces de démo, test d'accès au modèle, outils d'équipe
team/           répartition du travail de la nuit
.env.example    variables à copier dans .env (aucun secret)
```

## 11. Limites assumées

- Démo locale en HTTP sur 127.0.0.1 et un réseau privé ; un pilote demande HTTPS/VPN et un hébergement validé avec
  le cabinet (loi organique 2004-63, INPDP).
- Ollama n'a pas d'authentification : accès restreint par pare-feu à une seule IP.
- Le journal chaîné peut être entièrement recalculé par un administrateur de la base ; un pilote ancrerait le
  dernier hachage à l'extérieur.
- OCR de photo incertain sur un chiffre critique → champ indéterminé, saisie par le cabinet.
- Données 100 % fictives (entreprises « Démo », matricules en 999xxxx).

## 12. Équipe

| Rôle | Membre |
|---|---|
| A — intégration, sécurité, fusion | Saif |
| B — règles métier, persistance, décisions | 7nech |
| C — agent IA et lecture des pièces | Bilel |
| D — produit et interface | Soussia |
| E — métier, recette, mesure et pitch | Ilyes |
