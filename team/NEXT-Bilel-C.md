# Dernière mission — Bilel (C) · à partir de mizan-v1.9 · livraison 01:45 · gel du code 02:15

État 00:55 : ton zip est fusionné, **232 tests verts**, parcours §10 complet avec qwen3 (17–25 s par analyse).
L'intro ne parle plus de la version ✔, l'attente du cabinet finit en `ok=True` ✔. Repars de **mizan-v1.9**.

Note : 7nech t'avait dit de garder `ok=False` « À vérifier par le cabinet ». Tu es passé à `ok=True`
« En attente de la décision du cabinet : ». Saif a fait accepter les deux côté 7nech (test
tests/core/test_cabinet_wait_contract.py). **Ne change plus ce préfixe.**

## 1. Le modèle le jour de la démo (le risque n°1)
Le modèle tourne sur ton laptop. Demain le réseau ESPRIT peut ne pas être là. Teste **maintenant** sur le hotspot
du téléphone :
- ton laptop et celui de Saif sur le même hotspot ; note ta nouvelle IP ;
- ouvre le pare-feu (port 11434) à la nouvelle IP de Saif seulement ;
- `curl http://<ton-ip>:11434/api/tags` depuis le laptop de Saif doit répondre ;
- **préchauffage** : `ollama run qwen3:8b "ok"` 5 min avant le pitch et `OLLAMA_KEEP_ALIVE=2h` pour que le
  premier appel ne soit pas lent ;
- écris dans REQUESTS-C.md la procédure exacte en 5 lignes (commandes Windows), pour Saif.

## 2. Plan B si le modèle tombe pendant la démo
Vérifie que le bandeau « modèle indisponible → revue manuelle » s'affiche et qu'une reprise relance la même
révision. Rien à coder si ça marche déjà : note juste le résultat dans REQUESTS-C.md.

## 3. Chiffres pour le README et le pitch
Dans REQUESTS-C.md, section « README IA » : modèle (qwen3:8b, local via Ollama), ce qui est envoyé (texte des
pièces fictives masqué : matricule, IBAN, téléphone, adresse → jetons), ce qui n'est jamais envoyé (photos sauf
modèle vision local, mots de passe, clés), latence mesurée (moyenne/max par analyse), tokens par dossier, coût
(0 TND en local ; donne l'équivalent si on utilisait une API payante), et le lot 25 paiements (65 s, 0 écart).

## Prompt
```
Tu es Bilel (C). Lis team/NEXT-Bilel-C.md. Tu ne modifies que app/agent/, tests/agent/ et REQUESTS-C.md.
1. Teste le modèle via hotspot et écris la procédure démo en 5 lignes dans REQUESTS-C.md.
2. Vérifie le plan B (modèle coupé → revue manuelle → reprise) et note le résultat.
3. Section « README IA » avec les chiffres mesurés.
python -m pytest -q (tout vert), puis scripts\pack.ps1 -Member C. Envoie le zip à Saif avant 01:45.
```
