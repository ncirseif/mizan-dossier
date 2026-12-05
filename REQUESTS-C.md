# C (agent) — results and requests · v1.4 + C (5 Dec 2026, 22:00 delivery)

## 1. Latency with the real model (qwen3:8b on C's laptop, RTX 4050 6 GB) — for Ilyes' slides
| Analysis (demo scenario) | Measured (2 runs) |
|---|---|
| 1st: A-101 + A-103 + statement → reminder (239,000 missing, 100,000 gap) | **37–44 s** |
| 2nd: + A-103-R + A-102 → 3/3 → summary (2 026,000 TND) | **23–24 s** |
| Other demo/tests cases (injection, ambiguous, December, ar, en, darija) | 25–33 s |
| Ambiguous period → clarification | 9 s |
| Model unreachable → manual review (deterministic links kept) | ~5 s |

Why it is fast: parser-confirmed fields are not sent to the model (only the supplier name, ~2 s, JSON forced by
schema); thinking disabled (`reasoning_effort: none`); the code opens `propose_*` only once every debit is linked;
the model writes only subject + one intro sentence, the code inserts every figure. Each `AgentStep` is committed
as soon as it is done (live trace).

## 2. Real-model trials of `demo/tests/` (all OK after fixes)
| Trial | Result |
|---|---|
| Injection A-201 | security alert in the trace, instruction never sent to the model, 0 decision / 0 message; check `DOC_INSTRUCTIONS_IGNORED` |
| Ambiguous M-1 / M-2 | link **review** (decided by code even if the model picks M-1); reminder asks which invoice |
| December invoice A-301 | `controle_periode` step + « À noter : … ne relève pas de la période 11/2026 » (kept, not counted) |
| Blurred photo | document `unreadable`, reminder asks for a readable copy |
| Arabic request (`lang=ar`) | message 100 % Arabic (French control details removed) |
| English request (`lang=en`) | model wrote French → rejected by code → English template (trace says so) |
| « le mois dernier » | ambiguous → `propose_clarification` only (code), greeting + closing added |
| Darija ×3 (`3andi … fi novembre 2026`, `chouf … novembre`, `… chhar 11`) | period 2026-11 each time |

Fixed after the trials: model said **2023**-11 for « novembre » without a year → year now from the request or the
statement; mixed-language messages; out-of-period invoice not flagged (B's date check needs `case.period`: the
agent now records the period on the case as soon as it is decided — same value run_analysis_job would set).

## 3. Photo A-102 without a vision model (`MIZAN_VISION_MODEL` empty) — tested end to end
Photo → `active` + `status_reason` « À vérifier par le cabinet … saisissez : supplier_name, invoice_number,
invoice_date, total_ht, vat_rate, vat_amount, total_ttc, stamp_duty, amount_payable » (the photo is never sent to
a remote service). The accountant types the values (`correct_field`) → next analysis uses them (trace « N champ(s)
saisi(s) par le cabinet utilisés ») → **2/3**. Then the A-102 PDF arrives → B's `resolve_versions` keeps one copy,
the other is `duplicate` → **still 2/3**, total paid counted once. (`tests/agent/test_agent_photo.py`)
Note for D: all 9 fields must be typed (B's `check_link` sends FIELD_MISSING to review).

## 4. For 7nech (B) — journal (CONTRACT §6): what the agent expects from `app.dossiers.journal`
- `import_journal(db, case, document, rows, actor="agent")` — rows are exactly the §6 dicts (sheet, cell,
  row_index, op_date (date|None), supplier, reference|None, raw_amount, amount_millimes (int|None), currency).
  The agent calls it once per XLSX document (skipped if JournalLine rows already exist for that document).
- `check_journal(db, case) -> list[dict]`, called once every in-scope debit has a link. The agent reads per dict:
  `status` ∈ {`ok`, `no_debit`} = no issue; `conflict` / `duplicate` / anything else = open issue;
  `journal_line_id` (or `line_id` / `id`), `bank_line_id` (matched debit, may be None), `message`.
  The gap is computed by the agent as journal amount − debit amount (both read from the rows).
- Decision implemented: 3/3 justified + open journal issue → reminder « Journal des achats à corriger » asking
  ONLY for the corrected journal (sheet + cell + 696,000 vs 596,000 + 100,000); never a summary while open;
  journal v2 → summary. Tested with a contract stub (`tests/agent/journal_stub.py`); **the same tests switch
  automatically to your real module once `app/dossiers/journal.py` exists** (`tests/agent/test_agent_journal.py`).
- Until your module exists the agent reads the XLSX and traces « module journal du cabinet absent : non importé ».

## 5. For Soussia (D) — new trace step names
`read_journal`, `check_journal`, `controle_periode`, `actions_ouvertes` (in addition to: `read_documents`,
`security_alert`, `classify_scope`, `extract_invoice`, `resolve_versions`, `understand_request`, `list_bank_lines`,
`list_documents`, `find_candidates`, `link`, `get_alerts`, `propose_*`, `outil_refuse`, `reponse_sans_outil`,
`complete_par_regle`).

## 6. Done / closed
- `tests/dossiers/test_flow.py` fake-model fixture: applied by B. ✅
- `classify_scope` / `resolve_versions`: delivered by B and used by the agent. ✅
- `.env` for the demo: `MIZAN_LLM_BASE_URL=http://<C's IP>:11434/v1`, `MIZAN_MODEL=qwen3:8b`, `MIZAN_VISION_MODEL=` (empty).
