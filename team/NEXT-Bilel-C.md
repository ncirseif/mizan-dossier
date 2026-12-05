# Mission suivante — Bilel (C · agent IA) · à partir de mizan-v1.4

**Repars de `mizan-v1.4.zip`** (nouveau dossier, recopie ton `.env`). **Pas v1.3** : v1.3 contient ton ancien
`app/agent` (avant ta version 20:45). Tu possèdes `app/agent/` et `tests/agent/`.

## Déjà fait et validé (test réel depuis le laptop de Saif, ton Ollama 172.23.0.64)
- **Vitesse : 25 s et 24 s par analyse** (avant 62 / 59 s). Résultats exacts : 1/3 → relance (239,000 + écart
  100,000) → réponse client → 3/3 → synthèse, total payé 2 026,000 TND. ✅
- Étapes enregistrées une par une (trace en direct), factures lues 2 par 2, parseur seul quand tout est confirmé,
  sortie structurée, message hybride vérifié (l'IA écrit l'intro, le code met les faits). ✅

## 1. Livraison 22:00 — photo A-102 (cahier : « Sami dépose une photo A-102… après revue, deux paiements cohérents »)
`MIZAN_VISION_MODEL` est vide sur le laptop de Saif. Vérifie et rends propre ce parcours :
1. Photo `demo/02-reponse/Photo_facture_Sahel.jpg` seule → la pièce passe « à vérifier » (pas « justifié »), la
   trace dit clairement « photo : aucun modèle de vision local, saisie par l'expert demandée » et l'agent ne
   l'envoie à aucun modèle.
2. L'expert corrige les champs de la photo (fournisseur, n°, date, HT, TVA, timbre, net) avec
   `app.dossiers.service.correct_field` → nouvelle analyse → les champs `manual` sont utilisés (jamais écrasés)
   → la ligne 239,000 devient **justifiée → 2/3**.
3. Puis le PDF `Facture_A-102_Sahel.pdf` → reconnu comme **la même facture** (doublon) → **reste 2/3**, jamais compté deux fois.
4. Option si le temps le permet : essaie `ollama pull qwen2.5vl:7b` + `MIZAN_VISION_MODEL=qwen2.5vl:7b` ; garde-le
   seulement si la photo est lue correctement en < 30 s et que qwen3:8b reste rapide (6 Go de VRAM).
   Sinon on assume « saisie par l'expert » : c'est exactement la « revue » du cahier.

## 2. Livraison 22:00 — essais avec le vrai modèle (note chaque résultat dans REQUESTS-C.md)
`demo/tests/` : injection A-201 (zéro effet + alerte `DOC_INSTRUCTIONS_IGNORED`) · ambigu M-1/M-2 (revue, pas de
choix au hasard) · facture de décembre (hors période) · photo illisible (copie lisible demandée) · une demande en
arabe et une en anglais (relance dans la langue du dossier, F12) · une période ambiguë (« le mois dernier ») →
clarification (F2). Note : `check_llm.py` a classé « chnouma les factures elli ne9sin » en `vat` alors que la
boucle complète trouve bien `missing_documents` — vérifie que la boucle reste fiable sur 3 formulations darija.

## 3. Livraison 00:30 — journal Excel (contrat : `docs/CONTRACT.md` §6)
1. `ingest.py` : lire le XLSX journal (openpyxl) → lignes `{sheet, cell, row_index, op_date, supplier, reference,
   raw_amount, amount_millimes, currency}` ; montant via `app.core.money.parse_tnd` ; ambigu → `None`.
   Puis `app.dossiers.journal.import_journal(...)` de 7nech (avec `getattr` tant qu'il n'existe pas).
2. Après les liens : `app.dossiers.journal.check_journal(db, case)` ; trace `read_journal` / `check_journal`.
3. **Décision agentique du cahier :** 3/3 justifiés **mais** `journal_open > 0` → `propose_reminder` qui demande
   SEULEMENT le journal corrigé (cite journal 696,000 vs débit 596,000, écart 100,000). Jamais `propose_summary`
   tant qu'un écart journal est ouvert. Après `journal_achats_novembre_v2.xlsx` → synthèse.
4. Fichiers : `demo/01-depart/journal_achats_novembre.xlsx`, `demo/02-reponse/journal_achats_novembre_v2.xlsx`,
   `demo/tests/journal_ligne_dupliquee.xlsx`.

## Prompt à coller dans Claude Code
```
Tu es Bilel (C, agent IA) du projet Mizan. Lis CLAUDE.md, docs/CONTRACT.md (§6 journal) et team/NEXT-Bilel-C.md.
Tu ne modifies que app/agent/ et tests/agent/ ; tout besoin ailleurs va dans REQUESTS-C.md.
La vitesse est faite (25 s par analyse) : ne la casse pas, mesure-la encore à la fin.
Dans l'ordre :
1. Parcours photo A-102 sans modèle de vision : « à vérifier » + trace claire, correction manuelle par l'expert
   (correct_field) utilisée à l'analyse suivante -> 2/3 ; puis le PDF A-102 = doublon -> reste 2/3. Tests pytest.
2. Essais demo/tests/ avec le vrai modèle (injection, ambigu M-1/M-2, décembre, photo illisible, arabe, anglais,
   période ambiguë, 3 formulations darija) ; corrige ce qui échoue ; résultats dans REQUESTS-C.md.
3. Journal Excel (§6) : lecture XLSX avec cellule source, import_journal / check_journal de 7nech via getattr,
   et la décision « 3/3 mais écart journal -> relance du journal seul ; après journal v2 -> synthèse ». Tests avec
   le faux modèle (tests/agent/fakes.py).
Après chaque étape : python -m pytest -q. Résume : fait, fichiers, commande, résultat, latence.
```

## Le soir de la démo
Laptop branché, veille désactivée, Ollama ouvert, modèle préchargé, même Wi-Fi que Saif (ou son hotspot).
Si ton IP change : donne la nouvelle à Saif.

**Zips :** `scripts\pack.ps1 -Member C` → à Saif à **22:00** (photo + essais) puis **00:30** (journal).
