# Mission suivante — Soussia (D · produit et interface) · à partir de mizan-v1.6 · livraison 23:00

Ton zip 20:54 est fusionné. Avec le vrai module de 7nech : colonne Journal, compteur séparé « 1 écart du journal
ouvert » et preuve « Achats novembre · cellule D4 » marchent. J'ai corrigé ton test
`test_journal_correction_form_calls_b_and_requires_reason` (il remplaçait tout le module journal ; maintenant
seulement la fonction). Le parcours complet passe avec le vrai modèle : `team/ETAT-2130.md`.
Repars de **mizan-v1.6**. Tu possèdes `app/ui/`, `tests/ui/`. **C'est toi qui conduis la démo** (4 min 30).

## 1. Deux défauts du test complet
1. **Correction du journal** (route UI `/cabinet/cases/{id}/journal/{line_id}/correction`) : après
   `correct_journal_line`, relancer l'analyse (`service.mark_analyzing` + `background.add_task(service.run_analysis_job, ...)`)
   et afficher « Analyse relancée » → l'écran revient à 3/3 + 0 écart sans action en plus. (7nech fait pareil côté API.)
2. **Saisie de la photo** : un seul formulaire « Saisir les champs de la photo » quand une photo est « à vérifier »
   (`status_reason`) : les 9 champs (fournisseur, n°, date, HT, taux TVA, TVA, TTC, timbre, net à payer), photo
   affichée à côté, un motif ; la route appelle `service.correct_field` pour chaque champ puis relance l'analyse.
   Erreur lisible si un montant est mal écrit.

## 2. Traductions et trace
- Nouveau nom d'étape de Bilel : `controle_periode` (« Contrôle de la période ») en FR/AR/EN.
- Dans la trace, rendre visibles les 2 moments forts du pitch : **« le code a refusé »** (`outil_refuse`, proposition
  prématurée, texte du modèle rejeté) et **« écart journal encore ouvert à 3/3 »**.
- Panneau de décision : destinataire, révision, ce qui a changé depuis la dernière proposition, et pourquoi une
  décision est périmée (409 « Analyse en cours… » ou « Le dossier a changé »).
- File (F10) : afficher le motif de priorité que 7nech ajoute (`getattr` tant qu'il n'existe pas).

## 3. Captures des ÉTATS de l'interface (cahier §5) — à faire faire par ton Claude
Lance l'app sur ton laptop (base neuve `MIZAN_DATA_DIR=data-captures`, `python -m app.seed_demo`,
`python -m uvicorn app.main:app --port 8000`). Sans modèle chez toi, c'est parfait pour l'état « modèle indisponible ».
Demande à ton Claude d'utiliser **Claude in Chrome** sur `http://127.0.0.1:8000` (identifiants dans
`data-captures/demo_credentials.txt`, jamais visibles sur une capture), fenêtre 1600×900, et d'enregistrer en PNG :
1. `etat-vide.png` (portail sans dossier) · 2. `etat-en-cours.png` (analyse en cours, trace qui défile)
3. `etat-modele-indisponible.png` (bandeau IA indisponible + revue manuelle) · 4. `etat-photo-illisible.png`
   (`demo/tests/` photo floue) · 5. `etat-decision-perimee.png` (déposer une pièce dans un 2ᵉ onglet puis approuver)
6. `etat-succes.png` (approbation, flash vert) · 7. `revue-arabe-rtl.png` (`?lang=ar`)
8. `portail-mobile.png` (390×844) · 9. `projecteur-zoom150.png` (revue à 150 %).
Vérifie au passage : navigation clavier (Tab) avec focus visible, aucun texte coupé à 150 %, montants alignés en RTL.
Envoie `captures-D.zip` (dossier `captures/`) **directement à Ilyes**, copie à Saif.

## 4. Script de démo (toi au clavier)
Dans `REQUESTS-D.md`, section « Démo » : la liste exacte des clics des 4 min 30 (fichiers à déposer, dans quel
ordre, quel compte, où cliquer), et le plan B si une analyse dépasse 40 s (parler de la trace pendant l'attente).

## Prompt à coller dans Claude Code
```
Tu es Soussia (D, interface) du projet Mizan. Lis CLAUDE.md, docs/CONTRACT.md, team/ETAT-2130.md et team/NEXT-Soussia-D.md.
Tu ne modifies que app/ui/ et tests/ui/ ; tout besoin ailleurs va dans REQUESTS-D.md.
1. Correction du journal -> relance automatique de l'analyse ; formulaire unique des 9 champs de la photo -> relance.
   Tests pytest pour les deux.
2. Traduction controle_periode, moments forts dans la trace, panneau de décision (destinataire, révision, ce qui a
   changé, pourquoi périmé), motif de priorité dans la file.
3. Lance l'app (base neuve data-captures) et utilise Claude in Chrome pour enregistrer les 9 captures d'états de la
   section 3 dans captures/ (aucun mot de passe visible) ; vérifie clavier, zoom 150 %, RTL.
4. Écris la liste de clics de la démo dans REQUESTS-D.md.
Après chaque étape : python -m pytest -q. Résume : fait, fichiers, commande, résultat.
```

**Zips :** `scripts\pack.ps1 -Member D` → Saif à **23:00** ; `captures-D.zip` → Ilyes avant 23:30.
