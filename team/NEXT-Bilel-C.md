# Mission suivante — Bilel (C) · à partir de mizan-v1.8 · livraison 01:15

État 23:40 : tout est fusionné (7nech + toi + Soussia). Parcours §10 complet rejoué depuis le laptop de Saif avec
ton modèle : refus → nouvelle proposition (`refus_precedent`) → approuver ×2 = 1 message → photo → 2/3 → doublon →
rectificatif « à vérifier » → **confirmation de version** → 3/3 + journal → synthèse 2 026,000 → export vérifié. ✅
Lot de 25 : 65 s, 0 différence — excellent. Repars de **mizan-v1.8**.

## 1. Tes 7 tests rouges (ils attendent l'ancien remplacement automatique de A-103)
Appelle `service.confirm_version(db, expert, case, <id A-103-R>, "motif")` après le dépôt de A-103-R avant
d'attendre 3/3 (liste exacte dans REQUESTS-B.md « For Saif (A) » §3, plus
`test_agent_version_rejection.py::test_pending_rectificative_asks_nothing_and_blocks_the_summary_journal_reminder_stays`).

## 2. Deux défauts vus avec le vrai modèle
1. **Étape rectificatif à confirmer** : l'intro du modèle a écrit au client « Veuillez confirmer la version de la
   facture A-103-R… ». Le code a bien retiré la ligne, mais pas la phrase. → `verify_intro` refuse toute mention d'un
   document en attente de décision du cabinet (numéro, « version », « rectificati… ») → modèle de texte du code.
2. **Rectificatif en attente et rien d'autre à demander** : l'analyse finit avec `ok=False` et aucune proposition.
   Ce n'est pas une panne : finir `ok=True` avec un statut clair « en attente de la décision du cabinet : confirmer
   la version de A-103 » (pas de bandeau « IA indisponible », pas de revue manuelle). Dis à 7nech quel statut/raison
   tu poses, pour la file.

## Prompt
```
Tu es Bilel (C). Lis team/NEXT-Bilel-C.md et REQUESTS-B.md. Tu ne modifies que app/agent/ et tests/agent/.
1. Adapte les 7 tests rouges : confirm_version après A-103-R. 2. Corrige les 2 défauts (intro qui parle de la
version en attente ; attente cabinet = ok=True avec statut clair), un test chacun. python -m pytest -q = tout vert.
Relance le parcours complet avec le vrai modèle et donne les durées.
```
**Zip :** `scripts\pack.ps1 -Member C` → Saif à **01:15**. Laptop branché, Ollama ouvert : recette finale ~01:30.
