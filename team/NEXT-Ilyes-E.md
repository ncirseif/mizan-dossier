# Mission suivante — Ilyes (E · métier, recette et pitch) · à partir de mizan-v1.3

**Repars de `mizan-v1.3.zip`.** Tu ne modifies que `pitch/`. Zip : **seulement le dossier `pitch/`**
(`scripts\pack.ps1 -Member E`). **Plus jamais de liens `file:///c:/Users/...`** : Saif les a remplacés par des
chemins relatifs (`../demo/...`) car ils montraient ton nom d'utilisateur sur GitHub.

## Ce qui est validé
Slides propres (7), fiche de vérité exacte, mesures honnêtes en « [À COMPLÉTER] ». Merci.

## Résultat réel à connaître (test du vrai modèle de Bilel sur le laptop de Saif)
1/3 → relance qui cite 239,000 et l'écart de 100,000 → réponse client → 3/3 → synthèse, total payé 2 026,000 TND.
Durée actuelle : ~60 s par analyse (Bilel vise < 25 s avant 22:00). **N'écris pas de chiffre de latence avant sa
mesure finale.**

## Livraison 23:00 (Antigravity)
1. **Slide 2** : les deux « [À COMPLÉTER] » → pose les questions de `pitch/questions_mentor.md` au mentor /
   expert-comptable. Sans réponse : « à confirmer avec le cabinet pilote », jamais un chiffre inventé.
2. **Slide 6** : chronomètre-toi MAINTENANT à la main sur `demo/batch/` (25 lignes) → `pitch/mesure.md`.
   Le temps « avec Mizan » se mesurera sur le laptop de Saif quand Bilel aura accéléré l'agent.
3. **script.md, question marketing** : remplace « coût marginal quasi nul » par « pas de coût d'API ; il faut un
   poste avec GPU au cabinet (ou un serveur partagé) et le support, qu'on déduit du prix pour calculer la marge ».
4. **Slide 4** : insère les captures que Soussia t'envoie (1/3 avec l'écart 100 TND, puis 3/3).
5. **Ajoute dans le script et la recette l'étape journal Excel** (cahier §2) : à 3/3, l'écart du journal (696 vs
   596) reste ouvert → l'agent demande le journal corrigé → journal v2 → synthèse. Fichiers :
   `demo/01-depart/journal_achats_novembre.xlsx`, `demo/02-reponse/journal_achats_novembre_v2.xlsx`.
6. **Deux moments forts pour le docteur en IA** (à mettre dans le script, partie de Bilel/Soussia) :
   « le serveur a refusé que l'IA propose la relance trop tôt » et « le serveur a rejeté un texte de l'IA qui
   contenait [Nom] et a utilisé le gabarit ».

## Livraison 03:00 puis 07:00
- `recette.md` : coche chaque test réellement passé sur le laptop de Saif (avec l'heure et le commit).
- Répétition chronométrée 8 min avec Saif, Soussia, Bilel, 7nech ; ajuste le script.
- **08:00 : vidéo de secours** de 2 minutes (Win+Alt+R) du parcours complet, sauvée aussi sur clé USB.
- **08:30 : dernier zip** (slides.pdf final).

## Prompt Antigravity
```
Je suis Ilyes, responsable pitch du projet Mizan. Lis team/NEXT-Ilyes-E.md, pitch/script.md, pitch/slides.html,
pitch/recette.md et pitch/mesure.md. Applique les points 1 à 6 de la « Livraison 23:00 » sans inventer aucun
chiffre : garde « [À COMPLÉTER] » pour toute mesure non faite. N'utilise que des liens relatifs (../demo/...).
Exporte ensuite slides.html en PDF 16:9 (pitch/slides.pdf).
```
