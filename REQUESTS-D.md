# Requests from D (UI) — for Saif · v1.7 (00:30)

The UI calls the functions announced by 7nech through `getattr` (`service`, `checks` or `export`, first one found):
until they are merged, the screens still work (see below). **Nothing blocks the demo**, but 2 requests to A matter.

## For A (Saif) — please, before the demo
1. **Audit race → 500 on document previews** (seen in the recette). `app/core/audit.py:log_event` gives the same
   `events.seq` to two requests that log at the same time. Opening two previews at once (two `document.viewed`
   events) → `sqlite3.IntegrityError: UNIQUE constraint failed: events.seq` → « Internal Server Error » in the frame.
   Exact change: compute `seq`/`prev_hash` and insert inside one `BEGIN IMMEDIATE` transaction (or a
   `threading.Lock` around read-last + insert, with one retry on `IntegrityError`). UI mitigation already in my zip:
   `mizan.js` loads the previews one after the other (`data-src`), `<noscript>` twins without JS.
2. **`.env`: set `MIZAN_SECRET_KEY`** on the demo laptop. Without it every restart logs everybody out (the key is
   random per start). « Redémarrer l'app → tout est encore là » is true for the data, but the jury would see the login.
3. After merging, `mizan.js?v=17` / `mizan.css?v=17` (in `base.html`) make browsers reload the new files: no hard refresh.

## For B (7nech) — what the UI expects (signatures from team/NEXT-7nech-B.md)
1. `compare_versions(db, case, doc_a_id, doc_b_id) -> [{field, a, b, changed}]` — I pass **ids**. Amounts as int
   millimes are formatted by the UI; strings are shown as is. Until it exists (or if it raises), the UI compares the
   fields read on each version itself (display only).
2. `confirm_version(db, user, case, keep_doc_id, reason)` — called by `POST /cabinet/cases/{id}/documents/{doc}/confirm-version`
   (csrf, `load_case_for`, accountant, reason ≥ 3 chars, 404 for another case's doc). Raise `HTTPException` 400/403/409
   for errors (409 shown as « périmée »). **Do not start the analysis job inside the function**: the route does it
   (`mark_analyzing` if you did not, then `background.add_task(run_analysis_job, …)`). Please write the old version's
   `status_reason` as « Remplacée par décision du cabinet : <motif> » — the UI shows « remplacée par décision du
   cabinet » only when that reason contains « cabinet » (otherwise « remplacée par une version plus récente »).
   The confirm form appears when both versions are `active` (pair found by `replaces_id`, `rectifies_invoice`, or
   « A-103-R » next to « A-103 » from the same supplier).
3. Reject: the UI route restarts the analysis after a reject (not for an `export` proposal, not for a `done` case).
   If `decide()` already marks the case `analyzing`, the route only adds the job — **don't start a thread yourself**.
4. `verify_export(db, case, export_id) -> {lines, totals: {total_payable: int}, ok, problems: [str]}` — called by
   `GET /cabinet/cases/{id}/exports/{e}/verify`. Until it exists the UI re-reads the CSV itself (count of lines,
   sum of `net_a_payer` vs `checks.totals`).
5. Seen: the queue reason says « reçu le 05/12 22:05 » at 23:05 — `priority_reason` is in UTC; Monastir is UTC+1.
6. Flaky test (not mine): `tests/dossiers/test_workflow.py::test_client_reply_after_reminder_is_shown_in_the_queue`
   failed once in the full run (message and upload in the same second), passed when re-run alone.

## For C (Bilel)
- Name of the trace step where the agent reads the rejection reason: not in REQUESTS-C.md yet. The UI already shows
  « ↩ Motif du refus pris en compte » for `motif_refus`, `refus_expert`, `refus_precedent`, `last_rejection`,
  `prise_en_compte_refus`, **or** any observation containing « proposition précédente » / « motif du refus ».
  Please use one of these names (I suggest `motif_refus`).
- Your 5b suggestions are in: « Complété par les règles du cabinet » when the run has `complete_par_regle` and the
  status reason does not contain « injoignable »; a `review` line with no document shows its own reason (no more
  « elle sera demandée dans la relance »). `attente_cabinet` and `cout_modele` are translated.
- Highlights still read your words (`outil_refuse`, « Refusé… », « rejeté(e) », `check_journal` « N écart(s) »), and the
  live trace still starts at the last `read_documents`.

---

## Démo — 4 min 30 (Soussia au clavier)

**Avant de monter (8h30)**
- Laptop de Saif, branché, Wi-Fi hotspot, Ollama de Bilel joignable (`/cabinet/sent-data` répond, aucune erreur).
- **Deux fenêtres côte à côte** : Chrome normal = **expert** (gauche, grand écran) ; Chrome **InPrivate/Incognito** =
  **sami** (client, droite). Deux fenêtres = deux sessions : sinon se connecter en client déconnecte l'expert.
- Les deux comptes **déjà connectés** (jamais de mot de passe devant le jury). Base neuve : `python -m app.seed_demo --reset`.
- Mode projecteur **A+** activé dans les deux fenêtres. Zoom Chrome 100 %.
- Dossier `demo\` ouvert dans l'Explorateur (glisser-déposer plus rapide que « Parcourir »).

| t | Qui | Clic / action | Fichiers | Ce que le jury voit |
|---|---|---|---|---|
| 0:00 | sami | Portail → « Votre demande » : *Choufli novembre, chnouma les factures elli ne9sin ?* → glisser les 4 fichiers → **Envoyer au cabinet** | `01-depart\releve_bancaire_novembre.csv`, `Facture_A-101_Atlas.pdf`, `Facture_A-103_Cap.pdf`, `journal_achats_novembre.xlsx` | Stepper « Reçu » |
| 0:15 | expert | **File des dossiers** → ligne 1 → **Ouvrir** | — | Trace en direct (≈ 22 s) |
| 0:40 | expert | Montrer **1 sur 3** · 1 manquante · 1 écart · **1 écart du journal**. Clic ligne CAP → preuve : **500 + 95 = 595 ≠ 695** en rouge, citation p.1. Clic cellule Journal **696,000** → « Achats novembre · cellule D4 » | — | Preuve à droite |
| 1:05 | expert | Panneau proposition : destinataire fixé par le système → **Approuver et envoyer** | — | Flash vert ✓ |
| 1:15 | sami | Boîte « Messages du cabinet » : la relance est arrivée → ajouter la photo | `02-reponse\Photo_facture_Sahel.jpg` | Stepper « En attente de pièces » → « Reçu » |
| 1:35 | expert | Bloc **« Saisir les champs de la photo »** (photo à gauche) : Papier Sahel Démo · A-102 · 10/11/2026 · 200,000 · 19 · 38,000 · 238,000 · 1,000 · **239,000** · motif « lu sur la photo » → **Enregistrer et relancer** | — | Analyse relancée seule → **2/3** |
| 2:05 | sami | Ajouter le PDF et le rectificatif | `02-reponse\Facture_A-102_Sahel.pdf`, `Facture_A-103-R_Cap_rectificative.pdf` | — |
| 2:30 | expert | **3 sur 3** mais **1 écart du journal ouvert** (compteur séparé, rouge). Bloc « Deux versions de la même facture » : côte à côte, différences surlignées (TTC 695→595, net 696→596). **Si `confirm_version` de 7nech est fusionné** : la ligne est « à vérifier — rectificatif à confirmer » → motif « Rectificatif du fournisseur » → **Confirmer A-103-R comme version retenue** (+20 s d'analyse), puis 3/3. Trace : « ▦ Écart du journal encore ouvert à 3/3 ». Ancienne proposition **périmée** barrée + « Pourquoi ». Nouvelle relance « Journal des achats à corriger » → **Approuver** | — | |
| 3:15 | sami | Ajouter le journal v2 | `02-reponse\journal_achats_novembre_v2.xlsx` | — |
| 3:40 | expert | **3/3 · 0 écart journal** → synthèse **2 026,000 TND** → « Ce qui a changé » → **Approuver** | — | Statut **Terminé** |
| 4:05 | expert | **Journal d'audit** (chaîne intègre ✓) puis **Données envoyées à l'IA** (montants masqués) | — | Fin 4:30 |

**Plan B (analyse > 40 s, ou modèle injoignable)**
- Ne pas recliquer. Parler sur la trace en direct qui défile : chaque ligne = un outil, le statut est décidé par le
  code (« Rapprochement… statut décidé par le code »), un ⛔ « Le code a refusé » = garde-fou visible.
- Si le bandeau rouge **« IA indisponible »** apparaît : c'est un état prévu, le dire. « Les règles du cabinet ont
  lu et calculé ; aucune proposition rédigée ; rien ne part sans moi. » Puis **Relancer l'analyse** une fois.
- Si toujours bloqué : expert → **Préparer l'export comptable** → **Approuver l'export** (CSV + Excel) pour finir
  sur une décision humaine, et montrer le journal d'audit.
- Décision refusée avec « Le dossier a changé » : normal (une pièce est arrivée) → **Recharger** → décider.

**3 phrases par analyse (≈ 25 s)**
1. « L'agent choisit l'outil ; le code décide le statut : un montant n'est jamais l'avis de l'IA. »
2. « Chaque chiffre affiché a sa preuve : une citation dans le PDF, ou une feuille et une cellule dans l'Excel. »
3. « Rien ne part chez le client sans mon clic, et si le dossier change, l'ancien brouillon est périmé. »

---

## Recette — cahier §10, jouée dans Chrome le 05/12 vers 23:00 (Soussia / Claude)
Base neuve `data-recette` (`seed_demo --reset`, mot de passe de test local), app sur 127.0.0.1:8000, routes réelles.
Expert : Chrome (Claude in Chrome). Client Sami : 2ᵉ « fenêtre » = session HTTP séparée (script), parce que Claude ne
peut ni ouvrir une fenêtre InPrivate ni prendre les fichiers de `demo/` dans Chrome.
**Sans modèle (mode règles) l'agent ne rédige aucune proposition** (« IA indisponible … aucune proposition rédigée ») :
refuser / approuver est donc impossible sans modèle. J'ai vérifié ce mode, puis joué la recette avec la **vraie boucle
d'agent pilotée par le faux modèle de Bilel** (`tests/agent/fakes.py`, sans réseau). À rejouer avec qwen3 chez Saif.

| # | Étape | Résultat | Note |
|---|---|---|---|
| 0 | Mode règles (modèle injoignable) | OK | 1/3, journal 1 écart, bandeau « IA indisponible », aucune proposition, en ~5 s |
| 1 | Dépôt : relevé + A-101 + A-103 + journal v1 | OK | 1/3 · 1 manquant · 1 écart · journal 1 écart ouvert · relance en attente |
| 2 | Refuser sans motif | OK | bloqué par le navigateur ; côté serveur « Indiquez le motif du refus (obligatoire) » |
| 3 | Refuser avec motif | OK | « Refusée — aucun envoi au client. Nouvelle proposition en préparation » ; analyse relancée |
| 4 | Boîte client vide | OK | 0 message |
| 5 | Nouvelle proposition seule | OK | 1 seule en attente + « Motif du refus : « … » » + historique avec le motif |
| 6 | Approuver deux fois (2 envois simultanés) | OK | « Message envoyé au client » ; **1 seul message** chez le client |
| 7 | Photo A-102 | OK | « Saisir les champs de la photo » (photo non lue, rien n'est deviné) |
| 8 | Saisie des 9 champs + motif | OK | « 9 champ(s) enregistré(s) » + « Analyse relancée » → **2/3** |
| 9 | PDF A-102 | OK | photo = doublon compté une fois, **reste 2/3** |
| 10 | Rectificatif A-103-R | OK | **3/3 + journal toujours ouvert** ; comparaison côte à côte (n°, date, TTC 695→595, net 696→596 surlignés ; HT, TVA, timbre « inchangé ») + 2 aperçus PDF |
| 11 | **Confirmer la version** | **KO (attend B)** | v1.7 retient A-103-R automatiquement : pas d'état « à confirmer ». Bouton, route, motif et relance testés en pytest avec un `confirm_version` simulé |
| 12 | Corriger le journal D4 → 596,000 + motif | OK | « corrigée » + « Analyse relancée » → 3/3, **0 écart journal**, original barré |
| 13 | Synthèse | OK | réponse finale proposée → approuvée → client : 2 messages, dossier « Terminé » |
| 14 | Export | OK | préparé → approuvé → CSV + Excel |
| 15 | **Vérifier l'export** | OK | « Export vérifié : 3 ligne(s) relue(s) · total payé 2 026,000 TND » (relecture UI du CSV en attendant `verify_export`) |
| 16 | Redémarrer l'app | OK | 3/3, 0 écart journal, totaux 2 026,000, 2 messages, historique + motif, export re-vérifié. ⚠ déconnexion si `MIZAN_SECRET_KEY` absent (demande A2) |

### Corrigé côté UI pendant la recette
- Aperçu de l'ancienne version = « Internal Server Error » (course sur l'audit, demande A1) → aperçus chargés un par un.
- « Ce qui a changé » montrait une ligne seulement déplacée en − puis + → comparaison par lignes (« Même texte… »).
- Pendant une analyse, le titre tombait à « 0 paiement justifié sur 3 » → « … » tant que la révision n'a aucun rapprochement.
- Heures de la trace et des messages client en UTC (22:05 au lieu de 23:05) → heure locale.
- La légende disait « remplacée par décision du cabinet » pour un remplacement automatique → seulement si le motif B le dit.
- Résultat de « Vérifier l'export » invisible (page ancrée sur l'export) → affiché aussi sous la ligne de l'export.
- `mizan.js` ancien gardé en cache par Chrome → `?v=17` sur le CSS et le JS.

### Couvert par pytest (pas rejoué à la main)
Portail client Leila en arabe (RTL) et Sami en anglais : dépôt, progression, message reçu · erreurs de dépôt lisibles
(fichier trop gros, `.exe` renommé `.pdf`, fichier vide, aussi traduites) · page « Données envoyées à l'IA » avec les
accents (toujours échappée) · F9 : A-103 addition, débit vs net à payer, journal D4 (calcul Journal ≠ Débit · Net à
payer), photo saisie (lien « Voir la preuve et le calcul »).
