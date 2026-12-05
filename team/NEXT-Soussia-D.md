# Dernière mission — Soussia (D) · à partir de mizan-v1.9 · livraison 01:45 · gel du code 02:15

État 00:55 : ton zip est fusionné, **232 tests verts**. Ta recette 16/16 et le bandeau « Confirmer la version »
sont dans la v1.9. Repars de **mizan-v1.9**. Tu conduis la démo (4 min 30) : c'est ta priorité.

## 1. Un état à vérifier : photo à saisir, rien à demander au client
Nouveau depuis la v1.9 : quand la seule action restante est la saisie d'une photo par le cabinet, le dossier est en
`waiting_validation` **sans proposition**, avec `status_reason` = « photo à saisir par le cabinet ». Vérifie que la
revue affiche ce motif + le formulaire de saisie (comme pour « Version à confirmer »), et pas un bloc
« Proposition » vide. Un test dans tests/ui.

## 2. Export côté client (si Saif valide la décision de 7nech)
Sami pourra télécharger l'export **approuvé** de son dossier. Ajoute le lien dans le portail client seulement quand
un export approuvé existe. Si 7nech n'a pas encore livré, fais le lien derrière `_b(...)` comme d'habitude.

## 3. Répétition de la démo
Rejoue ta liste de clics (REQUESTS-D.md « Démo ») 2 fois avec un chrono, sur une base neuve
(`python -m app.seed_demo --reset`). Note le temps réel de chaque passage et ce qui a accroché. Projecteur : zoom
150 %, pas de barre de défilement horizontale.

## Prompt
```
Tu es Soussia (D). Lis team/NEXT-Soussia-D.md. Tu ne modifies que app/ui/, tests/ui/ et REQUESTS-D.md.
1. État « photo à saisir par le cabinet » sans proposition : motif + formulaire, avec un test.
2. Lien de téléchargement de l'export approuvé côté client (derrière _b si la fonction de 7nech manque).
python -m pytest -q (tout vert), puis scripts\pack.ps1 -Member D. Envoie le zip à Saif avant 01:45.
Ensuite : répétition chronométrée ×2 et notes dans REQUESTS-D.md.
```
