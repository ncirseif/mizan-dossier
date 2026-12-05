# TASK B — Backend métier : contrôles, versions, validation, export

**Tu possèdes :** `app/dossiers/` et `tests/dossiers/`. **Rien d'autre.** (Un fichier modifié ailleurs sera perdu à la fusion.)
**Tu livres :** un zip de tes dossiers à Saif à **22:00, 00:30, 03:00, 05:30**.

## Installation (10 min)
1. Dézippe `mizan-vX.zip` reçu de Saif dans un dossier vide, ouvre un terminal PowerShell dedans.
2. `py -3.12 -m venv .venv ; .\.venv\Scripts\Activate.ps1 ; python -m pip install -r requirements.txt`
3. `python -m app.seed_demo` puis `python -m uvicorn app.main:app --port 8000` → http://127.0.0.1:8000
4. `python -m pytest -q` doit être vert. Lance `claude` dans ce dossier, puis colle le prompt ci-dessous.

## Prompt à coller dans Claude Code
```
Tu es le développeur B du projet Mizan (hackathon, remise demain 10h). Lis d'abord CLAUDE.md, docs/CONTRACT.md
et team/TASK-B-Backend.md. Tu ne modifies QUE app/dossiers/ et tests/dossiers/. Si tu as besoin d'un changement
ailleurs (app/core/models.py, contrats), écris-le dans REQUESTS-B.md au lieu de modifier le fichier.

Le socle existe déjà et marche (15 tests verts) : service.py (dossiers, révisions, propositions, décision
transactionnelle), checks.py (contrôles de base), export.py (CSV). Ta mission : le rendre solide et complet,
dans cet ordre, en écrivant un test pytest pour chaque point AVANT de passer au suivant :

1. checks.py — contrôles facture : HT+TVA=TTC, TVA = taux×HT pour 19/13/7 % (autre taux -> revue),
   timbre présent, net à payer = TTC + timbre, matricule fiscal (format seulement), champs obligatoires,
   date de facture dans la période du dossier (sinon alerte "mauvais mois", pas de suppression).
2. checks.py — check_link : débit bancaire vs net à payer (tolérance 1 millime) -> justified / conflict / missing /
   review. Un montant faux n'empêche PAS de lier la pièce : on la lie et on signale l'écart exact.
3. Versions : une facture rectificative (champ extrait "rectifies_invoice" ou même fournisseur + numéro de base)
   remplace l'ancienne : l'ancienne passe en DocStatus.SUPERSEDED (replaces_id renseigné), une seule version
   compte dans les totaux. Doublon métier : même fournisseur + même numéro + mêmes montants (ex. photo puis PDF
   de la même facture) -> DocStatus.DUPLICATE, duplicate_of_id, jamais compté deux fois. Écris une fonction
   publique resolve_versions(db, case) que l'agent appellera après extraction.
4. Lignes hors périmètre : frais bancaires, salaires, virements internes -> BankLine.in_scope=False + motif
   (fonction publique classify_scope(db, case) basée sur des mots-clés : FRAIS, COMMISSION, SALAIRE, VIR INTERNE...).
5. Totaux (totals) et compteurs (counters) : seulement les lignes in_scope, versions retenues.
   Test de recette : avec les valeurs du scénario (A-101, A-102, A-103-R) on doit obtenir
   HT 1 700,000 · TVA 323,000 · TTC 2 023,000 · timbres 3,000 · payé 2 026,000.
6. Machine d'états : vérifie toutes les transitions (reçu -> analyse -> attente validation -> attente pièces ->
   attente validation -> terminé ; refus -> revue manuelle) et qu'elles survivent à un redémarrage.
7. Export CSV : réimportable (relis-le avec csv et vérifie 3 lignes, devise, totaux), protégé contre les
   formules (=, +, -, @), UTF-8. Ajoute aussi un export XLSX (openpyxl) si le temps le permet.
8. Priorité (F10) : prioritize() trie : attente de validation d'abord, puis échéance, puis ancienneté, avec un
   motif lisible. Test avec deux dossiers.
9. Concurrence : test qui lance deux approbations en parallèle (threads) -> exactement 1 Message.

Règles : montants = entiers en millimes (app.core.money). Jamais de float. Toute action sensible -> log_event.
Ne code JAMAIS une réponse liée au nom d'un fichier de démo. Garde les signatures publiques listées dans
docs/CONTRACT.md (tu peux ajouter des paramètres optionnels). Après chaque étape : python -m pytest -q.
À la fin de chaque étape, résume : ce qui marche, fichiers touchés, commande lancée, résultat.
```

## Ta checklist (coche au fur et à mesure)
- [ ] Contrôles facture complets + tests
- [ ] check_link : justified / conflict / missing / review + tests
- [ ] resolve_versions : rectificative + doublon photo/PDF + tests
- [ ] classify_scope : frais bancaires hors périmètre + test
- [ ] Test de recette des totaux = **2 026,000 TND**
- [ ] Double approbation en parallèle → **1 seul message**
- [ ] Export CSV réimporté et vérifié
- [ ] Priorité de 2 dossiers avec motif

## Ce que C (l'agent) attend de toi — ne casse pas ces signatures
`checks.check_invoice(db, case, document_id)` · `checks.check_link(db, case, bank_line_id, document_id, reason="")` ·
`checks.case_alerts(db, case)` · `checks.totals(db, case)` · `checks.resolve_versions(db, case)` (nouveau) ·
`checks.classify_scope(db, case)` (nouveau) · `service.create_proposal(db, case, kind, subject, body, revision, created_by)`.

## Livrer
`powershell -ExecutionPolicy Bypass -File scripts\pack.ps1 -Member B` → envoie le zip créé dans `dist/` à Saif.

## Questions du jury pour toi (développement)
« Que se passe-t-il si le comptable double-clique sur Approuver ? » → compare-and-set sur le statut + contrainte
d'unicité `Message.proposal_id` → un seul message (montre le test). « Et si le client ajoute une pièce pendant la
revue ? » → la révision change, la proposition devient périmée (409), il faut revalider.
