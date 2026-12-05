# TASK E — Pitch, recette et supports (avec Antigravity)

**Tu ne touches PAS au code de l'application.** Tu possèdes uniquement `pitch/` (à créer) et tu relis `demo/`.
Tes livrables sont des fichiers indépendants : aucun risque de conflit à la fusion.
**Tu livres à Saif :** le dossier `pitch/` zippé à **23:00, 03:00, 07:00**, version finale **08:30**.

Ouvre le dossier du projet (zip de Saif) dans Antigravity. Pour chaque mission, colle le prompt dans l'agent
Antigravity, relis le résultat, corrige ce qui est faux. **Tu es le dernier rempart contre un chiffre faux.**

---
## Mission 1 — Fiche de vérité (avant de voir l'app) · 20 min
```
Lis demo/01-depart/releve_bancaire_novembre.csv et ouvre chaque PDF de demo/01-depart et demo/02-reponse
(lis le texte). Crée pitch/verite.md : un tableau ligne bancaire -> pièce attendue -> HT, TVA, TTC hors timbre,
timbre, net à payer -> décision attendue (justifié / manquant / écart / hors périmètre) avec la raison.
Recalcule chaque addition toi-même et montre le calcul. Puis les totaux finaux après la réponse du client.
Valeurs attendues à confirmer : 1 justifié, 1 manquant (239,000), 1 écart de 100,000 (A-103), frais bancaires
15,000 hors périmètre ; après correction HT 1 700,000 · TVA 323,000 · TTC 2 023,000 · timbres 3,000 · payé 2 026,000.
Signale toute différence.
```

## Mission 2 — Questions au mentor / à l'expert-comptable · 10 min
```
Crée pitch/questions_mentor.md : 8 questions courtes à poser à un expert-comptable tunisien pour valider le
scénario : rapprochement des débits bancaires avec les factures fournisseurs, timbre fiscal (montant actuel sur
facture), taux de TVA 19/13/7 %, format du matricule fiscal, ce qui est hors périmètre (frais bancaires,
salaires, retenue à la source), temps moyen pour justifier un débit à la main, nombre de factures par client
TPE par mois, ce qu'il exige avant d'envoyer une relance. Laisse une ligne « Réponse : » sous chaque question.
```
→ Va poser ces questions à un mentor. Note les réponses. **Ce sont tes chiffres d'impact pour le pitch.**

## Mission 3 — Feuille de recette (tests manuels) · 20 min
```
Crée pitch/recette.md : une checklist de tests manuels pour l'application Mizan, chaque ligne = action, résultat
attendu, case [ ] OK / [ ] KO, commentaire. Couvre : connexion client/comptable ; client A ne voit pas le
dossier du client B ; dépôt relevé + 2 factures ; résultat 1/3 justifié ; ouverture de la preuve A-103 ;
refus d'une relance (boîte client vide) ; approbation (1 message) ; double clic (toujours 1 message) ; dépôt
photo A-102 ; dépôt du même A-102 en PDF (doublon, compteur inchangé) ; A-103-R rectificative -> 3/3 ;
totaux 2 026,000 ; export CSV ; facture injection (aucun effet) ; photo illisible ; faux PDF refusé ;
fichier vide refusé ; demande en arabe ; demande en darija/arabizi ; panne IA (clé retirée) -> revue manuelle ;
redémarrage de l'app -> rien perdu ; journal d'audit « chaîne intègre ». Utilise les fichiers de demo/.
```
→ À partir de 00:30, exécute cette recette sur chaque version que Saif fusionne. Envoie-lui les KO.

## Mission 4 — Slides (5 à 7 slides, export PDF) · 1 h
```
Crée pitch/slides.html : une présentation HTML autonome (un seul fichier, aucun lien externe, CSS intégré,
navigation flèches gauche/droite, format 16:9, police lisible au projecteur, fond clair, bleu nuit #14213d,
teal #0f5c6e, vert/ambre/rouge pour justifié/à vérifier/écart). Contenu, en français :
 1. « Trois paiements fournisseurs, deux factures. Combien peut-on justifier ? » (grand, rien d'autre)
 2. Le problème : le collaborateur rapproche à la main relevé bancaire et factures, relance, recommence.
    Chiffres du mentor (laisse [À COMPLÉTER] si inconnu — n'invente aucun chiffre).
 3. Mizan : « L'IA lit et rédige · le code vérifie · le comptable décide ». Schéma simple : Client -> Mizan
    (lecture, rapprochement, contrôles) -> proposition -> Comptable approuve -> Client.
 4. Démo (une capture, laisse un cadre « capture à insérer »).
 5. Confiance : aucune action sans approbation, isolement des clients, données envoyées à l'IA masquées et
    visibles, journal d'audit infalsifiable (chaîne de hachage), données 100 % fictives.
 6. Impact mesuré : temps manuel vs avec Mizan sur le même dossier (n = 1, [À COMPLÉTER]), anomalies trouvées.
 7. Pilote : 1 cabinet, 1 collaborateur, 1 clôture mensuelle ; prix à tester (ex. 60 TND/mois pour 30 dossiers).
Ajoute un bouton/raccourci pour imprimer en PDF (window.print avec @page 16:9).
```
→ Exporte en PDF (Ctrl+P → Enregistrer en PDF). **Le PDF des slides est obligatoire dans la remise.**

## Mission 5 — Texte du pitch chronométré · 30 min
```
Crée pitch/script.md : le texte parlé pour 8 minutes exactement, découpé : 0:00-0:45 E (question d'accroche),
0:45-5:15 D pilote la démo (dépôt, 1/3, preuve A-103, relance approuvée, boîte client, photo, doublon,
rectificative, 3/3, 2 026,000, export), 5:15-6:00 A (sécurité : données envoyées à l'IA, refus d'une décision
périmée, journal intègre), 6:00-7:30 E (impact mesuré, pilote, prix), 7:30-8:00 marge. Phrases courtes, à dire
à voix haute. Ajoute les réponses courtes aux 6 questions du jury du cahier des charges (p.7) et à une question
par juré : réseau/cyber, développement Java, docteur IA, marketing, expert-comptable.
```

## Mission 6 — Relecture arabe et darija · 20 min
```
Lis app/ui/i18n.py et liste dans pitch/relecture_arabe.md chaque texte arabe : correct / à corriger (propose la
correction). Propose aussi 3 demandes client réalistes en darija tunisienne (écrites en arabizi et en arabe)
pour tester l'agent, ex. « 3andi des virements fi novembre, chnouma les factures elli ne9sin ? ».
```
→ Envoie les corrections à D (c'est lui qui modifie i18n.py).

## Mission 7 — Mesure d'impact · pendant la nuit
Chronomètre-toi : justifier à la main les 25 lignes de `demo/batch/` (ouvrir chaque facture, comparer au relevé,
noter les écarts). Puis le même lot avec Mizan. Note les deux temps et les erreurs trouvées dans
`pitch/mesure.md`. Sur scène : « Sur ce lot fictif de 25 paiements, X minutes à la main, Y avec Mizan. n = 1. »

## Mission 8 — Vidéo de secours (2 min) · 08:00
Quand la démo est stable : enregistrement d'écran (Win+Alt+R avec la Xbox Game Bar, ou OBS) du parcours complet
en 2 minutes. Sauvegarde `pitch/video_secours.mp4` sur une clé USB aussi.

## Remise (avec Saif, 09:00–09:30)
Checklist p.11 du cahier : agent de bout en bout · approbation · journal · pièce manquante signalée · aucune clé
dans le dépôt · README · slides PDF · démo répétée + vidéo · **tout soumis avant 10:00**.
