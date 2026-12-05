# Mizan Dossier ⚖ ميزان

**INSIGHT 2.0 — ESPRIM Monastir, 5–6 décembre 2026.** Agent IA pour cabinet comptable tunisien.

> « Trois paiements fournisseurs, deux factures. Combien peut-on justifier ? »

Mizan rapproche les **débits du relevé bancaire** d'un client avec ses **factures fournisseurs** (PDF ou photo),
trouve la pièce manquante et l'erreur de calcul, prépare **une seule relance précise**, et **attend l'approbation
du comptable** avant que quoi que ce soit n'atteigne le client. Quand le client répond, l'agent reprend le même
dossier, compare les versions et propose la synthèse. *L'IA lit et rédige · le code vérifie · le comptable décide.*

## Démarrer (Windows, Python 3.12 64-bit)
```powershell
py -3.12 -m venv .venv ; .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
copy .env.example .env          # modèle : Ollama local par défaut (winget install Ollama.Ollama ; ollama pull qwen3:8b)
python -m app.seed_demo         # comptes fictifs : sami (client), leila (cliente), expert (comptable)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Ouvrir http://127.0.0.1:8000 · mots de passe dans `data/demo_credentials.txt` (non versionné).
Tests : `python -m pytest -q` · Fichiers de démo : `python scripts/make_demo_files.py` → `demo/`.

## Où le comptable valide
Écran **Cabinet → dossier → Proposition de l'agent** : il lit le message, peut le modifier, puis *Approuver et
envoyer* ou *Refuser* (motif obligatoire). Aucune relance, réponse ou export ne quitte le cabinet sans cette
décision, vérifiée côté serveur (rôle, révision du dossier, empreinte du contenu, destinataire).

## Architecture, IA et données
Voir [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Résumé : FastAPI + SQLite + fichiers privés sur le laptop. Le modèle
d'IA est **local** : Ollama (`qwen3:8b`) sur un laptop de l'équipe, joint par un réseau privé, port ouvert à une
seule IP — **aucune donnée ne part sur Internet**. Les identifiants (matricule, RIB, téléphone, adresse) sont
masqués avant l'envoi au modèle ; le contenu exact est visible sur `/cabinet/sent-data`. Le même code accepte une
API compatible OpenAI (ex. Gemini) ou l'API Claude en changeant le `.env`. Journal d'audit chaîné par hachage (`/cabinet/cases/<id>/audit`).

## Données
100 % fictives (entreprises « Démo », matricules en 999xxxx). Aucune clé ni mot de passe dans le dépôt.

## Équipe
A — intégration & sécurité · B — règles métier & validation · C — agent IA · D — interface · E — métier, recette & pitch.
