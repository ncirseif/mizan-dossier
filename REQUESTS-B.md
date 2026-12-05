# REQUESTS-B — changes B needs outside `app/dossiers/` and `tests/dossiers/`

All v0 requests (mizan.js approve bug, recover at startup, CONTRACT.md) are merged in mizan-v1 — thanks.
**Nothing new to change outside my folders in this zip.**

## What changed in B's zip since mizan-v1 (for D and Saif)
1. **`CaseSummary.llm_used` is filled** (D's request) in `service._summary`, from the last `analysis.finished`
   audit event (`AnalysisOutcome.llm_used`): `True` / `False` (stub or fallback ran → « IA indisponible ») /
   `None` (never analysed). Hidden from clients (`None` in their views), like `status_reason`.
   New helper: `service.last_llm_used(db, case_id) -> bool | None`.
2. **Every control now has `expected` AND `observed`** (D's request, for the red equation). Values added:
   | code | expected | observed |
   |---|---|---|
   | POSSIBLE_DUPLICATE | `1 exemplaire` | `aussi document <id>` |
   | DOCUMENT_NOT_RETAINED | `active` | document status |
   | AMBIGUOUS_MATCH | `1` | number of candidate invoices |
   | DOCUMENT_ALREADY_USED | `1 débit` | `déjà ligne n° <row>` |
   | CURRENCY_MATCH | invoice currency | bank line currency |
   | PAYMENT_BEFORE_INVOICE | `≥ <invoice date>` | payment date |
   (`FIELD_MISSING` keeps `expected` = field name, `observed` = `—`.)
   Test: `tests/dossiers/test_checks.py::test_every_control_has_expected_and_observed`.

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
