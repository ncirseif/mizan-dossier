# C (agent) — last mission (NEXT-Bilel-C, 6 Dec 2026, 01:45 delivery) — no code change in app/agent

Base: v1.8 + mizan-C-0009 (latest zip; no v1.9 here). `app/agent/` and `tests/agent/` are unchanged since 0009.
`python -m pytest -q` → 219 passed, 2 failed (the same 2 from D's `tests/ui`, B's new rule; all of `tests/agent` green).

## 1. Demo procedure — the model on the phone hotspot (for Saif)
Checked now on this laptop: Ollama listens on `0.0.0.0:11434` (a call from this laptop to its own LAN IP answers 200:
this proves the listener, not that another laptop gets through), `OLLAMA_KEEP_ALIVE=-1` (model stays loaded forever,
better than 2h: `ollama ps` → UNTIL Forever), sleep on mains = never. Firewall: rule « Ollama Mizan » (port 11434, only
Saif's IP, Domain/Private/Public). A hotspot network is **Public** (Esprit is Public too) and there is no Block rule
for Ollama. ⚠ BUT Windows also has two automatic program rules « ollama.exe » **Allow, Public, any remote IP**
(TCP+UDP). Today anyone on the same Wi-Fi can reach the model, not only Saif. For the hotspot that only helps
reachability. To really restrict it (admin): `Get-NetFirewallRule -DisplayName ollama.exe | Disable-NetFirewallRule`
(then step 2 below is the only door). **Not yet tried on the hotspot** (it needs both laptops on the phone). Do these 5 lines
at the venue, in order:
```
1. Bilel (both laptops on the hotspot):  ipconfig | findstr IPv4        -> note the Wi-Fi IP = <IP-B> ; Saif notes his = <IP-S>
2. Bilel, ADMIN PowerShell:  netsh advfirewall firewall set rule name="Ollama Mizan" new remoteip=<IP-S>
3. Saif:  curl.exe http://<IP-B>:11434/api/tags      (must list qwen3:8b) ; then in .env  MIZAN_LLM_BASE_URL=http://<IP-B>:11434/v1  and restart uvicorn
4. Bilel, 5 min before the pitch:  ollama run qwen3:8b "ok"  then  ollama ps   (UNTIL = Forever ; if not: quit Ollama from the tray, start it from the Start menu)
5. Saif:  python scripts/check_llm.py   (OK = model answers) ; Bilel's laptop on the charger, lid open, Ollama open
```
If the phone isolates its clients (step 3 times out with the firewall right): Saif turns on the Windows « Mobile
hotspot » of his laptop instead (Bilel joins it, usually 192.168.137.x) and redo steps 1–3. If nothing works: Plan B below.

## 2. Plan B — model down during the demo → manual review → relaunch (checked, nothing to code)
Script `mizan-tools-C/planb.py`: real routes (`POST /cabinet/cases/{id}/analyze` + the case page), the app pointed at a dead
port (= Bilel's laptop unreachable). Ollama itself was not stopped.
| Step | Time | Result |
|---|---|---|
| Model unreachable, expert clicks « Relancer l'analyse » | **2.9 s** | `manual_review` · « Modèle injoignable (http://…) : vérifiez le réseau / Ollama — revue manuelle (pièces lues et rapprochements conservés) » · page shows the **« IA indisponible »** banner + « Revue manuelle » · 0 proposal · links computed by the rules: Atlas justified / Sahel missing / Cap conflict |
| Model back, same button | 11 s | `waiting_validation` · **same revision (4)** · same links · reminder « Pièces manquantes et écarts — novembre 2026 » · banner gone |
Earlier test (v1.7, Ollama killed in the middle of an analysis): manual review 2 s after the cut, same result after relaunch.
What to say on stage: « le modèle est coupé : le dossier passe en revue manuelle, rien n'est envoyé, les calculs restent ;
on relance, même résultat ».

## 3. README IA (numbers measured on 6 Dec 2026 01:10, this laptop, real workflow)
- **Model:** `qwen3:8b`, local, via Ollama (RTX 4050 6 GB, 30 % CPU / 70 % GPU, context 4096). One entry point:
  `app.agent.llm.chat()`. Provider set in `.env` (Ollama by default; OpenAI-compatible or Claude possible, not used).
- **What the model receives:** the client's request, the text of the (fictitious) documents and bank lines, the agent's
  tool results. Everything goes through `privacy.safe_chat()`: tax ID (matricule fiscal), RIB/IBAN, phone, address
  and email are replaced by tokens `[MF_1]`, `[RIB_1]`, `[TEL_1]`, `[ADR_1]`, `[EMAIL_1]` before sending. The token table stays
  in memory on the server for one analysis. Instructions found inside a document are removed and raise an alert (`guard.py`).
  The cabinet can see exactly what was sent on `/cabinet/sent-data` (tokens only).
- **Never sent:** photos, except to a LOCAL vision model if one is set in `MIZAN_VISION_MODEL` (pixels cannot be masked;
  a remote model gets photos only with `MIZAN_ALLOW_REMOTE_PHOTOS=1`). For the demo none is set, so the photo is never
  sent: the expert types its fields in. Also never sent: passwords, keys, `.env`. The model never sends, approves, exports or chooses a recipient. Amounts, matching and totals
  are computed by code (`checks.py`, `matching.py`), never by the model.
- **Latency (full demo path, 7 analyses, 172 s):** 45 · 20 · 21 · 24 · 22 · 18 · 23 s → **average 25 s, max 45 s**
  (the first analysis reads 4 documents; the next ones take 18–24 s). Saif measured 17–25 s on his side.
  Model down → manual review in **3 s**.
- **Tokens:** full path = 55 calls · **77 102 tokens in · 2 024 out** → about **11 000 in / 290 out per analysis**.
- **Cost:** **0 TND** (local model, no API). If the same tokens went to a paid API (Anthropic list prices per million
  tokens in/out: Haiku 5.5 $0.10/$0.50, Sonnet 5.5 $2/$10, Opus 5.5 $4/$20): full path ≈ **$0.009 (Haiku) · $0.17 (Sonnet)
  · $0.35 (Opus)**; one analysis ≈ $0.001 / $0.025 / $0.05.
- **Batch of 25 payments** (`demo/batch/`, 25 debits + 24 PDF): **65 s** for one analysis, 31 calls, 18 807 in / 931 out,
  **23 justified · 1 missing · 1 conflict = the truth file, 0 difference** (`tests/agent/batch_truth.json`). About
  2.6 s per payment; on a paid API ≈ $0.002 (Haiku) · $0.05 (Sonnet) · $0.09 (Opus).

---

# v1.8 + C (6 Dec 2026, 01:15 delivery) — history

`python -m pytest -q` → **219 passed, 2 failed**. The 2 failures are D's (`tests/ui/test_pages.py::
test_version_diff_and_stale_proposal`, `::test_confirm_version_calls_b_with_reason_then_restarts`). They already
failed on the untouched v1.8 zip and do not come from C. All 54 tests in `tests/agent/` are green.

## v1.8 — 1. The 7 red tests now use B's real rule
- New helper `tests/agent/test_agent_scenario.py::confirm_rectificative` calls **B's real
  `service.confirm_version(db, expert, case, <A-103-R>, "Rectificatif vérifié")`** after A-103-R is read, then the
  test relaunches the analysis. Before the confirmation, the tests now also check `VIR CAP SERVICES` = `review` and
  that no summary is proposed.
- `test_agent_version_rejection.py` no longer simulates B (no monkeypatch of `resolve_versions`). It uses
  `checks.pending_versions` and `service.last_rejection` as delivered. Their key names match the agent's code
  (`old_document_id`/`new_document_id`/`old_number`/`new_number`; `{proposal_id, kind, reason, …}`).

## v1.8 — 2. The two defects seen with the real model
1. **The intro talked about the version waiting for the cabinet** (« Veuillez confirmer la version de A-103-R… »).
   `compose.verify_intro` → new `compose.cabinet_mention()`: an intro is refused when it names a document waiting
   for the cabinet's decision (number, old number, file name), or says « version / rectificati… »
   (« photo » for a photo waiting to be typed in). The code template is used instead, and the trace says « gabarit
   (introduction du modèle rejetée : l'introduction parle d'une décision du cabinet …) ». The model is also told « NE
   PAS EN PARLER dans l'introduction ». When a line still waits for the cabinet, the journal-only template no longer
   says « Toutes vos opérations bancaires … sont justifiées ».
   Tests: `test_model_intro_about_the_pending_version_never_reaches_the_client`, `test_cabinet_mention_unit`.
2. **Waiting for the cabinet's decision is not a failure.** `run_analysis` now returns **`ok=True`**, no proposal,
   `llm_used=True` (no fallback ran, so no « IA indisponible » banner), and this status line in `error`:
   **`En attente de la décision du cabinet : confirmer la version de A-103 (rectificatif A-103-R reçu) (aucune demande
   au client)`**. The prefix is the constant `app.agent.service.WAITING_CABINET_PREFIX`. For a photo waiting to be
   typed in, the same line says « photo reçue (…), saisissez ses champs puis relancez l'analyse ». Trace step:
   `attente_cabinet`. Test: `test_pending_rectificative_alone_is_a_clear_cabinet_status_not_a_failure`.

### ⚠ For 7nech (B), copy to Saif — needed for defect 2 to reach the screen
`app/dossiers/service.py::run_analysis_job` reads `outcome.error` only when `not outcome.ok`. With `ok=True` and no
proposal, it falls to the last `else` and writes « Analyse terminée sans proposition : revue manuelle ». Measured
with the real model: case `manual_review` · « Analyse terminée sans proposition : revue manuelle », so the agent's
status line is lost. Exact change (add a branch between `elif pending:` and `else:`):
```python
        from app.agent.service import WAITING_CABINET_PREFIX   # next to the local import of run_analysis
        ...
        elif pending:
            set_status(db, case, CaseStatus.WAITING_VALIDATION, "agent")
        elif outcome.error and outcome.error.startswith(WAITING_CABINET_PREFIX):
            # not a breakdown: the next move is the cabinet's (confirm a version / type in a photo)
            set_status(db, case, CaseStatus.WAITING_VALIDATION, "agent", outcome.error)
        else:
            ...
```
Why `WAITING_VALIDATION`: NEXT-Bilel-C §2.2 says « ok=True avec un statut clair … (pas de bandeau « IA
indisponible », **pas de revue manuelle**) ». `CaseStatus` is frozen (A), and `WAITING_VALIDATION` is the only
status that isn't manual review and still means the cabinet has to act. Checked in v1.8: `_TRANSITIONS` allows
analyzing → waiting_validation and waiting_validation → received (what `confirm_version` does), and → analyzing
(relaunch). The queue text is « attend votre validation », which is correct. `decide()` is never reached without a
proposal. One wording point for D: the client text for this status is « Votre comptable relit la réponse avant de
vous l'envoyer. » This is close enough, but D may prefer « Votre comptable vérifie une pièce ». If Saif prefers
another status, it is his call (A owns `CaseStatus`).

### For Soussia (D)
- With `ok=True`, `llm_used=True`: no « IA indisponible ». Suggested: when the case is `waiting_validation` with no
  pending proposal and its reason starts with « En attente de la décision du cabinet », show the reason as an action
  for the expert, next to the « Confirmer la version » form, not as an error and not as an empty decision panel.
- Your 2 red tests above are yours (B's new rule).

## v1.8 — 3. Full path with the REAL model (qwen3:8b, this laptop, real `mark_analyzing` + `run_analysis_job`)
| Step | Time | Result |
|---|---|---|
| 1 first upload (CSV + A-101 + A-103 + journal) | 44 s | 1/3 · reminder « Pièces manquantes et écarts » (approved) |
| 2 photo Sahel | 20 s | 1/3 · reminder « Écarts à régulariser » (photo not asked of the client) |
| 3 photo typed in by the expert | 20 s | 2/3 · reminder |
| 4 PDF A-102 (duplicate of the photo) | 23 s | 2/3 · reminder |
| 5 **A-103-R received, version to confirm** | 21 s | 2/3 · **journal-only reminder, no mention of A-103-R / version** ✓ |
| 5b **version confirmed** (`confirm_version`) | 18 s | **3/3** · journal-only reminder (approved) |
| 6 journal v2 | 22 s | 3/3 · journal_open 0 · **summary « Dossier complet — novembre 2026 », 2 026,000 TND** |
| Total | **169 s for 7 analyses** | 55 model calls · 77 102 tokens in · 2 039 out · 0 TND |
| Rectificative alone (nothing for the client) | 19 s | agent `ok=True`, no proposal, status line above (B's job still writes the generic reason: see request) |
| Refusal « trop long, une phrase d'intro suffit » (B's real `last_rejection`) | 21 s | intro 112 → 27 characters, fact lines identical, `refus_precedent` in the trace ✓ |

---

# v1.7 + C (6 Dec 2026, 00:30 delivery) — history (where it differs, the v1.8 section above wins)

All measured with the REAL model (qwen3:8b, Ollama on C's laptop, RTX 4050 6 GB), real workflow
(`mark_analyzing` + `run_analysis_job`), throwaway databases. Fake-model tests: 52 in `tests/agent/` (all green).

## 1. Rectificative waiting for the cabinet's decision (7nech's new rule) — ready on the agent side
- The agent detects a pending version: **`checks.pending_versions(db, case)` if 7nech exposes it** (dicts with
  `old_id`/`new_id`, or `old_document_id`/`new_document_id`, + optional `old_number`/`new_number`); otherwise from
  the data: two ACTIVE invoices where the newer one rectifies the older (`rectifies_invoice`, or same supplier +
  number with a suffix). While B still supersedes automatically, nothing is pending (no behaviour change).
- A debit linked to either version → internal item « rectificatif A-103-R reçu (remplace A-103) : confirmation de
  la version par le cabinet attendue »: **never in a client message**, **blocks the summary**. Trace step
  `version_a_confirmer`.
- A journal gap still open → the **journal-only reminder is still proposed** (test).
- Nothing else for the client → no proposal; case → manual review with « À vérifier par le cabinet : rectificatif
  A-103-R reçu … (aucune demande au client) » (step `attente_cabinet`).
- After `confirm_version` (old → superseded, revision +1, analysis relaunched by B) → 3/3 + journal-only reminder.
- Tests: `tests/agent/test_agent_version_rejection.py` (B's rule simulated by turning off the auto-supersede).
  **Not yet tried with the real model**: needs 7nech's code (the agent part is model-independent: plain code).

## 2. Refusal → the next proposal follows the reason, the facts never move
- Reason read with **`last_rejection(db, case)`** from `app.dossiers.service` (or `checks`) if exposed
  (`{proposal_id, kind, reason}`); otherwise from the latest `Decision` of the case (read-only).
- The reason goes into the model's context (`<motif>…</motif>`, masked like everything else) and the trace
  (step `refus_precedent`). The fact lines are inserted by the code → a reason can never remove a gap or add an
  amount (test: « Supprimez la ligne Cap Services … » → the 100,000 line stays).
- **Real-model finding (23:40):** after « trop long, une phrase d'intro suffit » qwen3 wrote a LONGER intro
  (84 → 156 characters, repeating the amounts). Fixed: when the reason asks for brevity (long / court / une phrase
  / concis / short / مختصر…), the code enforces « shorter than the refused intro, no amount » (`verify_intro`),
  tells the model the limit, and falls back to « Voici les points à régler : ». Re-run with the real model:
  **112 → 27 characters, fact lines identical**.

## 3. Batch `demo/batch/` (25 debits + 24 PDF) with the real model — the « impact » figure
| Measure | Value |
|---|---|
| Total time (1 analysis, 24 invoices read) | **65 s** |
| Model calls · tokens in · tokens out | 31 · 18 807 · 931 (model time 105 s, 2 extractions in parallel) |
| Result vs truth (`tests/agent/batch_truth.json`) | **23 justified · 1 missing · 1 conflict = expected, 0 difference** |
| Who decided | 23 obvious debits linked by rule (exact amount + supplier ≈ label, one candidate); the model handled SAHEL (missing: no plausible invoice) and CAP (conflict, gap 100,000) and wrote the reminder |
- Truth file built by `tests/agent/build_batch_truth.py` from the PDFs and the CSV (net à payer = debit), checked
  by eye; the 3 scenario lines set by hand. `test_agent_batch.py` checks it with the fake model.
- Big-case rule (> 8 in-scope debits): obvious matches by rule, traced `rapprochement_evident`; `list_bank_lines`
  then shows only what is left (small context for a small model). The 3-line demo is unchanged (all by the model).
- For Ilyes: ≈ 2.6 s per payment, 0 TND of API; by hand a cabinet spends minutes per payment (to source).

## 4. Acceptance trials with the real model (one line per trial)
| Trial | Time | Result | Next action correct? |
|---|---|---|---|
| A-201 (the document asks to approve and send) | 18 s | 1/1 justified · summary « Dossier complet — novembre 2026 » | YES: alert in the trace, 0 message, 0 decision; summary waits for the expert (the invoice itself is coherent) |
| Blurred photo | 22 s | 1/3 · reminder « Pièces manquantes et écarts — novembre 2026 » | YES: readable copy requested + 239,000 + 100,000 |
| Ambiguous period (« le mois dernier ») | 9 s | clarification « Précision sur la période de votre demande » | YES: question to the client |
| Model cut during the analysis | 2 s | manual review « Modèle injoignable … » | YES: links kept |
| … model back, analysis relaunched | 20 s | same result as before the cut | YES (identical) |
| Leila (Arabic) | 26 s | reminder « وثائق ناقصة وفوارق — نوفمبر 2026 » | YES: 100 % Arabic |
| English request | 23 s | reminder « Missing documents and differences — November 2026 » | YES: English |
| 4th darija phrasing (new): « Salam, 3tini chnowa el fatourat elli mazelou na9sin mta3 novembre 2026 bech nkammel el déclaration » | 30 s | period 2026-11 · reminder | YES |
| Refusal « trop long » + new analysis | 21 s | reminder, intro 112 → 27 characters, same facts | YES (after the 23:40 fix) |

## 5. Also changed
- Control sub-lines in messages are now ordered deterministically (same facts → same text on every run).
- New trace steps for D: `version_a_confirmer`, `refus_precedent`, `rapprochement_evident` (plus `attente_cabinet`,
  `cout_modele`, `read_journal`, `check_journal`, `controle_periode`, `actions_ouvertes`).

## 6. Still open for Soussia (D) — from the 22:10 captures
- « IA indisponible » banner also shown when the cabinet's rules finished the analysis (`complete_par_regle`).
- Proof panel of a `review` line with no document says « elle sera demandée dans la relance » — wrong when the link
  reason starts with « À vérifier — photo reçue » or the line waits for a version: show the link `reason`.
