# Requests from D (UI) — for Saif · v1.9 (01:45)

`python -m pytest -q` on v1.9 + my zip: **234 passed** (232 + my 2 new tests). **Nothing blocks the demo.**

## For A (Saif)
- Projector check (150 % zoom = 1024 px wide): the bank table was cut (its own scroll bar, Document/Result columns hidden). The review now switches to one column under 1300 px (`mizan.css`), and `base.html` loads `?v=19`. No horizontal scroll left on the queue, review, audit or « Données envoyées à l'IA » pages.
- If you accept 7nech's client export, the security page row « Exporter les données » → Client « ✓ son dossier,
  après approbation » (your page, not mine).

## For B (7nech) — one function name, please
1. **Client export link** (decision « OUI »): the client page shows « ⇩ Export comptable » with CSV · Excel links to
   your `GET /api/cases/{id}/exports/{e}` **only if** `service.client_exports(db, user, case) -> list[Export]` exists
   and returns something. Return exactly the exports the client may download (approved, own case, current revision)
   — the same rule as your route, so the link never leads to a 404. Until this function is merged: no link (test
   `tests/ui/test_pages.py::test_client_export_link_only_when_b_allows_it`).
2. **« photo à saisir par le cabinet »** (`waiting_validation` without proposal): the review now shows at the top
   « ✋ En attente de la décision du cabinet — <your status_reason> · Rien n'est demandé au client » + a button
   « ✎ Saisir les champs de la photo — <file> ↓ » to the 9-field form; the proposal block says « Aucune proposition :
   rien n'est demandé au client. La suite dépend du cabinet : <reason> » instead of an empty block. The form appears
   even if the photo has no extracted field at all (the case reason is enough). Test:
   `test_photo_to_type_in_without_proposal_shows_reason_and_form`.
3. Strict `export_allowed`: my `test_approved_export_offers_csv_and_excel` now approves the summary first (stage 2),
   so it passes with the strict rule and the old one.

## For C (Bilel)
- `refus_precedent` → « ↩ Motif du refus pris en compte » (unchanged since v1.8).

---

## Démo — 4 min 30 (Soussia au clavier)

**Avant de monter (8h30)**
- Laptop de Saif, branché, Wi-Fi hotspot, Ollama de Bilel joignable (`/cabinet/sent-data` répond, aucune erreur).
- **Deux fenêtres côte à côte** : Chrome normal = **expert** (gauche, grand écran) ; Chrome **InPrivate/Incognito** =
  **sami** (client, droite). Deux fenêtres = deux sessions : sinon se connecter en client déconnecte l'expert.
- Les deux comptes **déjà connectés** (jamais de mot de passe devant le jury). Base neuve : `python -m app.seed_demo --reset`.
- Zoom Chrome **150 %** (projecteur) ; la revue passe sur une colonne, sans barre de défilement horizontale. Ne pas activer A+ en plus.
- Dossier `demo\` ouvert dans l'Explorateur (glisser-déposer plus rapide que « Parcourir »).

Chaque analyse dure ≈ 20 s avec qwen3 : on parle pendant (3 phrases en bas). 6 analyses au total.

| t | Qui | Clic / action | Fichiers | Ce que le jury voit |
|---|---|---|---|---|
| 0:00 | sami | « Votre demande » : *Choufli novembre, chnouma les factures elli ne9sin ?* → glisser les 4 fichiers → **Envoyer au cabinet** | `01-depart\releve_bancaire_novembre.csv`, `Facture_A-101_Atlas.pdf`, `Facture_A-103_Cap.pdf`, `journal_achats_novembre.xlsx` | Stepper « Reçu » |
| 0:10 | expert | **File des dossiers** → **Ouvrir** | — | Trace en direct (analyse 1) |
| 0:35 | expert | **1 sur 3** · 1 manquante · 1 écart · **1 écart du journal**. Ligne CAP → la preuve montre d'abord le journal D4 ; **faire défiler la preuve** jusqu'au calcul de la facture **500 + 95 = 595 ≠ 695** en rouge, citation p.1 | — | Preuve (sous le tableau à 150 %) |
| 0:55 | expert | Relance → **Approuver et envoyer** | — | Flash ✓ |
| 1:00 | sami | La relance est arrivée → ajouter la photo | `02-reponse\Photo_facture_Sahel.jpg` | analyse 2 |
| 1:25 | expert | Bandeau en haut **« ✎ Saisir les champs de la photo — Photo_facture_Sahel.jpg · Ouvrir le formulaire ↓ »** (ou, sans proposition, « En attente de la décision du cabinet — photo à saisir par le cabinet ») : Papier Sahel Démo · A-102 · 10/11/2026 · 200,000 · 19 · 38,000 · 238,000 · 1,000 · **239,000** · motif « lu sur la photo » → **Enregistrer et relancer** | — | analyse 3 → **2/3** |
| 1:55 | sami | Ajouter le PDF et le rectificatif **ensemble** | `02-reponse\Facture_A-102_Sahel.pdf`, `Facture_A-103-R_Cap_rectificative.pdf` | analyse 4 |
| 2:20 | expert | **2/3 + 1 « à vérifier »** : bandeau en haut « À vérifier — rectificatif à confirmer » → **Comparer les deux versions** (côte à côte, TTC 695→595, net 696→596 surlignés) → remonter → motif « Rectificatif du fournisseur » → **Confirmer A-103-R comme version retenue** | — | « Version retenue » + analyse 5 |
| 2:50 | expert | **3 sur 3** mais **1 écart du journal ouvert** (trace : « ▦ encore ouvert à 3/3 »). Clic cellule journal **696,000** → « Achats novembre · D4 » · calcul Journal ≠ Débit → **Corriger** : 596,000 · motif « saisie erronée » | — | Original barré + analyse 6 |
| 3:20 | expert | **3/3 · 0 écart journal** → synthèse **2 026,000 TND** → **Approuver et envoyer** | — | Statut **Terminé**, message chez sami |
| 3:35 | expert | **Préparer l'export comptable** → **Approuver l'export** → **Vérifier l'export** | — | « Export vérifié : 3 ligne(s) relue(s) · total payé 2 026,000 TND » |
| 4:00 | expert | **Journal d'audit** (chaîne intègre ✓) | — | Fin 4:30 |

**Coupé par rapport à la version d'avant :** le client n'envoie plus le journal v2 (l'expert corrige la cellule D4 :
une analyse de moins), et « Données envoyées à l'IA » n'est montré que si le jury pose la question.

**Plan B (analyse > 40 s, ou modèle injoignable)**
- Ne pas recliquer. Parler sur la trace en direct : chaque ligne = un outil, le statut est décidé par le code ;
  un ⛔ « Le code a refusé » = garde-fou visible.
- Bandeau rouge **« IA indisponible »** : état prévu, le dire. « Les règles du cabinet ont lu et calculé ; aucune
  proposition rédigée ; rien ne part sans moi. » Puis **Relancer l'analyse** une fois.
- Si toujours bloqué : confirmer la version et corriger le journal marchent sans IA (décisions du cabinet) ; finir par
  **Préparer l'export** → **Approuver** → **Vérifier l'export**, puis le journal d'audit.
- « Le dossier a changé » sur une décision : normal (une pièce est arrivée) → **Recharger** → décider.
- Si le jury demande un refus : motif « trop long » → **Refuser** → boîte client vide → nouvelle proposition avec
  « ↩ Motif du refus pris en compte » dans la trace (+20 s).

**3 phrases par analyse (≈ 20 s)**
1. « L'agent choisit l'outil ; le code décide le statut : un montant n'est jamais l'avis de l'IA. »
2. « Chaque chiffre affiché a sa preuve : une citation dans le PDF, ou une feuille et une cellule dans l'Excel. »
3. « Rien ne part chez le client sans mon clic, et si le dossier change, l'ancien brouillon est périmé. »

---

## Répétition chronométrée — 06/12 vers 01:10, mizan-v1.9 + mon zip (Soussia / Claude)
Base neuve à chaque passage (`python -m app.seed_demo --reset`), app sur 127.0.0.1:8000, liste de clics ci-dessus.
Expert dans Chrome, zoom 150 % (= 1024 px de large) ; Sami joué par une 2ᵉ session HTTP. Agent : vraie boucle de
Bilel + son faux modèle (`tests/agent/fakes.py`), donc **chaque analyse dure 1 à 3 s au lieu de ≈ 20 s avec qwen3**.

| Passage | Début → fin | Durée mesurée | Résultat |
|---|---|---|---|
| 1 | 01:10:40 → 01:12:38 | **1 min 58 s** | 1/3 → relance approuvée → photo (9 champs) 2/3 → PDF + A-103-R → confirmer → 3/3 + journal ouvert → D4 596,000 → 0 écart → synthèse approuvée (Terminé) → export préparé, approuvé, « Export vérifié : 3 ligne(s) relue(s) · total payé 2 026,000 TND » → audit « chaîne intègre ». Sami : 2 messages, aucun brouillon. |
| 2 | 01:13:54 → 01:14:52 | **0 min 58 s** | même parcours, même résultat, sans accroc (après les 2 corrections ci-dessous). |

**Durée attendue le jour J :** les clics tiennent en ≈ 1 à 2 min. Avec 6 analyses qwen3 à ≈ 20 s (≈ 2 min de plus),
une personne qui parle en même temps finit en **≈ 4 min à 4 min 30**. La marge est faible : si une analyse dépasse 40 s,
passer au plan B. **Refaire le chrono à la main sur le laptop de Saif avec qwen3** : je n'ai pas pu mesurer le rythme humain.

**Ce qui a accroché**
1. **Zoom 150 % : tableau banque coupé.** Sa propre barre de défilement masquait les colonnes Pièce et Résultat
   (755 px de contenu pour 502 px). **Corrigé** : la revue passe sur une colonne sous 1300 px (`mizan.css`, `?v=19`).
   Plus aucune barre horizontale sur la file, la revue, l'audit et « Données envoyées à l'IA ».
2. **Photo : rien en haut de la page ne menait au formulaire** ; il fallait défiler. **Corrigé** : bandeau
   « ✎ Saisir les champs de la photo — … · Ouvrir le formulaire ↓ », comme pour la version à confirmer.
3. **Ligne CAP : la preuve montre d'abord le journal D4**, et le calcul de la facture (595 ≠ 695) est en dessous.
   Liste de clics mise à jour : faire défiler la preuve à 0:35.
4. **Faux modèle seulement : après la photo, l'agent rédige une relance n°2** au lieu de l'état « photo à saisir par le
   cabinet » sans proposition. Les deux cas mènent au même formulaire (bandeau en haut). Avec qwen3, ne pas approuver
   cette relance : saisir la photo d'abord.
5. En v1.9, « Préparer l'export » est encore actif à 1/3 (la règle stricte de 7nech arrive dans son zip). Rien à faire
   pendant la démo : on n'exporte qu'après la synthèse.

## Recette — cahier §10, rejouée dans Chrome le 05/12 vers 23:50 sur mizan-v1.8 (Soussia / Claude)
Base neuve `data-recette` (`seed_demo --reset`), app sur 127.0.0.1:8000, routes et fonctions réelles de 7nech.
Expert : Chrome (Claude in Chrome). Client Sami : 2ᵉ session HTTP séparée (Claude ne peut pas ouvrir de fenêtre
InPrivate ni prendre les fichiers de `demo/` dans Chrome). Agent : vraie boucle de Bilel pilotée par son faux modèle
(`tests/agent/fakes.py`) — sans modèle, l'agent ne rédige aucune proposition. **À rejouer avec qwen3 chez Saif.**

| # | Étape | v1.7 | v1.8 | Note v1.8 |
|---|---|---|---|---|
| 1 | Dépôt : relevé + A-101 + A-103 + journal v1 | OK | OK | 1/3, journal 1 écart, relance en attente |
| 2 | Refuser avec motif | OK | OK | « Refusée — aucun envoi au client. Nouvelle proposition en préparation » |
| 3 | Boîte client vide | OK | OK | 0 message |
| 4 | Nouvelle proposition seule | OK | OK | « Motif du refus : « … » » ; « Ce qui a changé » : intro raccourcie ; trace « ↩ Motif du refus pris en compte » (`refus_precedent`) |
| 5 | Approuver deux fois (2 envois simultanés) | OK | OK | 1 seul message chez le client |
| 6 | Photo + saisie des 9 champs | OK | OK | « 9 champ(s) enregistré(s) » + « Analyse relancée » → **2/3** |
| 7 | PDF A-102 | OK | OK | photo = doublon, **2/3** |
| 8 | Rectificatif A-103-R | OK | OK | **2/3 + 1 à vérifier** ; bandeau « À vérifier — rectificatif à confirmer » + bouton **visibles sans défiler** (1536×674) |
| 9 | **Confirmer la version** | KO | **OK** | motif → « Version retenue : … » + « Analyse relancée » → **3/3 + journal ouvert** ; A-103 « remplacée par décision du cabinet », toujours consultable |
| 10 | Corriger le journal D4 → 596,000 | OK | OK | 3/3, **0 écart journal** |
| 11 | Synthèse | OK | OK | approuvée → client : 2 messages, « Terminé » |
| 12 | Export | OK | OK | préparé → approuvé → CSV + Excel |
| 13 | **Vérifier l'export** | OK | OK | `verify_export` réel : « Export vérifié : 3 ligne(s) relue(s) · total payé 2 026,000 TND » |
| 14 | Nouvelle pièce sur dossier terminé | — | OK | A-301 (décembre) : dossier rouvert, « ⊘ Export bloqué : la synthèse approuvée porte sur une version antérieure… » affiché tel quel, bouton désactivé ; nouvelle synthèse avec « + La facture A-301 … n'est pas comptée ici » |
| 15 | Dépôts refusés | — | OK | `faux_pdf.pdf` « Type de fichier non pris en charge… », `fichier_vide.pdf` « Fichier vide. » |
| 16 | Redémarrer l'app | OK | OK | tout est là (3/3, 0 écart, 2 026,000, 2 messages, 5 décisions, A-103 barrée), **sans reconnexion** ; l'export re-vérifié dit « Le dossier a changé depuis l'export (révision 19 → 20) » — correct |

### Corrigé côté UI en v1.8
- Confirmation de version dans le bandeau du haut (le bloc côte à côte reste en dessous).
- « Préparer l'export » désactivé avec la raison de `export_allowed` ; « Export bloqué : … » de `decide` affiché tel quel (plus pris pour « périmée »).
- Portail client : le formulaire de dépôt reste ouvert sur un dossier terminé (« une pièce oubliée ? … le cabinet rouvrira le dossier »).
- Mes 2 tests rouges : `demo_data` passe par `service.confirm_version` ; le test de confirmation remplace seulement la
  fonction de 7nech (`monkeypatch.setattr(service, …)`) ; + 1 test de bout en bout avec la vraie fonction (et 409 « Aucune version à confirmer »).
