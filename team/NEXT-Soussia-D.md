# Mission suivante — Soussia (D) · à partir de mizan-v1.8 · livraison 01:15

État 23:40 : tout est fusionné. Tes demandes à Saif sont faites : **la course sur l'audit est corrigée**
(`app/core/audit.py` prend le verrou d'écriture SQLite avant de calculer `seq`, test de concurrence ajouté) et
`MIZAN_SECRET_KEY` est dans le `.env` du laptop de démo. `confirm_version`, `compare_versions`, `verify_export` et
`last_rejection` de 7nech sont maintenant réels. Repars de **mizan-v1.8**.

## 1. Tes 2 tests rouges
- `test_version_diff_and_stale_proposal` : confirmer A-103-R d'abord (`service.confirm_version`), comme dit 7nech.
- `test_confirm_version_calls_b_with_reason_then_restarts` : il attend « pas encore disponible » ; la vraie fonction
  existe → remplace seulement la fonction de 7nech dans le test (`monkeypatch.setattr` sur le module, pas
  `sys.modules`), comme j'ai fait pour le journal.

## 2. Rejouer ta recette dans Chrome avec les vraies fonctions
Ton seul KO (confirmer la version) doit passer maintenant. Rejoue toute la section « Recette » de REQUESTS-D.md
(base neuve, ton Claude avec Claude in Chrome) et note OK/KO. Vérifie aussi : « Export bloqué : … » affiché tel quel
après une nouvelle pièce sur un dossier terminé ; ligne « à vérifier — rectificatif à confirmer » avec le bouton visible
sans défiler ; nom d'étape de Bilel pour le refus = `refus_precedent`.

## 3. Mets à jour la liste de clics de la démo
Ajoute l'étape « Confirmer A-103-R comme version retenue » (après le dépôt du rectificatif) et « Vérifier l'export »
à la fin ; garde 4 min 30 (coupe ailleurs si besoin).

## Prompt
```
Tu es Soussia (D). Lis team/NEXT-Soussia-D.md et REQUESTS-B.md. Tu ne modifies que app/ui/ et tests/ui/.
1. Adapte tes 2 tests rouges (vraies fonctions de 7nech). python -m pytest -q = tout vert.
2. Rejoue toute la recette dans Chrome (base neuve) avec les vraies fonctions ; note OK/KO dans REQUESTS-D.md, corrige l'UI.
3. Mets à jour la liste de clics de la démo (confirmation de version + vérifier l'export), 4 min 30.
```
**Zip :** `scripts\pack.ps1 -Member D` → Saif à **01:15**.
