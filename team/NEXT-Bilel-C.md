# Mission suivante — Bilel (C · agent IA) · à partir de mizan-v1.6 · livraison 23:00

Ton zip 21:22 est fusionné (163 tests) et **le parcours complet du cahier passe avec ton modèle** : voir
`team/ETAT-2130.md`. Bravo. Repars de **mizan-v1.6** (recopie ton `.env`). Tu possèdes `app/agent/`, `tests/agent/`.

## 1. Trois défauts vus dans le test complet (priorité)
1. **Photo « à vérifier » ≠ photo illisible.** Après dépôt de `Photo_facture_Sahel.jpg` (aucun modèle de vision),
   la relance dit « Pièce Photo_facture_Sahel.jpg illisible : merci d'envoyer une copie lisible ». Faux : la photo
   attend la saisie du cabinet. → aucune demande au client pour cette photo ; la ligne 239,000 reste « à vérifier
   — photo reçue, saisie du cabinet attendue » (trace claire). « Copie lisible » seulement pour une vraie photo
   illisible (`demo/tests/` photo floue).
2. **Sujet** : jamais le texte brut du client (« Choufli novembre »). Sujet construit par le code selon le type
   + période (« Pièces manquantes et écarts — novembre 2026 », « Journal des achats à corriger — novembre 2026 »,
   « Dossier complet — novembre 2026 »), dans la langue du dossier. Le modèle peut proposer, le code valide.
3. **Synthèse** : les totaux apparaissent deux fois (intro du modèle + ligne du code). Pour la synthèse,
   `verify_intro` refuse tout montant dans l'intro (le code met les totaux).

## 2. Robustesse à montrer au jury (avec le vrai modèle, noter les résultats dans REQUESTS-C.md)
- Coupe Ollama **pendant** une analyse → revue manuelle, liens déjà calculés conservés, relance l'analyse quand le
  modèle revient → même résultat.
- Un document déposé **pendant** l'analyse → l'ancienne analyse ne publie rien sur la révision remplacée.
- Dossier de **Leila** (compte `leila`, langue `ar`) : demande en arabe → relance 100 % arabe.
- **Coût** (pour Ilyes) : par analyse, nombre d'appels modèle + tokens entrée/sortie (champ `usage` de la réponse
  Ollama) → total pour le parcours complet. Ollama local = 0 TND d'API ; donne aussi l'équivalent si on passait
  par une API payante (tokens × tarif public, source citée).

## 3. Captures d'écran avec le VRAI modèle (pour les slides d'Ilyes) — à faire faire par ton Claude
Toi seul as le modèle en local : lance l'application sur TON laptop avec `MIZAN_LLM_BASE_URL=http://127.0.0.1:11434/v1`
(base neuve : `MIZAN_DATA_DIR=data-captures`, `python -m app.seed_demo`, `python -m uvicorn app.main:app --port 8000`),
puis demande à ton Claude d'utiliser **Claude in Chrome** sur `http://127.0.0.1:8000` (mots de passe :
`data-captures/demo_credentials.txt`, ne jamais les mettre dans une capture ni dans un fichier envoyé).
Fenêtre 1600×900, zoom 125 %. Rejouer le parcours de `team/ETAT-2130.md` et capturer en PNG :
1. `01-revue-1sur3.png` — revue cabinet « 1 paiement justifié sur 3 », ligne CAP sélectionnée, preuve à droite (696,000).
2. `02-trace-agent.png` — « Ce que l'agent a fait », avec un refus du code (`outil_refuse` ou proposition prématurée).
3. `03-decision-relance.png` — panneau de décision : destinataire, révision, brouillon citant 239,000 et 100,000.
4. `04-boite-client.png` — portail de Sami (mobile 390×844) avec la relance reçue.
5. `05-photo-a-verifier.png` puis `06-revue-2sur3.png` — photo à vérifier, puis 2/3 après saisie.
6. `07-3sur3-journal-ouvert.png` — 3/3 + « 1 écart du journal ouvert », preuve « Achats novembre · D4 ».
7. `08-synthese-2026.png` — synthèse 2 026,000 TND approuvée, statut terminé.
8. `09-donnees-envoyees.png` — page « Données envoyées au modèle » (masquage visible).
9. `10-securite.png` — `/cabinet/security` après « simuler une altération ».
Envoie un zip `captures-C.zip` (dossier `captures/`) **directement à Ilyes**, copie à Saif.

## Prompt à coller dans Claude Code
```
Tu es Bilel (C, agent IA) du projet Mizan. Lis CLAUDE.md, team/ETAT-2130.md et team/NEXT-Bilel-C.md.
Tu ne modifies que app/agent/ et tests/agent/ ; tout besoin ailleurs va dans REQUESTS-C.md.
1. Corrige les 3 défauts de la section 1 (photo à vérifier ≠ illisible, sujet construit par le code, totaux
   jamais dans l'intro de la synthèse), avec un test pytest pour chacun (faux modèle, tests/agent/fakes.py).
2. Essais de robustesse de la section 2 avec le vrai modèle (127.0.0.1:11434) ; résultats + coût/tokens dans REQUESTS-C.md.
3. python -m pytest -q, puis relance le parcours complet avec le vrai modèle et donne la durée de chaque analyse.
4. Captures (section 3) : lance l'app sur 127.0.0.1:8000 avec une base neuve data-captures, utilise Claude in
   Chrome pour rejouer le parcours et enregistrer les 10 PNG listés dans captures/ (aucun mot de passe visible).
Résume : fait, fichiers, commande, résultat, latence.
```

**Zips :** `scripts\pack.ps1 -Member C` → Saif à **23:00** ; `captures-C.zip` → Ilyes dès que prêt (avant 23:30).
