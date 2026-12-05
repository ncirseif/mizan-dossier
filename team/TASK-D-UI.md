# TASK D — Interface : portail client et écran du comptable

**Tu possèdes :** `app/ui/` (routes, templates, static, i18n) et `tests/ui/`. **Rien d'autre.**
**Tu livres :** un zip à Saif à **22:00, 00:30, 03:00, 05:30**. Tu pilotes la démo sur scène.

## Installation (10 min)
1. Dézippe `mizan-vX.zip`, terminal PowerShell dans le dossier.
2. `py -3.12 -m venv .venv ; .\.venv\Scripts\Activate.ps1 ; python -m pip install -r requirements.txt`
3. `python -m app.seed_demo` (note les mots de passe affichés) · `python -m uvicorn app.main:app --port 8000`
4. Connecte-toi en `sami` (client) dans un navigateur et `expert` (comptable) dans une fenêtre privée.
5. Lance `claude` dans le dossier, colle le prompt.

## Prompt à coller dans Claude Code
```
Tu es le développeur D du projet Mizan (hackathon, remise demain 10h). Lis CLAUDE.md, docs/CONTRACT.md,
docs/DESIGN.md et team/TASK-D-UI.md. Tu ne modifies QUE app/ui/ et tests/ui/. Besoin d'un changement ailleurs
-> REQUESTS-D.md. Les pages existent déjà en version de base (Jinja + mizan.css + mizan.js) et appellent
app.dossiers.service. Garde : CSRF sur chaque formulaire POST, load_case_for() dans chaque route, aucun CDN
externe (CSP 'self'), l'appli doit marcher sans JavaScript. Pas de framework front : Jinja + CSS + JS léger.

Améliore dans cet ordre, en vérifiant chaque écran dans le navigateur avec les fichiers de demo/ :

1. Écran de revue comptable (cabinet_case.html), le plus important, lisible au vidéoprojecteur :
   - en haut : « 1 paiement justifié sur 3 » en très gros + compteurs séparés manquant / écart / à vérifier ;
   - tableau Banque | Pièce | Résultat aligné, montants à droite en chiffres tabulaires ;
   - clic sur une ligne -> panneau droit : la pièce (PDF en iframe ou photo), les champs lus avec leur citation
     (« p.1 — TOTAL A REGLER 696,000 TND ») et le calcul « 500,000 + 95,000 = 595,000 ≠ 695,000 » en rouge ;
   - la proposition : destinataire, révision, empreinte, texte modifiable, Approuver / Refuser (motif obligatoire) ;
     une proposition périmée s'affiche barrée avec « le dossier a changé, rechargez » ;
   - la trace de l'agent : outil -> observation -> décision suivante, lisible par un non-technicien
     (traduis les noms d'outils en phrases : extract_invoice -> « Lecture de la facture »).
2. Comparaison de versions : quand une facture rectificative remplace l'ancienne, afficher ancien montant /
   nouveau montant / conséquence (« écart résolu »).
3. Portail client (mobile d'abord) : demande libre, dépôt PDF/CSV/photo (accept + capture caméra), barre des
   4 états du cahier (Reçu -> En attente de validation -> En attente de pièces -> Terminé), boîte de messages,
   erreurs de dépôt lisibles. Le client ne voit jamais de brouillon non approuvé.
4. File du cabinet : priorité, motif, compteur ✓/total, statut ; actualisation auto pendant l'analyse.
5. États à dessiner : vide, analyse en cours (spinner + auto-refresh), IA indisponible -> « revue manuelle »,
   photo illisible -> « copie plus lisible demandée », décision périmée, succès.
6. Langues : complète app/ui/i18n.py pour FR/AR/EN sur TOUS les libellés visibles ; arabe en RTL
   (dir="rtl" déjà géré), montants et références lisibles dans les deux sens.
7. Mode projecteur (bouton A+) testé ; contraste AA ; focus clavier visible ; couleur TOUJOURS accompagnée
   d'un mot ou symbole.
8. tests/ui/ : un test par page (200 pour le bon rôle, redirection/403/404 pour les autres).

Après chaque étape : python -m pytest -q. Résume : écrans changés, fichiers, captures à faire, limites.
```

## Ta checklist
- [ ] Revue comptable : compteur géant, tableau aligné, preuve à droite, calcul en rouge
- [ ] Approuver / Refuser / Périmée bien visibles
- [ ] Trace de l'agent en phrases simples
- [ ] Diff ancienne / nouvelle version de A-103
- [ ] Portail client mobile + 4 états + boîte vide puis message
- [ ] FR / AR (RTL) / EN complets
- [ ] Mode projecteur testé sur le laptop de Saif
- [ ] tests/ui verts

## Livrer
`powershell -ExecutionPolicy Bypass -File scripts\pack.ps1 -Member D` → zip dans `dist/` → Saif.

## Sur scène (toi aux commandes)
Fenêtre 1 = client `sami`, fenêtre 2 = comptable `expert`, côte à côte. Zoom navigateur 125 %. Répète le
parcours complet 3 fois avant 9h. Ne jamais taper un mot de passe devant le jury : connecte-toi avant.
