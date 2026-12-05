# REQUESTS-B — changes B needs outside `app/dossiers/` and `tests/dossiers/`

All v0 requests (mizan.js approve bug, recover at startup, CONTRACT.md) are merged in mizan-v1 — thanks.
**Nothing new to change outside my folders in this zip.**

## v1.6 → this zip (23:00)
**Nothing to change outside my folders.** One note for D and one for the README below.

### 1. Journal correction relaunches the analysis (defect seen at 21:30)
`POST /api/cases/{id}/journal/{line_id}/correction` now does `service.mark_analyzing` +
`background.add_task(service.run_analysis_job, …)` right after the correction (like `/analyze`), so the screen
never falls to « 0 justifié sur 3 ». Answer: `{journal_line_id, replaces_id, amount, revision, status: "analyzing"}`.
A closed (`done`) case is corrected but not reopened (status stays `done`).
**For Soussia (D):** if your UI form calls `journal.correct_journal_line` directly, do the same 2 lines after it.

### 2. F10 — queue order + readable priority reason
`checks.prioritize(summaries, today=None, client_replied=None)` (optional params only):
- order: open cases by **due date** (overdue first), then **oldest**; closed (`done`) cases last.
  ⚠ This replaces "waiting_validation first" (TASK-B) — the status is still in the reason.
- no due date → sorted with a default deadline = **28th of the month after the period** (monthly declaration);
  `CaseSummary.due_date` stays `None` (never invented), the reason says « — par défaut : déclaration du 28 ».
  `checks.default_due(period)`. No model change needed.
- `priority_reason`, e.g. « échéance le 10/12 (dans 5 j) · 2 écarts à traiter · 1 pièce manquante ·
  réponse client reçue · attend votre validation · reçu le 05/12 18:31 ». « écarts » = bank conflicts + journal gaps;
  « réponse client reçue » = the client uploaded after the last message sent to them.
- `CaseSummary.created_at` / `updated_at` are now always UTC-aware (SQLite gave them back naive after a restart).

### 3. README « recette » table — exact test names (all green, `python -m pytest -q`)
| # | Proof | Tests |
|---|---|---|
| 1 | Double click / two sessions approve at once → one message | `tests/dossiers/test_workflow.py::test_two_parallel_approvals_give_exactly_one_message` (2 threads) · `tests/dossiers/test_flow.py::test_approve_twice_gives_one_message` (HTTP: 200 then 409) |
| 2 | Stale decision (new document between display and click) → 409, no message | `tests/dossiers/test_flow.py::test_new_document_makes_proposal_stale` |
| 3 | Reject → nothing in the client inbox, back to review | `tests/dossiers/test_flow.py::test_reject_has_no_effect` · `tests/dossiers/test_workflow.py::test_reject_goes_to_manual_review` |
| 4 | Photo/PDF duplicate → paid total counted once | `tests/dossiers/test_checks.py::test_photo_then_pdf_is_a_duplicate_counted_once` · `tests/dossiers/test_checks.py::test_acceptance_totals_2026_tnd` (2 026,000 with the photo present) |
| 5 | F8 restart: new connection on the same SQLite file → same statuses, decisions, proofs, totals | `tests/dossiers/test_recette.py::test_f8_restart_same_sqlite_file_gives_identical_case` (whole CaseView identical) · `tests/dossiers/test_workflow.py::test_full_lifecycle_and_restart` |
| 6 | Export only after approval; CSV re-import 3 lines 2 026,000; XLSX `=` `+` `-` `@` neutralized | `tests/dossiers/test_export.py::test_no_export_before_approval_nor_after_rejection` · `::test_csv_is_reimportable_utf8_with_3_lines_and_totals` · `::test_download_accountant_only_csv_and_xlsx` (downloaded CSV re-imported) · `::test_xlsx_neutralizes_every_formula_prefix` · `::test_formula_injection_is_neutralized_in_csv_and_xlsx` |
| 7 | Audit: journal / correction / decision events have actor + time + inputs, no raw sensitive text | `tests/dossiers/test_recette.py::test_audit_events_have_actor_time_inputs_and_no_raw_text` |
| + | Journal correction → automatic re-analysis → 3/3, journal_open 0, original visible | `tests/dossiers/test_journal.py::test_api_correction_relaunches_analysis_3_of_3_and_closes_the_gap` |
| + | F10: Sami / Leila independent, Leila gets 404 on Sami's case | `tests/dossiers/test_workflow.py::test_two_clients_cases_are_independent` · `::test_priority_due_date_then_age_closed_last` · `::test_priority_reason_reads_in_5_seconds` |

## For C (agent) — information, nothing to change on my side
Recommended order after extraction, at the same `revision`:
1. `checks.classify_scope(db, case)` → bank fee lines out of scope (don't link them);
2. `checks.resolve_versions(db, case)` → old A-103 SUPERSEDED, photo = DUPLICATE of the PDF;
3. for each `BankLine.in_scope` line: `checks.find_candidates(...)` to help pick, then
   `checks.check_link(db, case, line_id, doc_id_or_None, reason)` — the status is decided by plain code
   (justified / conflict / missing / review). Linking a superseded/duplicate copy is redirected to the retained one;
4. `checks.case_alerts(db, case)` → the open problems to put in ONE reminder; `checks.totals(db, case)`.
`case_alerts` also returns `wrong_period` (invoice outside the period, kept) and `review` (possible duplicate) items.
Field `rectifies_invoice` (e.g. "A-103") is used when present; otherwise "A-103-R" next to "A-103", same supplier.

**Wiring sketch for `app/agent/` (C owns it; the model chooses, my code decides).** Expose them as tools; each
tool call → one `AgentStep` (tool, input ids, short output summary):
```python
from app.dossiers import checks
TOOLS = {
  "classify_scope":  lambda db, case, a: checks.classify_scope(db, case),           # -> [{bank_line_id, reason}]
  "resolve_versions":lambda db, case, a: checks.resolve_versions(db, case),         # -> [{document_id, status|flag}]
  "find_candidates": lambda db, case, a: checks.find_candidates(db, case, a["bank_line_id"]),
  "link":            lambda db, case, a: checks.check_link(db, case, a["bank_line_id"],
                                                           a.get("document_id"), a.get("reason", "")),
  "case_alerts":     lambda db, case, a: checks.case_alerts(db, case),              # -> what goes in ONE reminder
}
```
The model only sends ids (`bank_line_id`, `document_id`) — never amounts or a status: `check_link` computes the
status. Then `service.create_proposal(db, case, kind, subject, body, revision=revision)` once.
**Return `AnalysisOutcome(llm_used=True)` only when the model really answered**; `False` for the stub / fallback
→ the UI shows « IA indisponible » (B reads it from the `analysis.finished` event).
Want me to pair on it? Send me `app/agent/service.py` and I review the calls (I don't edit your folder).

## For D (UI) — suggestions
- Export: add an « Excel » link next to the CSV one: same URL + `?format=xlsx`.
- Bank lines: show `scope_reason` when `in_scope` is false (e.g. « Frais / commissions bancaires »).
- Documents: show `status_reason` for `superseded` / `duplicate` (e.g. « Remplacée par la facture rectificative A-103-R »).
- Proposals: a 409 « Analyse en cours : attendez la fin de l'analyse avant de décider » can now happen.
