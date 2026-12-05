# Architecture & security (for README and the network/cyber jurors)

```
 Navigateur (client / comptable)
        │  HTTP 127.0.0.1:8000 · cookie de session signé (HttpOnly, SameSite=Lax) · CSRF · CSP 'self'
        v
 FastAPI (un seul processus, une seule origine)
   app/ui       pages Jinja ─┐
   app/dossiers API + règles ─┼─> SQLite (data/mizan.sqlite3)      ← dossiers, champs, décisions, journal chaîné
   app/agent    boucle IA  ──┘   Fichiers privés (data/uploads/<id aléatoire>)  ← jamais servis directement
        │
        └── HTTP, hotspot privé ──> Ollama (laptop de C, port 11434 ouvert à la seule IP de Saif)
                                    modèle local qwen3:8b : texte de factures FICTIVES, identifiants masqués
                                    (MF, RIB, tél., adresse) — visible sur /cabinet/sent-data. Aucun flux Internet.
            (option par .env : API compatible OpenAI type Gemini, ou API Claude — même code, llm.py)
```

| Threat | Control | Proof |
|---|---|---|
| Client reads another client's file | `load_case_for` on every route, identical 404 | `tests/core/test_security.py` |
| Agent sends something alone | agent has no send/export tool; only `decide()` by an accountant writes Message/Export | `tests/dossiers/test_flow.py` |
| Double click / race | compare-and-set on proposal status + UNIQUE(message.proposal_id) | test approve twice → 1 message |
| Approving outdated content | proposal bound to revision + content hash; any new document makes it stale (409) | test stale |
| Prompt injection in a PDF | document text = data; closed tool list validated server-side; human approval | demo/tests/Facture_A-201_injection.pdf |
| Malicious upload | magic-byte type check, size/page/pixel limits, random storage name, outside static dir | test fake PDF |
| CSRF / XSS | CSRF token on all mutations, Jinja autoescape, strict CSP, no inline script | test no-CSRF → 403 |
| Password theft | PBKDF2-SHA256 240k + salt, login rate limit, random demo passwords not in Git | |
| Log tampering | hash-chained audit log, `verify_chain()` | test tamper → broken_at_seq |
| CSV formula injection | prefix `'` on `= + - @` | export.py |
| Secrets leak | `.env` git-ignored, `.env.example` empty, no document text in logs | `git grep` before submit |

Limits we state honestly: local demo over HTTP on 127.0.0.1 and a private hotspot (HTTPS/VPN in a pilot); Ollama has no auth (firewall restricted to one IP); audit chain can be
fully recomputed by a DB admin (anchor the last hash externally in a pilot); format check of the matricule fiscal
does not prove the supplier exists; real-data pilot needs hosting/processing review with the firm (loi organique
2004-63, INPDP).
