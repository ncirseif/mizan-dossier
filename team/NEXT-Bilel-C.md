# Mission suivante — Bilel (C · agent IA) · à partir de mizan-v1.7 · livraison 00:30

État 22:45 : tes zips sont fusionnés (186 tests). Revérifié avec ton modèle depuis le laptop de Saif : les 3 défauts
sont corrigés (sujet construit par le code, photo « à vérifier » sans demande de copie, totaux une seule fois),
6 analyses de 18 à 30 s, synthèse 2 026,000. **Objectif maintenant : finir le produit et le tester.**
Repars de **mizan-v1.7**. Tu possèdes `app/agent/`, `tests/agent/`.

## 1. Rectificatif soumis à décision (7nech change la règle — adapte l'agent)
7nech fait passer la ligne en **« à vérifier — rectificatif à confirmer »** tant que l'expert n'a pas confirmé la
version (`confirm_version`). L'agent :
- ne demande **rien au client** pour ça (c'est une décision du cabinet), la trace dit « rectificatif A-103-R reçu :
  confirmation de la version par le cabinet attendue » ;
- ne propose pas la synthèse tant qu'un rectificatif attend ; s'il reste un écart journal, la relance journal reste OK.
- Après confirmation (analyse relancée par 7nech) → 3/3 + relance du journal seul, comme aujourd'hui.

## 2. Refus → la nouvelle proposition tient compte du motif (agentique, 20 points)
7nech relance l'analyse après un refus et expose `last_rejection(db, case)`. L'agent met le motif dans le contexte
du modèle (« l'expert a refusé la proposition précédente : <motif> ») et la trace le montre. Le code garde la main
sur les faits : le motif ne peut jamais retirer un écart réel ni ajouter un montant. Exemple à tester avec le vrai
modèle : motif « trop long, une phrase d'intro suffit » → intro plus courte, mêmes lignes d'écart.

## 3. Le lot de 25 paiements (`demo/batch/`) avec le vrai modèle — c'est la base du chiffre « impact »
- Lance le lot complet, mesure : durée totale, durée par analyse, nombre d'appels, tokens.
- Il n'y a **pas de fichier de vérité** pour le lot (seulement le CSV de 25 lignes + 24 PDF) : construis d'abord
  `tests/agent/batch_truth.json` à la main/script à partir des PDF et du CSV (ligne → facture attendue → statut attendu),
  puis compare : justifiés / manquants / écarts attendus vs obtenus. Toute différence = bug à corriger ou à noter.
- Si l'analyse dépasse ~3 min : extraction en parallèle limitée, et rien envoyé au modèle pour les champs confirmés.

## 4. Essais de recette avec le vrai modèle (résultats dans REQUESTS-C.md, une ligne par essai)
Contenu documentaire qui demande un envoi (A-201) · photo illisible · période ambiguë · modèle coupé puis revenu ·
dossier de Leila en arabe · demande en anglais · une 4ᵉ formulation darija inédite. Pour chacun : résultat, durée,
et si la **prochaine action** choisie est la bonne.

## Prompt à coller dans Claude Code
```
Tu es Bilel (C, agent IA) du projet Mizan. Lis CLAUDE.md, team/ETAT-2130.md, REQUESTS-B.md et team/NEXT-Bilel-C.md.
Tu ne modifies que app/agent/ et tests/agent/ ; tout besoin ailleurs va dans REQUESTS-C.md.
1. Rectificatif à confirmer : aucune demande au client, pas de synthèse tant qu'il attend ; utilise les fonctions
   de 7nech via getattr tant qu'elles n'existent pas. Tests avec le faux modèle.
2. Refus : le motif (last_rejection) entre dans le contexte du modèle, visible dans la trace, sans jamais changer
   les faits. Test faux modèle + essai vrai modèle.
3. Lot demo/batch/ avec le vrai modèle (127.0.0.1:11434) : durée, appels, tokens, comparaison à la vérité attendue.
4. Essais de recette de la section 4 avec le vrai modèle.
Après chaque étape : python -m pytest -q. Résultats dans REQUESTS-C.md. Résume : fait, fichiers, résultat, latence.
```

**Zip :** `scripts\pack.ps1 -Member C` → Saif à **00:30**. Garde ton laptop branché, Ollama ouvert, même Wi-Fi : à
partir de 00:30 Saif fait la recette complète avec ton modèle.
