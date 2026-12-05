# C (agent) — results and requests · v1.7 + C (6 Dec 2026, 00:30 delivery)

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
