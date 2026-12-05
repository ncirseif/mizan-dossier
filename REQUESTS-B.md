# REQUESTS-B — changes B needs outside `app/dossiers/` and `tests/dossiers/`

All v0 requests (mizan.js approve bug, recover at startup, CONTRACT.md) are merged in mizan-v1 — thanks.
**Nothing new to change outside my folders in this zip.**

## v1.3 → this zip: Excel journal (CONTRACT §6) — done
New file `app/dossiers/journal.py` (signatures exactly as in the contract):
- `import_journal(db, case, document, rows, actor="agent") -> list[JournalLine]` — idempotent per document
  (C may call it again: returns the existing lines). A newer journal file (higher document id) deactivates every
  older active line, corrections included, and sets `replaces_id` (same supplier + date, else same row). An older
  file imported after a newer one is stored inactive. Amount: `amount_millimes`, else `parse_tnd(raw_amount)`,
  unreadable → `None` → status `review`.
- `check_journal(db, case) -> list[dict]` — one `CheckResult JOURNAL_MATCHES_DEBIT` per active line (expected =
  debit, observed = journal), idempotent per revision. Each dict: `journal_line_id, status, bank_line_id, sheet,
  cell, supplier, reference, date, amount, debit, gap, expected, observed, message`.
  Rule (plain code): duplicate (same date+supplier+amount) first → `duplicate`; then same amount ±1 millime and
  date ±7 days → `ok` (debit whose label names the supplier wins; each debit used once); then same supplier
  (label) ±7 days, other amount → `conflict` with the exact gap; nothing → `no_debit`; tie → `review`.
- `correct_journal_line(db, user, case, line_id, amount_text, reason) -> JournalLine` — 403 non-accountant,
  400 no reason / bad amount, 404 other case, 409 line already replaced or analysis running. New active row
  (`document_id=None`, `replaces_id`, `corrected_by="user:<id>"`), revision +1 (proposals stale), status →
  `received`, audit `journal.corrected`.
- Route `POST /api/cases/{id}/journal/{line_id}/correction` — **form fields `amount`, `reason`** + csrf
  (`csrf_token` field or `X-CSRF-Token` header), `require_accountant` + `load_case_for`.
- `Counters.journal_lines` / `journal_open`, `case_alerts` items `{"type": "journal_conflict", "status": ...}`
  (conflict / duplicate / review), `CaseView.journal_lines` for the accountant only (originals included, inactive,
  with message « Remplacée par une correction du cabinet » / « … un journal plus récent »). Client: `[]`.
- Also exported (pure, no writes): `evaluate_journal(db, case)`, `journal_counts(db, case)`, `journal_alerts`.
- **The "paiement justifié" counters never change because of the journal**: tested 3/3 + `journal_open == 1`.

### For Saif — `docs/CONTRACT.md` §6 + `app/core/contracts.py` comment (2 small edits)
1. `Counters.journal_open` comment says « entry without debit » is open. Per the brief, `no_debit` (unpaid invoice)
   is **informative only** and NOT counted in `journal_open` (otherwise an unpaid invoice would force a reminder
   asking for a corrected journal). Change the comment to: `# open journal issues: conflict, duplicate, review`.
2. §6 B rows: add « route body = form `amount`, `reason` » and `check_link(..., ambiguous_candidates=None)` (below).

### For Bilel (C) — you can call them now
`from app.dossiers import journal` then, after the links: `journal.import_journal(db, case, doc, rows)` once per
journal document, `journal.check_journal(db, case)`, and decide with `checks.counters(db, case).journal_open`:
3/3 justified **and** `journal_open > 0` → reminder asking only for the corrected journal; quote the
`journal_conflict` alert (`amount`, `debit`, `gap`, `cell`) from `checks.case_alerts`.
**New optional param:** `checks.check_link(db, case, line_id, doc_id_or_None, reason, ambiguous_candidates=[ids])`
— code keeps only candidates whose amount really equals the debit: 2+ → `review` naming all of them (nothing
picked, `AMBIGUOUS_MATCH` expected "1" / observed "2"); exactly 1 → that invoice is checked normally.
Test reader for the demo XLSX (same row format as the contract): `tests/dossiers/test_journal.py::xlsx_rows`.

### For D (Soussia) — data ready for the Banque / Journal / Pièce / Résultat columns
Per bank line: the active journal line with `bank_line_id == line.id` (`amount_display`, `status`, `message`,
`sheet`!`cell` for the proof panel). Journal lines with `bank_line_id = None` (no_debit / duplicate / review) need
their own rows. Struck-through original = `active == False` line whose id is the new line's `replaces_id`.
2nd counter « écarts du journal » = `case.counters.journal_open`. Correction form → the route above.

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
