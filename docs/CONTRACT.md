# Contract between modules (frozen at v0 — changes go through Saif)

## 1. Case lifecycle
```
received ──analyze──> analyzing ──ok + proposal──> waiting_validation ──approve reminder──> waiting_documents
    ^                     │ error / LLM down                │ reject                         │ client uploads
    │                     v                                 v                                │
    └──── new document ── manual_review <───────────────────┘          (new revision) <──────┘
waiting_validation ──approve summary──> done          export = separate proposal + separate approval
```
Client sees 4 states (cahier F8): received · waiting_validation · waiting_documents · done (`CaseStatus.CLIENT_VIEW`).
**Revision**: every content change (`add_document`, `correct_field`) does `revision += 1` and turns every pending
proposal **stale**. Links, checks and proposals carry the revision they were computed on.

## 2. Python functions (who calls what)
### app.dossiers.service (B) — called by UI (D) and agent (C)
| Function | Notes |
|---|---|
| `create_case(db, user, request_text, period=None, lang="fr", client_id=None, due_date=None) -> Case` | client: own company only |
| `add_document(db, user, case, filename, data: bytes) -> Document` | validates (raises `UploadRejected`), exact duplicates flagged, bumps revision |
| `mark_analyzing(db, user, case) -> revision` then `run_analysis_job(case_id, revision)` in background | sets final status |
| `create_proposal(db, case, kind, subject, body, revision, created_by="agent") -> Proposal` | raises `StaleRevision`; recipient = case client, always |
| `decide(db, user, case, proposal_id, DecisionIn) -> DecisionOut` | accountant only; 409 if stale / already done / hash mismatch |
| `list_cases(db, user) -> list[CaseSummary]` | prioritized (F10) |
| `build_case_view(db, user, case) -> CaseView` | client gets reduced view (no drafts, no checks, no trace) |
| `client_messages(db, user)` · `correct_field(db, user, case, field_id, value, reason)` | |

### app.dossiers.checks (B) — called by the agent tools (C)
`check_invoice(db, case, document_id) -> list[CheckResult]` · `check_link(db, case, bank_line_id, document_id|None, reason="") -> Link`
· `case_alerts(db, case) -> list[dict]` · `counters(db, case)` · `totals(db, case)` · `prioritize(summaries)`
· `resolve_versions(db, case, actor="agent") -> list[dict]` rectificative -> old SUPERSEDED (new.replaces_id);
  same supplier+number+amounts (photo then PDF) -> DUPLICATE (duplicate_of_id); doubt -> flagged for review
· `classify_scope(db, case, actor="agent") -> list[dict]` bank fees / salaries / internal transfers / taxes /
  cash withdrawals -> BankLine.in_scope=False + scope_reason
· `find_candidates(db, case, bank_line_id) -> list[dict]` retained invoices whose amount = the debit, best label first
· `retained_links(db, case)` justified links that count (totals, export) · `prioritize(summaries, today=None)`
· `app.dossiers.service.set_status(db, case, new, actor, reason=None)` — ONLY way to change a status (illegal
  transitions refused, audited) · `recover_interrupted_analyses(db) -> int` (called at startup)
· Route: `GET /api/cases/{id}/exports/{e}?format=xlsx` (default csv) — Excel twin of the same approved export

### app.agent.service (C) — called by dossiers
`run_analysis(db, case_id, revision) -> AnalysisOutcome` — writes BankLine, ExtractedField, AgentStep, Link,
CheckResult; proposals only via `create_proposal`. Must not commit Message/Export. `llm_used=False` when degraded.

### app.agent.llm (C)
`chat(system=, messages=, tools=, case_id=) -> LLMResponse(text, tool_calls, stop_reason, latency_s)` in a NEUTRAL format (see llm.py docstring) — provider chosen in .env: `ollama` (default) · `openai_compat` · `anthropic`. Raises `LLMUnavailable`. `OUTGOING` = last payloads (UI page).

## 3. Field names (ExtractedField.name)
`supplier_name, matricule_fiscal, invoice_number, invoice_date (JJ/MM/AAAA), currency, total_ht, vat_rate ("19"),
vat_amount, total_ttc (hors timbre), stamp_duty, amount_payable, rectifies_invoice`. Money fields fill `value_millimes`.
Proof: `page` (1-based) + `quote` (exact text). Quality: `confirmed | to_check | unreadable`. Source: `llm | parser | manual`.

Example (A-103 v1):
```json
{"name": "amount_payable", "raw_value": "696,000 TND", "value_millimes": 696000, "page": 1,
 "quote": "TOTAL A REGLER 696,000 TND", "quality": "confirmed", "source": "llm"}
```

## 4. JSON API (all under /api, session cookie; POST needs header `X-CSRF-Token` from GET /api/me)
| Route | Result |
|---|---|
| `GET /api/me` | user + `csrf_token` |
| `GET /api/cases` · `POST /api/cases` (form: request_text, period, lang) | list (prioritized) · `{id, revision, status}` |
| `POST /api/cases/{id}/documents` (multipart `files`) | `{saved:[...], rejected:[{name, reason}]}` |
| `POST /api/cases/{id}/analyze` | `{status:"analyzing", revision}` · 409 if already running |
| `GET /api/cases/{id}` | `CaseView` (accountant) / reduced (client) · 404 if not yours |
| `GET /api/cases/{id}/documents/{doc}/preview` | original file, access-checked |
| `POST /api/cases/{id}/proposals/{p}/decision` (JSON `DecisionIn`) | `DecisionOut` · 403 client · 409 stale/done |
| `POST /api/cases/{id}/fields/{f}` (form value, reason) | new revision |
| `GET /api/cases/{id}/messages` · `GET /api/inbox` | approved messages only |
| `GET /api/cases/{id}/exports/{e}` | CSV, accountant only |
| `GET /api/cases/{id}/audit` · `GET /api/audit/verify` | events · `{ok, count, broken_at_seq}` |

Errors: `{"detail": "message lisible en français"}`. 404 is identical for "absent" and "not yours".
Interactive docs: http://127.0.0.1:8000/api/docs

**v1 (after D merge):** `CaseSummary.llm_used: bool | None` (optional). B fills it in `_summary` from the last `AnalysisOutcome.llm_used` (or `AgentStep` tools); UI shows « IA indisponible » when False.

## 6. Journal Excel (v1.3 — brief §2 « l'écart Excel reste ouvert »)
Shared table `app.core.models.JournalLine` (sheet, cell, row_index, op_date, supplier, reference, raw_amount,
amount_millimes|None, currency, active, replaces_id, corrected_by, correction_reason, revision). Contract
`JournalLineOut` (+ status, bank_line_id, message filled by B). `CaseView.journal_lines`. `Counters.journal_lines`,
`Counters.journal_open` — **kept separate from "paiement justifié"**: 3/3 justified can coexist with journal_open = 1.

| Who | Function | Behaviour |
|---|---|---|
| C | `app.agent.ingest` reads the XLSX (openpyxl) | rows -> `list[dict]` {sheet, cell (amount cell, e.g. "D4"), row_index, op_date, supplier, reference, raw_amount, amount_millimes (parse_tnd, None if ambiguous), currency}; then calls B's `import_journal` |
| B | `app.dossiers.journal.import_journal(db, case, document, rows, actor="agent") -> list[JournalLine]` | writes rows; a newer journal document deactivates the older active lines (active=False) and links them (`replaces_id`); originals stay readable |
| B | `app.dossiers.journal.check_journal(db, case) -> list[dict]` | per active line: `ok` (amount = matched debit), `conflict` (amount ≠ debit: exact gap), `duplicate` (same date+supplier+amount twice: never counted twice), `no_debit` (unpaid invoice: allowed, informative, NOT counted in journal_open), `review`; writes CheckResult `JOURNAL_MATCHES_DEBIT` with expected/observed; feeds counters + `case_alerts` (`journal_conflict` items) |
| B | `app.dossiers.journal.correct_journal_line(db, user, case, line_id, amount_text, reason) -> JournalLine` | accountant only, reason required, NEW row with `replaces_id`, `corrected_by`, bumps revision (stales proposals), audited |
| B | route `POST /api/cases/{id}/journal/{line_id}/correction` | form fields `amount`, `reason`; csrf + load_case_for + accountant |
| B | `checks.check_link(db, case, line_id, doc_id_or_None, reason, ambiguous_candidates=None)` | 2+ candidates with the exact amount -> `review` naming all (`AMBIGUOUS_MATCH`), nothing picked; exactly 1 -> checked normally |
| C | agent decision | 3/3 justified **and** `journal_open > 0` -> `propose_reminder` asking ONLY for the corrected journal (quotes journal 696,000 vs debit 596,000, gap 100,000) — never `propose_summary` while a journal gap is open |
| D | review screen | columns **Banque / Journal / Pièce / Résultat**; a 2nd counter « écarts du journal »; proof panel shows sheet + cell; correction form (amount + reason) with the original struck through |

Demo files: `demo/01-depart/journal_achats_novembre.xlsx` (Cap 696,000), `demo/02-reponse/journal_achats_novembre_v2.xlsx`
(596,000), `demo/tests/journal_ligne_dupliquee.xlsx`. Regenerate: `python scripts/make_demo_files.py --journals-only`.

## 7. Versions, refusal, export check (v1.8 · 7nech, used by Bilel and Soussia)
| Owner | Function / route | Contract |
|---|---|---|
| B | `checks.pending_versions(db, case)` | rectificatives / same-number documents waiting for the accountant |
| B | `checks.compare_versions(db, case, doc_a, doc_b) -> [{field, label, a, b, changed}]` | side-by-side view, money compared in millimes |
| B | `service.confirm_version(db, user, case, keep_doc_id, reason)` | accountant only, reason required; the other version -> `superseded` (never deleted), revision +1, audit `version.confirmed`, decision re-applied at every analysis |
| B | `POST /api/cases/{id}/documents/{doc}/confirm-version` | form `reason`; csrf + `load_case_for` + accountant; relaunches the analysis |
| B | `GET /api/cases/{id}/versions` | pending versions + comparison |
| B | `service.relaunch_analysis(db, user, case, background)` | used after a rejection, a journal / field / version correction |
| B | `service.last_rejection(db, case) -> {proposal_id, kind, reason, revision, decided_at} \| None` | context for the agent's wording only, never a fact |
| B | `service.export_allowed(db, case)` | export only when a summary is approved at the current revision; else 409 « Export bloqué : … » |
| B | `export.verify_export(db, case, export_id)` + `GET /api/cases/{id}/exports/{e}/verify` | re-reads the real CSV (+ XLSX) and compares with the retained totals |

**Rules that changed.**
- A rectificative is decided by the accountant. The line stays « à vérifier » and out of the totals until `confirm_version`. A strict duplicate (photo then PDF, same file twice) stays automatic.
- A rejection sends nothing, then relaunches the analysis; the next proposal may use the reason, never to change facts.
- New state transition **`done → received`**: a new piece, or a correction on a closed case, reopens it. The approved summary stays, and the export is blocked until a new summary is approved.
- C: while a version waits for the accountant, the agent asks the client nothing about it and never proposes the summary.
