# Mission suivante — 7nech (B) · à partir de mizan-v1.8 · livraison 01:15

État 23:40 : ton zip est fusionné et **marche avec le vrai modèle** : refus → relance auto → nouvelle proposition ;
rectificatif « à vérifier » → `confirm-version` 200 → 3/3 + journal ouvert ; export → `verify` OK (3 lignes,
2 026,000) ; Leila → 404. Le CONTRACT §7 contient tes nouvelles fonctions et règles. Les 9 tests rouges restants sont
ceux de Bilel et Soussia (ils les adaptent). Repars de **mizan-v1.8**.

## 1. « En attente de la décision du cabinet »
Quand un rectificatif attend `confirm_version` et qu'il n'y a rien à demander au client, Bilel finit l'analyse sans
proposition (il te dira le statut/raison qu'il pose). Côté métier :
- statut et `status_reason` lisibles (« Version à confirmer : A-103 ou A-103-R »), jamais `manual_review` ;
- dans la file, le motif de priorité dit « 1 version à confirmer » et ce dossier remonte (action du cabinet attendue) ;
- test : rectificatif seul en attente → statut attendu, motif dans la file, aucune proposition, aucun message.

## 2. Export côté client (cahier §3 : « export autorisé, limité à sa portée »)
Aujourd'hui Sami reçoit 403 sur l'export de son propre dossier. Décide avec Saif : soit le client peut télécharger un
export **approuvé** de son dossier (et seulement le sien : Leila 404), soit on garde 403 et on l'écrit dans le
CONTRACT. Propose ta réponse dans REQUESTS-B.md — pas de changement avant l'accord de Saif.

## 3. Recette : un test de bout en bout « parcours §10 » dans tests/dossiers
Un seul test qui enchaîne exactement le parcours du cahier §10 (faux modèle) : refuser → boîte vide → approuver ×2 →
1 message → photo + saisie → 2/3 → PDF → 2/3 → rectificatif → confirmer → 3/3 + journal ouvert → journal v2 →
synthèse → export → verify OK → « redémarrage » (nouvelle session sur le même fichier) → tout identique.

## Prompt
```
Tu es 7nech (B). Lis team/NEXT-7nech-B.md et docs/CONTRACT.md §7. Tu ne modifies que app/dossiers/ et tests/dossiers/.
1. Statut « en attente de la décision du cabinet » + motif dans la file, avec un test.
2. Écris ta proposition sur l'export côté client dans REQUESTS-B.md (sans changer le code).
3. Un test bout en bout du parcours §10 (faux modèle). python -m pytest -q (tests/dossiers tout vert).
```
**Zip :** `scripts\pack.ps1 -Member B` → Saif à **01:15**.
