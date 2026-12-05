# Requests from D (UI) — for Saif

Nothing blocks the demo. These improve AR/EN and the "IA indisponible" state.

1. **B — `app/dossiers/checks.py`**: `Link.reason` and `CheckResult.message` are French sentences, so they stay in
   French on the AR/EN screens. The UI already translates titles and equations from `code`/`expected`/`observed`;
   nothing to change unless we want full AR. Optional: keep `expected`/`observed` filled on every check (the UI builds
   the red equation from them).
2. **B — versions**: the UI shows the old/new comparison from `Document.replaces_id` (set by `resolve_versions`).
   Fallback already in the UI: an extracted field `rectifies_invoice` equal to another document's `invoice_number`.
3. **C — agent tool names**: the trace translates these names into sentences: `understand_request, list_bank_lines,
   list_documents, extract_invoice, find_candidates, link, get_alerts, propose_reminder, propose_clarification,
   propose_summary, classify_scope, resolve_versions, ingest`. Another name shows as « Outil « x » ». Put
   `document_id` / `bank_line_id` in `input_json` as integers: the UI turns them into the file name and the debit line.
4. **A — optional contract field**: `CaseSummary.llm_used: bool | None = None` would let the review screen say "IA
   indisponible" vs "analyse terminée sans proposition". Today the UI shows "Revue manuelle" + `status_reason`.
