# Mission suivante — 7nech (B · métier) · à partir de mizan-v1.7 · livraison 00:30

État 22:45 : tes zips sont fusionnés (186 tests). Parcours complet OK avec le vrai modèle (1/3 → 2/3 → doublon →
3/3 + journal ouvert → journal v2 → 2 026,000). **Objectif maintenant : finir le produit et le tester.**
Repars de **mizan-v1.7**. Tu possèdes `app/dossiers/`, `tests/dossiers/`. Contrat à mettre à jour : `REQUESTS-B.md`.

## 1. « L'expert confirme la version retenue » (cahier §2 et §4) — priorité
Aujourd'hui `resolve_versions` remplace A-103 v1 par A-103-R tout seul. Le cahier : *« Même référence mais contenu
divergent → version à comparer, possible rectificatif soumis à décision »* puis *« L'expert confirme la version retenue »*.
- Rectificatif détecté → les deux versions restent visibles, la ligne bancaire passe **« à vérifier — rectificatif à
  confirmer »** (pas encore justifiée).
- `compare_versions(db, case, doc_a, doc_b) -> list[dict]` : par champ `{field, a, b, changed}` (HT, TVA, TTC, timbre,
  net à payer, date, n°) pour la vue de Soussia.
- `confirm_version(db, user, case, keep_doc_id, reason)` : comptable seulement, motif obligatoire, l'autre version →
  `superseded` (jamais effacée), révision +1, audit `version.confirmed`, **relance l'analyse** (comme le journal).
  Route `POST /api/cases/{id}/documents/{doc}/confirm-version` (form `reason`, csrf, `load_case_for`).
- Doublon strict (même contenu photo/PDF) : reste automatique comme aujourd'hui, sans décision.
- Tests : A-103-R déposée → 2/3 + 1 à vérifier ; confirmation → 3/3 + journal toujours ouvert ; client → 403 ;
  version d'un autre dossier → 404 ; double confirmation → 409.

## 2. Refus → nouvelle proposition (recette §10 : « refuser une relance et constater la boîte vide »)
- Refus avec motif → boîte client vide, statut retour en revue, **analyse relancée automatiquement** pour qu'une
  nouvelle proposition apparaisse (Bilel lit le motif du refus : expose-le, par ex.
  `last_rejection(db, case) -> {proposal_id, kind, reason} | None`).
- Test : refuser → 0 message ; nouvelle proposition (révision courante) ; l'approuver deux fois → 1 message.

## 3. Vérifier l'export (F11 · recette « réimporter l'export »)
`verify_export(db, case, export_id) -> {lines: 3, totals: {...}, ok: bool, problems: []}` : relit le CSV réellement
généré selon son schéma et recompare aux totaux retenus (2 026,000). Route `GET /api/cases/{id}/exports/{e}/verify`
(comptable). Soussia met un bouton « Vérifier l'export ».

## 4. Tests de recette à ajouter (noms dans REQUESTS-B.md)
- Une nouvelle pièce déposée **après** approbation de la synthèse → la synthèse approuvée reste, mais le dossier
  revient en analyse et l'export n'est plus autorisé tant qu'une nouvelle synthèse n'est pas approuvée.
- Ligne Excel dupliquée (`demo/tests/journal_ligne_dupliquee.xlsx`) → `duplicate`, comptée une fois.
- Facture non payée au journal sans débit → `no_debit` informatif, **pas** de relance pour ça.

## Prompt à coller dans Claude Code
```
Tu es 7nech (B, métier) du projet Mizan. Lis CLAUDE.md, docs/CONTRACT.md, team/ETAT-2130.md et team/NEXT-7nech-B.md.
Tu ne modifies que app/dossiers/ et tests/dossiers/ ; tout besoin ailleurs va dans REQUESTS-B.md.
Dans l'ordre, avec des tests pytest pour chaque point :
1. Rectificatif soumis à décision : compare_versions, confirm_version (+ route, relance de l'analyse), ligne
   « à vérifier » tant que non confirmé. Le doublon strict reste automatique.
2. Refus -> relance automatique de l'analyse + last_rejection pour Bilel.
3. verify_export (+ route) : relit le CSV généré et recompare les totaux.
4. Les 3 tests de recette de la section 4.
Écris dans REQUESTS-B.md les signatures exactes pour Bilel et Soussia.
Après chaque étape : python -m pytest -q. Résume : fait, fichiers, commande, résultat.
```

**Zip :** `scripts\pack.ps1 -Member B` → Saif à **00:30**. Envoie tout de suite à Bilel et Soussia le passage
« For Bilel / For Soussia » de ton REQUESTS-B.md dès que les signatures sont fixées.
