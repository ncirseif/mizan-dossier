# Requests from D (UI) — for Saif · v1.8 (01:15)

The audit race and `MIZAN_SECRET_KEY` are done. 7nech's real functions are used. **Nothing blocks the demo.**

## For A (Saif)
- `base.html` now loads `mizan.css?v=18` / `mizan.js?v=18`: Chrome on the demo laptop picks up the new files without a hard refresh.
- 7 tests in `tests/agent/` fail in v1.8 as delivered (Bilel's list in REQUESTS-B §3); `tests/ui/` and the rest are green.

## For B (7nech) — used as announced, thanks
- `checks.compare_versions` (rows of the side-by-side view), `service.confirm_version` (+ the UI route restarts the
  analysis), `service.export_allowed` (« Préparer l'export » disabled + reason shown under the buttons),
  `export.verify_export` (flash + result under the export line), « Export bloqué : … » from `decide` shown as is.
- The version decision is in the top banner of the case (« À vérifier — rectificatif à confirmer » + reason + button):
  no scrolling. The side-by-side card stays below with both PDFs.
- `tests/ui/demo_data.py` stage 2 now goes through your `service.confirm_version` (no more hand-set `superseded`).

## For C (Bilel)
- `refus_precedent` → « ↩ Motif du refus pris en compte » in the trace (seen live: « L'expert a refusé la proposition
  précédente (reminder) : « … » »). The new proposal's « Ce qui a changé » showed the shorter intro.

---

## Démo — 4 min 30 (Soussia au clavier)

**Avant de monter (8h30)**
- Laptop de Saif, branché, Wi-Fi hotspot, Ollama de Bilel joignable (`/cabinet/sent-data` répond, aucune erreur).
- **Deux fenêtres côte à côte** : Chrome normal = **expert** (gauche, grand écran) ; Chrome **InPrivate/Incognito** =
  **sami** (client, droite). Deux fenêtres = deux sessions : sinon se connecter en client déconnecte l'expert.
- Les deux comptes **déjà connectés** (jamais de mot de passe devant le jury). Base neuve : `python -m app.seed_demo --reset`.
- Mode projecteur **A+** activé dans les deux fenêtres. Zoom Chrome 100 %.
- Dossier `demo\` ouvert dans l'Explorateur (glisser-déposer plus rapide que « Parcourir »).

Chaque analyse dure ≈ 20 s avec qwen3 : on parle pendant (3 phrases en bas). 6 analyses au total.

| t | Qui | Clic / action | Fichiers | Ce que le jury voit |
|---|---|---|---|---|
| 0:00 | sami | « Votre demande » : *Choufli novembre, chnouma les factures elli ne9sin ?* → glisser les 4 fichiers → **Envoyer au cabinet** | `01-depart\releve_bancaire_novembre.csv`, `Facture_A-101_Atlas.pdf`, `Facture_A-103_Cap.pdf`, `journal_achats_novembre.xlsx` | Stepper « Reçu » |
| 0:10 | expert | **File des dossiers** → **Ouvrir** | — | Trace en direct (analyse 1) |
| 0:35 | expert | **1 sur 3** · 1 manquante · 1 écart · **1 écart du journal**. Ligne CAP → preuve **500 + 95 = 595 ≠ 695** en rouge, citation p.1 | — | Preuve à droite |
| 0:55 | expert | Relance → **Approuver et envoyer** | — | Flash ✓ |
| 1:00 | sami | La relance est arrivée → ajouter la photo | `02-reponse\Photo_facture_Sahel.jpg` | analyse 2 |
| 1:25 | expert | **« Saisir les champs de la photo »** : Papier Sahel Démo · A-102 · 10/11/2026 · 200,000 · 19 · 38,000 · 238,000 · 1,000 · **239,000** · motif « lu sur la photo » → **Enregistrer et relancer** | — | analyse 3 → **2/3** |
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
