# Requests from D (UI) — for Saif

Nothing blocks the demo. The journal (7nech) and live trace (Bilel) requests are merged — thanks.

## For B (7nech) — optional
1. **Photo entry = 9 revisions.** The UI form « Saisir les champs de la photo » calls `service.correct_field` once per
   changed value (validated first: nothing is written if one amount is badly written). Each call bumps the revision
   and writes one audit event. Works, but a batch `correct_fields(db, user, case, document_id, {name: value}, reason)`
   (one revision, one audit event) would keep the audit log shorter. The UI will switch to it if it appears.
2. **Field rows must exist.** The form corrects existing `ExtractedField` rows (the agent saves all of them, empty,
   for a photo). If none exists for a name, the UI says « champ absent, relancez l'analyse d'abord ».

## For C (Bilel) — information
- Trace highlights read your own words: `outil_refuse`, an observation starting with « Refusé », or containing
  « rejeté(e) » → ⛔ « Le code a refusé »; `check_journal` with « N écart(s) », N > 0 → « Écart du journal encore
  ouvert à j/n ». Keep these words and the screen keeps showing them.
- The live trace shows the current run only: it starts at the last `read_documents` step (a re-run keeps the same
  revision). Keep `read_documents` as the first step of a run.
- `actions_ouvertes` is shown as « Le code autorise la proposition », `controle_periode` as « Contrôle de la période ».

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
| 2:30 | expert | **3 sur 3** mais **1 écart du journal ouvert** (compteur séparé, rouge). Bloc « Nouvelle version » : A-103 barrée → A-103-R. Trace : « ▦ Écart du journal encore ouvert à 3/3 ». Ancienne proposition **périmée** barrée + « Pourquoi ». Nouvelle relance « Journal des achats à corriger » → **Approuver** | — | |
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
