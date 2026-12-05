# TASK A — Saif : intégration, sécurité, fusion, laptop de démo

**Tu possèdes :** `app/core/`, `app/main.py`, `app/seed_demo.py`, `tests/core/`, `docs/`, `CLAUDE.md`,
`requirements.txt`, `scripts/`, README. **Tu fusionnes** les zips de B, C, D, E sur TON laptop (= laptop du pitch).

## Déjà fait (socle v0)
App FastAPI qui démarre, 3 comptes fictifs, isolement des clients (404 uniforme), CSRF, mots de passe hachés,
en-têtes de sécurité (CSP), dépôt de fichiers validé (type réel, taille, pages), journal d'audit chaîné,
décision transactionnelle (double clic = 1 message), stub d'agent, écrans de base, 15 tests verts, fichiers de démo.

## Planning
| Heure | Toi |
|---|---|
| maintenant | Envoie `dist/mizan-v0.1.zip` + le bon `team/TASK-*.md` à chacun. L'IA = **Ollama sur le laptop de C** (gratuit) : rien à acheter. Installe aussi Ollama + `qwen3:8b` sur TON laptop = plan B si le laptop de C lâche. |
| → 22:00 | Prompt A ci-dessous. Pendant ce temps : réponds aux REQUESTS-*.md. |
| 22:00 | Fusion 1 (B, C, D). Tests. Parcours complet dans le navigateur. Renvoie `mizan-v1.zip` à tous. |
| 00:30 | Fusion 2 → **le parcours complet doit marcher** (dépôt → 1/3 → relance approuvée → réponse → 3/3). |
| 02:00 | Si le parcours ne marche pas : **toute l'équipe arrête les bonus et répare.** |
| 03:00 | Fusion 3 (photo, doublon, export, langues). |
| 05:30 | Fusion 4 = dernière fonctionnalité. Recette complète avec E. |
| 06:00 | **Gel.** Seulement des corrections. README, GitHub, répétition. |
| 09:30 | Soumission (lien GitHub testé depuis un autre compte, slides PDF, vidéo). |

## Le modèle IA tourne sur le laptop de C (démo)
1. Active **Point d'accès mobile** sur ton laptop (Paramètres → Réseau). C s'y connecte (le Wi-Fi de la salle
   bloque souvent les échanges entre laptops). Note ton IP : `ipconfig` (souvent 192.168.137.1) et donne-la à C.
2. C ouvre Ollama à TON IP seulement (voir TASK-C §4) et te donne la sienne (ex. 192.168.137.50).
3. Dans TON `.env` : `MIZAN_LLM_BASE_URL=http://192.168.137.50:11434/v1` et `MIZAN_MODEL=qwen3:8b`
   (ou le modèle choisi par C). Redémarre l'app.
4. Vérifie : `curl http://192.168.137.50:11434/api/tags` puis `python scripts/check_llm.py` → `[2] ... OK`.
   Fais-le après chaque fusion et 10 min avant le pitch.
5. **Plan B** (laptop de C en panne / réseau) : `MIZAN_LLM_BASE_URL=http://127.0.0.1:11434/v1` avec Ollama sur ton
   laptop (RTX 3060 6 Go → qwen3:8b). Plan C : Gemini gratuit (`.env.example`). Plan D : sans modèle, l'appli
   passe en « revue manuelle » sans planter + vidéo de secours.

## Fusionner un zip (2 min)
```
powershell -ExecutionPolicy Bypass -File scripts\merge.ps1 -Zip C:\chemin\mizan-B-2200.zip -Member B
```
Le script vérifie que le zip ne contient QUE les dossiers du membre, sauvegarde l'état actuel, copie, lance
`pytest`. En cas d'échec : `git checkout -- .` revient à l'état d'avant (le script fait un commit avant chaque fusion).
Puis : `powershell -ExecutionPolicy Bypass -File scripts\pack.ps1 -Member ALL` → `dist/mizan-vN.zip` à renvoyer.

## Prompt pour TA session Claude Code (après l'envoi du v0)
```
Tu es A (intégration et sécurité) du projet Mizan. Lis CLAUDE.md, docs/CONTRACT.md, docs/ARCHITECTURE.md et
team/TASK-A-Saif.md. Tu possèdes app/core/, app/main.py, app/seed_demo.py, tests/core/, docs/, scripts/, README.
Ne modifie pas app/dossiers, app/agent, app/ui (ils arrivent par zip). Dans l'ordre :
1. Lis les fichiers REQUESTS-*.md éventuels et applique les changements de contrat demandés (models.py,
   contracts.py) en gardant la compatibilité ; mets à jour docs/CONTRACT.md.
2. Écris README.md final : démarrage pas à pas (Windows), architecture (schéma texte des flux navigateur ->
   FastAPI -> SQLite / fichiers privés / API Claude), services IA utilisés et données transmises (masquées),
   protection des données, où le comptable valide, comptes de démo, limites honnêtes.
3. Ajoute des tests de sécurité : export inaccessible au client, preview d'un document d'un autre dossier,
   session expirée, fichier trop gros, CSV avec formule, journal non modifiable via l'API.
4. Ajoute une page /cabinet/security (comptable) qui affiche la preuve en direct : vérification de la chaîne
   d'audit, liste des services externes contactés, nombre d'appels IA, et un bouton « simuler une altération »
   qui modifie une COPIE de la base de test et montre la chaîne rompue (jamais la vraie base).
5. Vérifie le démarrage à froid sur ce laptop : nouvelle base, seed, parcours complet, redémarrage, rien perdu.
Après chaque étape : python -m pytest -q. Résume : fait, fichiers, commande, résultat.
```

## Tes réponses au jury (réseau / cyber)
- **Qui parle à qui ?** Navigateur ⇄ FastAPI (127.0.0.1) ⇄ SQLite + dossier privé. Seul autre flux : FastAPI ⇄
  Ollama sur le laptop de C, **sur le hotspot privé de l'équipe, port 11434 ouvert à ta seule IP** : aucune donnée
  ne part sur Internet. Texte des factures fictives, identifiants masqués. Montre /cabinet/sent-data.
- **Ollama n'a pas de mot de passe ?** Exact : d'où le pare-feu limité à une IP + réseau privé. En production :
  modèle sur le serveur du cabinet ou tunnel VPN/TLS.
- **Un client peut-il voir un autre client ?** Non : contrôle serveur sur chaque route, 404 uniforme (montre le test).
- **Qui peut envoyer / exporter ?** Seul un comptable connecté, via une décision serveur liée au contenu
  (empreinte), à la révision et au destinataire. L'IA n'a aucun outil d'envoi.
- **Et si on modifie la base ?** Journal chaîné par hachage : la vérification indique l'événement altéré.
  Limite : une réécriture complète est possible pour un administrateur → en pilote, ancrage externe du dernier hash.
- **En production ?** HTTPS (reverse proxy), secrets dans un coffre, hébergement à valider avec le cabinet
  (loi organique 2004-63, INPDP), sauvegardes chiffrées.
