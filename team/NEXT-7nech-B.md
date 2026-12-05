# Mission suivante — 7nech (B · métier et persistance) · à partir de mizan-v1.6 · livraison 23:00

Ton journal est fusionné et **marche dans le parcours complet avec le vrai modèle** (3/3 + écart journal ouvert →
relance du journal seul → journal v2 → synthèse 2 026,000) : voir `team/ETAT-2130.md`. Tes 2 demandes du
REQUESTS-B sont appliquées. Repars de **mizan-v1.6**. Tu possèdes `app/dossiers/`, `tests/dossiers/`.

## 1. Correction manuelle du journal → relancer l'analyse (défaut vu à 21:30)
Après `correct_journal_line`, la révision change → l'écran tombe à « 0 justifié sur 3 » jusqu'à la prochaine analyse.
- Route API `POST /api/cases/{id}/journal/{line_id}/correction` : après la correction, `service.mark_analyzing` +
  `background.add_task(service.run_analysis_job, case.id, rev)` (comme `/analyze`). Soussia fait pareil côté UI.
- Test : correction 696,000 → 596,000 avec motif ⇒ après l'analyse (faux modèle) : 3/3, `journal_open == 0`,
  l'original reste visible (inactif, « Remplacée par une correction du cabinet »), audit `journal.corrected`.

## 2. F10 — deux dossiers indépendants + motif de priorité
- File du cabinet : tri **échéance puis ancienneté**, et un **motif de priorité** lisible par dossier
  (« échéance le 10/12 », « 1 écart à traiter », « réponse client reçue »). Si `Case` n'a pas d'échéance, calcule-la
  dans ton code ou demande à Saif via REQUESTS-B.md si un champ doit aller dans `app/core/models.py`.
- Test : dossier de Sami + dossier de Leila ; approuver/refuser/déposer dans l'un ne change jamais la révision,
  les propositions ni les compteurs de l'autre ; Leila ne voit rien du dossier de Sami (404).

## 3. Preuves pour la recette (tableau du README) — liste les noms de tests dans REQUESTS-B.md
Vérifie qu'un test existe (sinon écris-le) pour chacun :
1. Double clic / deux sessions qui approuvent en même temps (threads) → **un seul message**.
2. Décision périmée (nouvelle pièce entre l'affichage et le clic) → **409**, aucun message.
3. Refus → aucune écriture dans la boîte client, retour en revue.
4. Doublon photo/PDF → total payé compté une fois.
5. **F8 redémarrage** : nouvelle connexion sur le même fichier SQLite → statuts, décisions, preuves, totaux identiques.
6. Export : seulement après approbation ; CSV réimporté → 3 lignes, 2 026,000 ; XLSX avec cellules
   `=`, `+`, `-`, `@` neutralisées.
7. Audit : chaque événement journal/correction/décision a acteur + heure + entrées, sans texte brut sensible.

## Prompt à coller dans Claude Code
```
Tu es 7nech (B, métier) du projet Mizan. Lis CLAUDE.md, docs/CONTRACT.md, team/ETAT-2130.md et team/NEXT-7nech-B.md.
Tu ne modifies que app/dossiers/ et tests/dossiers/ ; tout besoin ailleurs va dans REQUESTS-B.md.
1. Route API de correction du journal : relancer l'analyse automatiquement ; test 3/3 + journal_open 0 après.
2. F10 : tri de la file (échéance puis ancienneté) + motif de priorité ; test d'indépendance Sami / Leila.
3. Section 3 : vérifie ou écris les 7 tests de recette, et liste leurs noms exacts dans REQUESTS-B.md
   (Saif les met dans le README).
Après chaque étape : python -m pytest -q. Résume : fait, fichiers, commande, résultat.
```

**Zip :** `scripts\pack.ps1 -Member B` → Saif à **23:00**.
