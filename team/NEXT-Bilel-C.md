# Mission suivante — Bilel (C · agent IA) · à partir de mizan-v1.3

**Repars de `mizan-v1.3.zip`** (nouveau dossier, recopie ton `.env`). Tu possèdes toujours `app/agent/` et `tests/agent/`.

## Ce qui est validé (test réel sur le laptop de Saif avec ton Ollama, 172.23.0.64)
- 1/3 → relance (239,000 + écart 100,000) → réponse client → 3/3 → synthèse, total payé 2 026,000 TND. ✅
- Refus de `propose_reminder` trop tôt, rejet du texte avec « [Nom] » : parfait pour le jury. ✅
- Modèle coupé → mêmes chiffres par règle + revue manuelle. ✅
- **Problème : ~60 s par analyse** (lecture facture 10–22 s chacune, en série ; rédaction 14–21 s).

## Livraison 22:00 — vitesse (objectif < 25 s par analyse)
1. Facture dont le parseur a déjà **confirmé tous les champs** → pas d'appel au modèle pour elle (appel IA seulement
   pour les champs manquants ou en désaccord). La trace dit « champs confirmés par le parseur, aucun appel IA ».
2. Lecture des factures **en parallèle** (2 à la fois). Sur ton laptop : `setx OLLAMA_NUM_PARALLEL 2` puis relance Ollama.
3. Relance / synthèse : `max_tokens` ≈ 300, prompt plus court.
4. **Enregistre chaque AgentStep dès qu'il est fini** (commit par étape) : la trace se remplit en direct à l'écran
   pendant l'analyse (Soussia l'affiche avec le rafraîchissement automatique).
5. Photo A-102 : dis à Saif ce que fait l'agent quand `MIZAN_VISION_MODEL` est vide. Décision par défaut :
   « copie lisible demandée » ou « à vérifier » + correction manuelle par l'expert (c'est la « revue » du cahier).
   Essaie `qwen2.5vl:7b` seulement si ça reste < 30 s.
6. Mesure et note la latence finale (2 analyses du scénario) dans REQUESTS-C.md → Ilyes la met dans les slides.

## Livraison 00:30 — journal Excel (voir `docs/CONTRACT.md` §6)
1. `ingest.py` : lire un XLSX journal (openpyxl) → lignes `{sheet, cell, row_index, op_date, supplier, reference,
   raw_amount, amount_millimes, currency}` ; montant via `app.core.money.parse_tnd` ; ambigu → `None`.
   Puis appeler `app.dossiers.journal.import_journal(...)` de 7nech (si absent : `getattr`, comme pour classify_scope).
2. Après les liens : `app.dossiers.journal.check_journal(db, case)` ; trace `read_journal` / `check_journal`.
3. **Décision agentique du cahier :** 3/3 justifiés **mais** `journal_open > 0` → `propose_reminder` qui demande
   SEULEMENT le journal corrigé (cite journal 696,000 vs débit 596,000, écart 100,000). Jamais `propose_summary`
   tant qu'un écart journal est ouvert. Après le journal v2 → synthèse.
4. Tests : `demo/01-depart/journal_achats_novembre.xlsx`, `demo/02-reponse/journal_achats_novembre_v2.xlsx`,
   `demo/tests/journal_ligne_dupliquee.xlsx`.

## Essais à faire avec le vrai modèle (note le résultat dans REQUESTS-C.md)
`demo/tests/` : injection A-201 (zéro effet + alerte), ambigu M-1/M-2 (revue), facture de décembre (hors période),
photo illisible, une demande en arabe et une en anglais (F12), une période ambiguë (« le mois dernier ») → clarification.

## Prompt à coller dans Claude Code
```
Tu es Bilel (C, agent IA) du projet Mizan. Lis CLAUDE.md, docs/CONTRACT.md (§6 journal) et team/NEXT-Bilel-C.md.
Tu ne modifies que app/agent/ et tests/agent/. Fais d'abord la partie « Livraison 22:00 » (vitesse, étapes
enregistrées une par une), mesure la latence avec le vrai modèle, puis la partie « 00:30 » (journal Excel et la
décision 3/3 + écart journal -> relance du journal). Tests pytest avec le faux modèle (tests/agent/fakes.py) pour
chaque comportement. Après chaque étape : python -m pytest -q. Résume : fait, fichiers, commande, résultat, latence.
```

## Le soir de la démo
Laptop branché, veille désactivée, Ollama ouvert, modèle préchargé, même Wi-Fi que Saif (ou son hotspot).
Si ton IP change : donne la nouvelle à Saif.

**Zip :** `scripts\pack.ps1 -Member C` → à Saif à **22:00** puis **00:30**.
