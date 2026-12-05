# REQUESTS-B — changes B needs outside `app/dossiers/` and `tests/dossiers/`

## 🔴 URGENT for D (and Saif) — "Approuver" / "Refuser" never work in Chrome (found in a Chrome test)
**Symptom:** clicking « Approuver et envoyer » shows a raw JSON page
`{"detail":[{"type":"missing","loc":["body","action"],"msg":"Field required"}]}` (HTTP 422); nothing is sent.
**Cause:** `app/ui/static/mizan.js` disables ALL submit buttons inside the `submit` handler. Chrome builds the
form data *after* that handler, and a disabled button is not submitted → `action=approve` is missing.
**Fix (`app/ui/static/mizan.js`, lines 4-8):**
```js
document.querySelectorAll("form").forEach((f) => {
  f.addEventListener("submit", (e) => {
    if (e.submitter && e.submitter.name) {          // keep the clicked button's value (approve / reject)
      const h = document.createElement("input");
      h.type = "hidden"; h.name = e.submitter.name; h.value = e.submitter.value;
      f.appendChild(h);
    }
    f.querySelectorAll("button[type=submit]").forEach((b) => { b.disabled = true; });
  });
});
```
**Check:** open a case with a pending proposal, click « Approuver et envoyer » → green flash, client inbox +1.
(The server side is safe either way: two parallel approvals still give exactly 1 message — tested in Chrome.)

## For Saif (A)

### 1. `app/main.py` — recover analyses interrupted by a restart (IMPORTANT for the live demo)
**Change:** in `lifespan`, right after `init_db()`:
```python
from app.core.db import SessionLocal
from app.dossiers.service import recover_interrupted_analyses
with SessionLocal() as db:
    recover_interrupted_analyses(db)
```
**Why:** if the server stops during an analysis, the case stays `analyzing` and "Analyser" answers 409.
This moves it to `manual_review` ("Analyse interrompue (redémarrage du serveur) : relancez l'analyse") and
audits it. (Backup in place without this change: `mark_analyzing` accepts a new run when an analysis has been
stuck for more than 10 min.) Test: `tests/dossiers/test_workflow.py::test_analysis_interrupted_by_restart_is_recovered`.

### 2. `docs/CONTRACT.md` §2 — document what B added (signatures of existing functions are unchanged)
Replace the line « **to add by B:** ... » by:
```
· `resolve_versions(db, case, actor="agent") -> list[dict]` rectificative -> old SUPERSEDED (new.replaces_id),
  same supplier+number+amounts (photo then PDF) -> DUPLICATE (duplicate_of_id); doubt -> flagged for review
· `classify_scope(db, case, actor="agent") -> list[dict]` bank fees / salaries / internal transfers / taxes /
  cash withdrawals -> BankLine.in_scope=False + scope_reason
· `find_candidates(db, case, bank_line_id) -> list[dict]` retained invoices whose amount = the debit, best label first
· `retained_links(db, case)` justified links that count (used by totals and export)
· `prioritize(summaries, today=None)` (optional `today` for tests)
```
and in `app.dossiers.service`: `set_status(db, case, new, actor, reason=None)` (only way to change a status,
refuses illegal transitions, audited) · `recover_interrupted_analyses(db) -> int`.
§4 route: `GET /api/cases/{id}/exports/{e}?format=xlsx` (default `csv`) — Excel twin of the same approved export.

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

## For D (UI) — suggestions
- Export: add an « Excel » link next to the CSV one: same URL + `?format=xlsx`.
- Bank lines: show `scope_reason` when `in_scope` is false (e.g. « Frais / commissions bancaires »).
- Documents: show `status_reason` for `superseded` / `duplicate` (e.g. « Remplacée par la facture rectificative A-103-R »).
- Proposals: a 409 « Analyse en cours : attendez la fin de l'analyse avant de décider » can now happen.
