# Mission suivante — Ilyes (E · métier, tests, pitch) · à partir de mizan-v1.6 · livraison 00:00

Ton pitch est fusionné (plus de liens locaux, étape journal présente). **Le parcours complet du cahier passe avec le
vrai modèle** : les chiffres mesurés sont dans `team/ETAT-2130.md` — utilise-les, avec leur source.
Tu possèdes `pitch/`. Repars de **mizan-v1.6**.

## 1. Mettre les vrais chiffres (faits mesurés ≠ objectifs, toujours n = 1)
- Parcours complet : **6 analyses de 18 à 22 s** (laptop de Saif, modèle sur le laptop de Bilel, Wi-Fi) ;
  mesures de Bilel en local : 23–44 s ; période ambiguë 9 s ; modèle coupé → revue manuelle en ~5 s.
- **163 tests automatiques** verts (v1.6).
- Essais réels réussis : injection dans un PDF (0 effet), deux factures ambiguës (revue, pas de choix au hasard),
  facture hors période, photo floue, arabe, anglais, darija ×3 (`REQUESTS-C.md` §2).
- Résultat métier : 1/3 → relance → 2/3 → doublon sans effet → 3/3 avec écart journal ouvert → journal v2 →
  synthèse **2 026,000 TND** (vérifie chaque chiffre contre `pitch/verite.md`).
- Coût : modèle local (Ollama) = **0 TND d'API** ; Bilel t'envoie les tokens par dossier → ajoute l'équivalent API
  payante (tokens × tarif public, source citée). Prix pilote 60 TND/mois pour 30 dossiers = « exemple à discuter ».

## 2. Le chrono (TOI, avec un chronomètre — c'est le chiffre « impact », 20 points)
1. **Manuel** maintenant : le dossier de 3 paiements (`demo/01-depart` + `02-reponse`) à la main avec Excel, de
   l'ouverture des pièces au brouillon de relance vérifié. Note la durée exacte.
2. **Assisté** vers 00:30 sur le laptop de Saif (vrai modèle) : même dossier, même point d'arrivée.
3. Dans `mesure.md` et la slide : les deux durées, **n = 1**, effet d'apprentissage possible (tu connais déjà le dossier).
   Remplace les `[À COMPLÉTER]` par des mesures réelles ou supprime la ligne — jamais une valeur inventée.

## 3. Captures → slides
Tu reçois `captures-C.zip` (Bilel, vrai modèle : revue 1/3, trace, décision, boîte client, 2/3, 3/3 + journal,
synthèse, données envoyées, sécurité) et `captures-D.zip` (Soussia : états vide / en cours / modèle indisponible /
photo illisible / décision périmée / succès, arabe RTL, mobile). Mets-les dans `pitch/captures/` et dans
`slides.html` (liens relatifs `captures/...`). Puis demande à ton Claude d'ouvrir `pitch/slides.html` avec
**Claude in Chrome**, de vérifier chaque slide en 1920×1080 (lisible au fond de la salle, rien qui déborde) et de
regénérer `pitch/slides.pdf` (impression PDF, paysage, sans marges).

## 4. Scène (cahier §10) et questions
- Script minuté : toi 45 s (les 3 paiements) → Soussia 4 min 30 (démo) → Saif 45 s (données envoyées + décision
  périmée refusée) → toi 1 min 30 (mesure + pilote) → 30 s de marge. Aligne-le sur la liste de clics de Soussia
  (`REQUESTS-D.md` « Démo »).
- `questions_mentor.md` : fais confirmer au mentor les règles (TVA 19/13/7 %, timbre 1,000, périmètre fournisseurs)
  et note sa réponse.
- Fiche questions : 7nech transactions · Bilel limites de lecture / changement de plan · Soussia revue ·
  Saif droits · toi valeur comptable. 2 phrases max par réponse.
- **Répétition chronométrée** à 01:00 avec toute l'équipe (2 passages).
- **Vidéo de secours 2 min** vers 02:30 sur le laptop de Saif (Win+Alt+R, Xbox Game Bar) : parcours 1/3 → 3/3.

## Prompt à coller dans Claude Code (ou Antigravity)
```
Tu es Ilyes (E, pitch) du projet Mizan. Lis CLAUDE.md, team/ETAT-2130.md, REQUESTS-C.md et team/NEXT-Ilyes-E.md.
Tu ne modifies que pitch/.
1. Mets dans script.md, mesure.md et slides.html les faits mesurés de ETAT-2130.md avec leur source et « n = 1 » ;
   aucune valeur inventée : un [À COMPLÉTER] reste tant que je n'ai pas chronométré.
2. Quand je te donne mes deux chronos, calcule le gain et mets-le à jour partout.
3. Intègre les captures de pitch/captures/ dans slides.html (liens relatifs), puis utilise Claude in Chrome pour
   vérifier chaque slide en 1920x1080 et regénérer pitch/slides.pdf.
4. Aligne le script minuté (8 min) sur la liste de clics de Soussia et prépare la fiche questions par personne.
Résume : fait, fichiers, ce qui reste à mesurer.
```

**Zip :** le dossier `pitch/` zippé → Saif à **00:00** (puis après la répétition de 01:00).
