# Mission suivante — 7nech (B · métier et persistance) · à partir de mizan-v1.3

**Repars de `mizan-v1.3.zip`.** ⚠ Saif a modifié ton `tests/dossiers/test_flow.py` (fixture `install_fake_model`
demandée par Bilel, en haut du fichier). Si tu repars d'un ancien dossier, ton zip cassera 4 tests.

## Ce qui est validé
Machine d'états, versions (A-103 remplacée, photo = doublon), hors périmètre, Excel, `llm_used`, expected/observed :
tout est fusionné, 114 tests verts, et le scénario réel donne 2 026,000 TND. Bravo.

## Livraison 00:30 — journal Excel (la dernière brique du cahier)
Contrat complet : `docs/CONTRACT.md` §6. Table partagée `JournalLine` déjà créée par Saif dans `app/core/models.py`.
Nouveau fichier `app/dossiers/journal.py` :
1. `import_journal(db, case, document, rows, actor="agent")` : écrit les lignes. Un journal plus récent rend les
   lignes actives plus anciennes `active=False` avec `replaces_id`. L'original reste consultable.
2. `check_journal(db, case)` : pour chaque ligne active, comparer au débit bancaire (même fournisseur/date proche +
   montant) → `ok` / `conflict` (écart exact) / `duplicate` (ligne tapée deux fois : jamais comptée deux fois) /
   `no_debit` (facture non payée : autorisé, informatif) / `review`. CheckResult `JOURNAL_MATCHES_DEBIT` avec
   expected/observed. Alimente `Counters.journal_lines`, `Counters.journal_open` et `case_alerts` (`journal_conflict`).
3. `correct_journal_line(db, user, case, line_id, amount_text, reason)` : comptable seulement, motif obligatoire,
   NOUVELLE ligne avec `replaces_id` + `corrected_by`, révision +1 (les propositions deviennent périmées), audit.
4. Route `POST /api/cases/{id}/journal/{line_id}/correction` (csrf + load_case_for + comptable).
5. `build_case_view` : remplir `view.journal_lines` (JournalLineOut avec status, bank_line_id, message) — **jamais
   pour le client**.
6. Le compteur « paiement justifié » ne bouge PAS à cause du journal : 3/3 + 1 écart journal doit être possible.

## Aussi
- (Optionnel, demande de Bilel) `check_link(..., ambiguous_candidates: list[int] | None = None)` pour M-1/M-2.
- F11 : test qui réimporte le CSV exporté (3 lignes, total 2 026,000) avec `parse_tnd`.

## Tests à écrire (`tests/dossiers/test_journal.py`)
journal v1 (696,000) → 1 conflit de 100,000 même à 3/3 · journal v2 (596,000) → 0 · ligne dupliquée → 1 seul compté
+ alerte · correction manuelle → original visible, révision +1, ancienne proposition périmée · client → 404/403.

## Prompt à coller dans Claude Code
```
Tu es 7nech (B, métier) du projet Mizan. Lis CLAUDE.md, docs/CONTRACT.md (§6 journal) et team/NEXT-7nech-B.md.
Tu ne modifies que app/dossiers/ et tests/dossiers/. Implémente app/dossiers/journal.py (import_journal,
check_journal, correct_journal_line), la route de correction, les compteurs journal et journal_lines dans
build_case_view, avec les tests de tests/dossiers/test_journal.py. Les montants en millimes entiers via parse_tnd.
Après chaque étape : python -m pytest -q. Résume : fait, fichiers, commande, résultat.
```

**Zip :** `scripts\pack.ps1 -Member B` → à Saif à **22:00** (ce qui est prêt) puis **00:30** (journal complet).
Préviens Bilel dès que `import_journal` et `check_journal` existent (même signature que le contrat).
