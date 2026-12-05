# Dernière mission — 7nech (B) · à partir de mizan-v1.9 · livraison 01:45 · gel du code 02:15

État 00:55 : tes 3 points sont fusionnés. **232 tests verts**, parcours §10 complet avec le vrai modèle (qwen3) :
1/3 → refus → approuver ×2 (200/409, 1 message) → photo → 2/3 → PDF 2/3 → A-103-R → confirmer → 3/3 + journal
ouvert → journal v2 → synthèse 2 026,000 → export vérifié → done. Repars de **mizan-v1.9**.

**Une correction de Saif dans ton service.py (déjà dans la v1.9, garde-la)** : Bilel a changé son retour « rien à
demander au client » en `ok=True` + `error` commençant par « En attente de la décision du cabinet : ». Ton
`cabinet_waiting_reason` n'acceptait que l'ancien `ok=False` « À vérifier par le cabinet » → une photo à saisir
tombait en `manual_review`. Maintenant `CABINET_PREFIXES` accepte les deux. Test : tests/core/test_cabinet_wait_contract.py.

## 1. Décisions de Saif sur l'export
> ⚠ Saif doit confirmer avant l'envoi de ce fichier. Recommandation retenue ci-dessous.
- **Export côté client : OUI.** Sami peut télécharger l'export **approuvé** de son seul dossier
  (GET /cases/{id}/exports/{e}). Export non approuvé → 404 ; dossier d'un autre client (Leila) → 404 (comme load_case_for).
  L'audit enregistre le téléchargement (acteur, export, sans contenu).
- **`export_allowed` : règle STRICTE.** Une synthèse approuvée est obligatoire, et elle doit être plus récente que la
  dernière révision du dossier. Sans synthèse approuvée → 409 « Export bloqué : synthèse non approuvée ».
- Tests : Sami 200 (approuvé), Sami 404 (non approuvé), Leila 404, export avant synthèse → 409, après nouvelle pièce → 409.
- Mets à jour la ligne export dans REQUESTS-B.md (Saif reporte dans le CONTRACT).

## 2. Table « recette » pour le README
Dans REQUESTS-B.md, section « README recette » : une table **Test du cahier → test pytest qui le prouve → résultat**
pour : double clic → 1 effet ; décision périmée → 409 ; refus sans effet ; doublon photo/PDF sans impact ;
rectificatif soumis à décision ; journal corrigé → 3 lignes, 2 026,000 ; export réimporté ; isolation clients ;
redémarrage. Saif la copie telle quelle dans le README.

## Prompt
```
Tu es 7nech (B). Lis team/NEXT-7nech-B.md. Tu ne modifies que app/dossiers/, tests/dossiers/ et REQUESTS-B.md.
1. Export côté client (approuvé, son dossier seulement, sinon 404) + export_allowed strict, avec les tests listés.
2. Table « README recette » dans REQUESTS-B.md.
Lance python -m pytest -q (tout vert, 232+), puis scripts\pack.ps1 -Member B. Envoie le zip à Saif avant 01:45.
```
