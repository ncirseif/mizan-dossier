# Mission suivante — Soussia (D · interface) · à partir de mizan-v1.7 · livraison 00:30

État 22:45 : ton zip est fusionné (186 tests) : formulaire photo, relance auto après correction du journal,
« ⛔ Le code a refusé », « ce qui a changé » — tout est dedans. Revérifié avec le vrai modèle : parcours complet OK.
**Objectif maintenant : finir le produit et le tester.** Les slides attendront la fin.
Repars de **mizan-v1.7**. Tu possèdes `app/ui/`, `tests/ui/`.

## 1. Comparer deux versions et confirmer la version retenue (cahier §2 et §5 — priorité)
7nech ajoute `compare_versions(...)` et `confirm_version(...)` (signatures dans son REQUESTS-B.md ; `getattr` en attendant).
- Quand la ligne est « à vérifier — rectificatif à confirmer » : vue **côte à côte A-103 v1 | A-103-R**, champ par
  champ, les différences surlignées (TTC 695,000 → 595,000, net à payer inchangé 596,000…), aperçu des deux PDF.
- Bouton **« Confirmer A-103-R comme version retenue »** + motif obligatoire → route UI → `confirm_version` →
  « Analyse relancée ». L'ancienne version reste consultable (barrée, « remplacée par décision du cabinet »).

## 2. Refus → nouvelle proposition (recette §10)
- « Refuser » demande un motif. Après refus : message « Refusée — aucun envoi au client. Nouvelle proposition en
  préparation » ; la boîte client reste vide ; la nouvelle proposition apparaît seule (7nech relance l'analyse).
- Dans la trace : afficher l'étape où l'agent a pris en compte le motif du refus (nom d'étape à prendre dans REQUESTS-C.md de Bilel).

## 3. Export (F11)
Bouton **« Vérifier l'export »** à côté du CSV/XLSX → appelle `verify_export` de 7nech → « 3 lignes relues ·
total payé 2 026,000 TND ✓ » ou la liste des problèmes.

## 4. Finitions vues pendant les tests
- Page « Données envoyées à l'IA » : les accents apparaissent en `é` → afficher le JSON avec `ensure_ascii=False`
  (toujours échappé HTML).
- F9 : depuis chaque anomalie (écart, journal, photo), un clic mène à la page / cellule / zone **et** au calcul
  (HT + TVA = TTC…). Vérifie les 4 cas : A-103 addition, débit vs net à payer, journal D4, photo saisie.
- F12 côté client : portail de Leila en arabe (RTL) et Sami en anglais — dépôt, progression, messages reçus.
- Erreurs de dépôt lisibles : fichier trop gros, type refusé (ex. `.exe` renommé `.pdf`), fichier vide.

## 5. Recette dans Chrome (ton Claude, base neuve, sans modèle chez toi = mode règles)
Fais jouer par ton Claude avec **Claude in Chrome** le passage obligatoire du cahier §10 de bout en bout, en
deux fenêtres (expert normale, client en navigation privée) : refuser → boîte vide → approuver deux fois → 1 message
→ photo → 2/3 → PDF → 2/3 → rectificatif → **confirmer la version** → 3/3 + journal ouvert → corriger le journal
→ synthèse → export → **vérifier l'export** → redémarrer l'app → tout est encore là. Note chaque étape OK/KO dans
`REQUESTS-D.md` (section « Recette ») et corrige ce qui casse côté UI.

## Prompt à coller dans Claude Code
```
Tu es Soussia (D, interface) du projet Mizan. Lis CLAUDE.md, team/ETAT-2130.md, REQUESTS-B.md et team/NEXT-Soussia-D.md.
Tu ne modifies que app/ui/ et tests/ui/ ; tout besoin ailleurs va dans REQUESTS-D.md.
1. Vue de comparaison des deux versions + confirmation avec motif (fonctions de 7nech via getattr).
2. Refus avec motif -> message clair, boîte client vide, nouvelle proposition affichée.
3. Bouton « Vérifier l'export ».
4. Finitions de la section 4 (accents, F9, client AR/EN, erreurs de dépôt). Tests pytest pour chaque point.
5. Lance l'app (base neuve) et utilise Claude in Chrome pour jouer toute la recette de la section 5 ;
   note OK/KO dans REQUESTS-D.md et corrige l'UI.
Après chaque étape : python -m pytest -q. Résume : fait, fichiers, commande, résultat.
```

**Zip :** `scripts\pack.ps1 -Member D` → Saif à **00:30**.
