# Requests from D (UI) — for Saif

Nothing blocks the demo. Earlier requests (llm_used, expected/observed, replaces_id, tool names) are merged — thanks.

## For B (7nech) — journal (CONTRACT §6), what the UI reads
The review screen is ready for the journal; it only needs B's `app/dossiers/journal.py` + the view filled:
1. `build_case_view` → `CaseView.journal_lines` with **all** lines (active AND replaced ones: the UI shows the
   original struck through by following `replaces_id`), each with `status`, `bank_line_id`, `message`.
   `Counters.journal_lines` / `journal_open` filled. Clients: empty list (the client page shows none anyway).
2. `correct_journal_line(db, user, case, line_id, amount_text, reason) -> JournalLine` — the UI route
   `POST /cabinet/cases/{id}/journal/{line_id}/correction` (csrf + load_case_for + accountant) calls it, then
   `db.commit()`. Raise `HTTPException` / `ValueError` with a French sentence on bad input: the UI shows it.
   If the module is missing the UI says « Correction du journal pas encore disponible ».
3. `message` is shown as is, in red for `conflict` / `duplicate` / `review`, e.g.
   « Journal 696,000 ≠ débit 596,000 (écart 100,000) ».

## For C (Bilel) — live trace
The review page refreshes every 2 s during `analyzing` and lists the steps of the current revision as they arrive.
A step is visible only once committed: today `trace()` flushes and the commit comes before the next model call —
it works; a `db.commit()` right after each `trace(...)` would make the screen move a bit sooner.
New names already translated: `read_journal`, `check_journal`, `actions_ouvertes` (« Point sur les actions
encore ouvertes » — tell me if it means something else).
