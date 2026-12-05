# Mission suivante — Soussia (D · interface) · à partir de mizan-v1.3

**Repars de `mizan-v1.3.zip`.** Tu possèdes `app/ui/` et `tests/ui/`.

## Ce qui est validé (testé dans Chrome par Saif)
Approuver / Refuser, statut client en 4 étapes, message reçu, arabe RTL, journal d'audit, page sécurité, file des
dossiers : tout marche. L'agent réel est fusionné (Bilel) : les vrais compteurs 1/3 et l'écart 100 apparaissent.

## Livraison 22:00
1. Le message vert affiche « ✓ ✓ » : enlève une des deux coches.
2. **Trace en direct** pendant l'analyse : Bilel enregistre chaque étape dès qu'elle finit ; pendant `analyzing`,
   la page se rafraîchit et montre les étapes qui arrivent (« Lecture de Facture_A-103… », « Écart trouvé… »).
   C'est ce que le jury regarde pendant les ~25 s d'analyse.
3. Noms d'outils de Bilel à traduire dans la trace : `read_documents, classify_scope, extract_invoice,
   resolve_versions, understand_request, list_bank_lines, find_candidates, link, get_alerts, propose_reminder,
   propose_summary, propose_clarification, security_alert, outil_refuse, reponse_sans_outil, complete_par_regle`
   (+ bientôt `read_journal`, `check_journal`).
4. **Captures pour Ilyes (slide 4)** : revue « 1 paiement justifié sur 3 » avec l'écart de 100 TND en rouge et la
   preuve A-103 à droite ; puis l'écran 3/3. Envoie-les à Ilyes.

## Livraison 00:30 — journal Excel (contrat : `docs/CONTRACT.md` §6)
1. Tableau **Banque / Journal / Pièce / Résultat** (le cahier demande les trois sources côte à côte).
2. **Deuxième compteur séparé** « écarts du journal » à côté de « X paiements justifiés sur 3 ».
   À 3/3 avec le journal v1, l'écran doit montrer : 3/3 justifiés **et** 1 écart journal ouvert.
3. Clic sur une cellule journal → panneau preuve : feuille + cellule (ex. « Achats novembre · D4 ») + valeur lue.
4. Formulaire comptable « Corriger la ligne du journal » (montant + motif obligatoire) → l'original reste visible,
   barré. Route de 7nech : `POST /api/cases/{id}/journal/{line_id}/correction` (ou une route UI qui appelle
   `app.dossiers.journal.correct_journal_line`).
5. Côté client : aucune ligne journal interne, seulement les messages approuvés.

## Répétition (tu conduis la démo : 4 min 30)
Déroulé : dépôt → 1/3 + écart 100 → relance approuvée → photo/PDF A-102 → rectificatif A-103 → 3/3 mais écart
journal → journal v2 → synthèse. **Prépare 3 phrases à dire pendant chaque analyse** (≈ 25 s). Teste le mode
projecteur (A+) sur le laptop de Saif.

## Prompt à coller dans Claude Code
```
Tu es Soussia (D, interface) du projet Mizan. Lis CLAUDE.md, docs/CONTRACT.md (§6 journal), docs/DESIGN.md et
team/NEXT-Soussia-D.md. Tu ne modifies que app/ui/ et tests/ui/. Fais la partie 22:00 (double coche, trace en
direct pendant l'analyse, traductions des outils), puis la partie 00:30 (colonne Journal, compteur séparé des
écarts du journal, preuve feuille+cellule, correction avec motif). Garde CSP stricte : pas de style ni script inline.
Après chaque étape : python -m pytest -q et vérifie dans le navigateur. Résume : fait, fichiers, résultat.
```

**Zip :** `scripts\pack.ps1 -Member D` → à Saif à **22:00** puis **00:30**.
