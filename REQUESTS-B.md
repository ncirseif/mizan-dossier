# REQUESTS-B — changes B needs outside `app/dossiers/` and `tests/dossiers/`

All v0 requests (mizan.js approve bug, recover at startup, CONTRACT.md) are merged in mizan-v1 — thanks.

## v1.9 → this zip (01:45) — last delivery
Saif's `CABINET_PREFIXES` fix in my `service.py` is kept as is.
`tests/dossiers/`: **80 green**. Whole suite on my machine: **231 passed, 4 failed**. The 4 are Saif's and
Soussia's tests that still encode the OLD export rules. Saif decided the new rules, so these tests must follow.
The exact patch for each is below. I ran them all on copies with these patches: **88/88 green**. After the patches → **235 green**.

### 1. Export — Saif's decisions, implemented
- **Client export: YES, limited to their own case.** `GET /api/cases/{id}/exports/{e}` (and `?format=xlsx`):
  - accountant → any export of the case (unchanged);
  - client → **200 only** for an export of **their own** case, whose EXPORT proposal is **approved** and computed at
    the **current revision**. Otherwise → **404**: another client's case (Leila), export not approved, or an
    export left behind by a reopened case. `service.client_can_download(db, case, exp) -> bool`.
  - each download is audited: `export.downloaded` (actor `user:<id>`, export_id, format, never the content).
  - stay accountant-only: `/exports/{e}/verify`, preparing / approving an export, the audit.
- **`export_allowed` STRICT:** an approved summary at the **current revision** is required.
  No approved summary → 409 « Export bloqué : synthèse non approuvée (approuvez d'abord la synthèse du dossier) ».
  Approved summary older than the case (new piece / correction) → 409 « Export bloqué : la synthèse approuvée porte sur
  une version antérieure du dossier (révision X, dossier en révision Y) : approuvez la nouvelle synthèse ».
- **CONTRACT line (Saif):**
  `GET /api/cases/{id}/exports/{e}` | CSV (`?format=xlsx` Excel) · accountant: any export of the case · client: only an
  APPROVED export of their own case at the current revision, else 404 · audited `export.downloaded`. ·
  `export_allowed`: summary approved at the current revision required, else 409 « Export bloqué : … ».
  Security page row « Exporter les données »: Client « ✓ son dossier, export approuvé » (instead of ✕).
- Tests (`tests/dossiers/test_export.py`): `::test_client_downloads_only_an_approved_export_of_their_own_case`
  (Sami 200 CSV + XLSX, 3 lines 2 026,000 · Leila 404 · export not approved 404 · verify 403 · audit with actor, no
  content) · `::test_export_before_the_summary_is_approved_is_blocked_409` ·
  `::test_export_after_a_new_piece_is_blocked_409` (409, and Sami's old export → 404) ·
  `::test_download_csv_and_xlsx_accountant_and_own_client`.

### 2. Patches for the 4 tests that encode the old rules (verified: 88/88 green with them)
Helper available in my zip: `tests/dossiers/factory.py::approve_summary(db, case)`. It approves a summary at the current
revision: WAITING_VALIDATION → summary approved → `done`.

**Saif — `tests/core/test_security_more.py`**
```python
# test_client_cannot_reach_cabinet_pages_audit_or_exports, line 24
    assert c.get(f"/api/cases/{cid}/exports/1").status_code == 404   # v1.9: no approved export of hers
# test_export_needs_its_own_approval_and_client_cannot_download (maybe rename ..._client_gets_only_her_own)
    case = db.get(Case, cid)
    from tests.dossiers.factory import approve_summary
    approve_summary(db, case)                         # v1.9 strict: export only after an approved summary
    p = service.create_proposal(db, case, ProposalKind.EXPORT, ...)        # unchanged
    ...
    assert sami.get(f"/api/cases/{cid}/exports/{exp_id}").status_code == 200   # v1.9: approved, her own case
    leila = make_client()
    login(leila, "leila")
    assert leila.get(f"/api/cases/{cid}/exports/{exp_id}").status_code == 404
```
**Soussia — `tests/ui/test_pages.py`** `test_approved_export_offers_csv_and_excel` and
`test_verify_export_reads_back_the_file`: right after `case = build_demo_case(db, seeded["users"]["sami"])` add
```python
    from tests.dossiers.factory import approve_summary
    approve_summary(db, case)                         # v1.9: export only after an approved summary
```
(The rest is unchanged. The export proposal stays the first `/proposals/<id>` link of the page.)
**UI suggestion (Soussia):** client page → « Télécharger l'export (CSV / Excel) » link when the case has an approved
export at the current revision. Cabinet → disable « Préparer l'export » and show the reason from
`service.export_allowed(db, case)`.

### 3. README « recette » table — copy as is
| Test du cahier | Test pytest qui le prouve | Résultat |
|---|---|---|
| Double clic / deux sessions qui approuvent en même temps → 1 seul effet | `tests/dossiers/test_workflow.py::test_two_parallel_approvals_give_exactly_one_message` · `tests/dossiers/test_flow.py::test_approve_twice_gives_one_message` | ✅ 1 message ; 2ᵉ clic → 409 |
| Décision périmée (nouvelle pièce entre l'affichage et le clic) → 409 | `tests/dossiers/test_flow.py::test_new_document_makes_proposal_stale` | ✅ 409, 0 message, boîte client vide |
| Refus sans effet | `tests/dossiers/test_flow.py::test_reject_has_no_effect` · `::test_reject_then_new_proposal_then_one_message` | ✅ boîte client vide ; analyse relancée → nouvelle proposition ; approuvée ×2 → 1 message |
| Doublon photo / PDF sans impact | `tests/dossiers/test_checks.py::test_photo_then_pdf_is_a_duplicate_counted_once` · `::test_acceptance_totals_2026_tnd` · `tests/dossiers/test_versions.py::test_strict_duplicate_stays_automatic` | ✅ photo = doublon automatique, total 2 026,000 avec la photo présente |
| Rectificatif soumis à décision | `tests/dossiers/test_versions.py::test_rectificative_is_to_verify_then_confirmed_3_of_3_journal_still_open` · `::test_confirm_version_guards` · `::test_only_a_version_to_confirm_waits_for_the_cabinet_not_manual_review` | ✅ 2/3 + 1 « à vérifier » → l'expert confirme (motif) → 3/3, ancienne version conservée ; client 403, autre dossier 404, 2ᵉ confirmation 409 |
| Journal corrigé → 3 lignes, 2 026,000 | `tests/dossiers/test_journal.py::test_journal_v2_replaces_v1_and_closes_the_gap` · `::test_api_correction_relaunches_analysis_3_of_3_and_closes_the_gap` · `tests/dossiers/test_parcours.py::test_parcours_10_end_to_end` | ✅ 3 lignes de journal OK, 0 écart, 3/3, total 2 026,000 ; l'original reste visible |
| Export réimporté | `tests/dossiers/test_export.py::test_csv_is_reimportable_utf8_with_3_lines_and_totals` · `::test_download_csv_and_xlsx_accountant_and_own_client` · `::test_verify_export_rereads_the_generated_csv_3_lines_2026` · `::test_verify_export_detects_a_tampered_file` | ✅ CSV relu : 3 lignes, 2 026,000 ; XLSX identique ; fichier modifié détecté |
| Export seulement après la synthèse approuvée | `tests/dossiers/test_export.py::test_export_before_the_summary_is_approved_is_blocked_409` · `::test_export_after_a_new_piece_is_blocked_409` · `tests/dossiers/test_recette.py::test_new_piece_after_approved_summary_reopens_case_and_blocks_export` | ✅ 409 « Export bloqué » avant synthèse et après une nouvelle pièce |
| Isolation des clients | `tests/dossiers/test_workflow.py::test_two_clients_cases_are_independent` · `tests/dossiers/test_export.py::test_client_downloads_only_an_approved_export_of_their_own_case` · `tests/dossiers/test_versions.py::test_confirm_version_guards` | ✅ Leila → 404 sur le dossier et l'export de Sami ; Sami ne télécharge que son export approuvé |
| Redémarrage | `tests/dossiers/test_recette.py::test_f8_restart_same_sqlite_file_gives_identical_case` · `tests/dossiers/test_workflow.py::test_full_lifecycle_and_restart` · `tests/dossiers/test_parcours.py::test_parcours_10_end_to_end` | ✅ nouvelle connexion sur le même fichier SQLite : statuts, décisions, preuves, totaux identiques |
| Parcours §10 complet | `tests/dossiers/test_parcours.py::test_parcours_10_end_to_end` | ✅ refus → ×2 → photo → 2/3 → PDF → rectificatif confirmé → 3/3 + journal → journal v2 → 2 026,000 → export vérifié → redémarrage |
| Journal d'audit sans texte sensible | `tests/dossiers/test_recette.py::test_audit_events_have_actor_time_inputs_and_no_raw_text` | ✅ acteur + heure + entrées structurées, jamais le texte des pièces ni du message |

Command: `python -m pytest -q` (whole suite green after the patches in §2).

## v1.8 (01:15)
All of `tests/dossiers/` is green (77 tests). Nothing changed outside my folders. The 9 red tests in v1.8 belong to
Bilel (7) and Soussia (2). My changes don't touch them.

### 1. « En attente de la décision du cabinet » (done)
- **The case ends in `waiting_validation`, never `manual_review`, with a readable `status_reason`**, e.g.
  « Version à confirmer : A-103 ou A-103-R » (a photo to type in gives « … · photo à saisir par le cabinet »).
  This happens when there is no pending proposal and only the cabinet can move the case on:
  a version waits (`checks.pending_versions`), or Bilel's outcome says « À vérifier par le cabinet : … ».
  The client sees « en attente de validation » (CLIENT_VIEW unchanged).
  A real model failure (`ok=False`, any other error) **stays `manual_review`**, even with a version pending.
  `service.cabinet_waiting_reason(db, case, outcome=None) -> str | None` (new, used by `run_analysis_job`).
- **Queue (F10):** a case with a version to confirm moves **up**, before the due-date order, because only the cabinet can act.
  Its reason starts with « 1 version à confirmer · échéance le 28/12 … ». The same line is not repeated as « 1 à vérifier ».
  `checks.prioritize(summaries, today=None, client_replied=None, versions_to_confirm=None)` (new optional parameter;
  `service.list_cases` fills it **for the accountant only**: a client never sees it).
- **For Bilel:** nothing to change. Keep returning `AnalysisOutcome(ok=False, error="À vérifier par le cabinet : …")`.
  I rely on this prefix; my own pending-version check gives the wording.
  ⚠ In `tests/agent/test_agent_version_rejection.py` (line 41) you set `old.status = SUPERSEDED` by hand.
  `resolve_versions` undoes it at the next analysis, because no cabinet decision is stored, so the line stays `review`.
  Call `service.confirm_version(db, expert, case, keep.id, "motif")` instead. It stores the decision and supersedes
  the old version, and every later analysis re-applies it.
- **For Soussia:** in this state, `waiting_validation` has **no pending proposal**. Show `case.status_reason`
  (« Version à confirmer : A-103 ou A-103-R ») and the version comparison with the confirm button, instead of an empty
  « Proposition » block.
- **Optional for Saif:** a dedicated status `waiting_cabinet` in `app/core/models.CaseStatus` (+ CLIENT_VIEW,
  ALLOWED_TRANSITIONS, Soussia's i18n) would read better than `waiting_validation`. I didn't add it: core models are frozen and
  the current version works without it.
- Tests: `tests/dossiers/test_versions.py::test_only_a_version_to_confirm_waits_for_the_cabinet_not_manual_review`
  (status, reason, queue first, « 1 version à confirmer », client doesn't see it, no proposal, no message; after
  confirmation → 3/3 + summary) · `::test_model_down_with_a_version_pending_stays_manual_review`.

### 2. Client export (cahier §3 « export autorisé, limité à sa portée ») — PROPOSAL, no code changed
Today: `GET /api/cases/{id}/exports/{e}` and `/verify` → **403 for a client**. The security page says
« Exporter les données : Client ✕ ». `tests/core/test_security_more.py::test_export_needs_its_own_approval_and_client_cannot_download`
asserts the 403.

**My proposal: let the client download an APPROVED export of THEIR OWN case, read-only.**
- Route `GET /api/cases/{id}/exports/{e}`: `require_accountant` → `current_user`. For a client:
  `load_case_for` (Leila on Sami's case → **404**, same as « absent »). The export must belong to the case **and** its proposal
  revision = `case.revision` (a stale export after a reopened case → 404). CSV and XLSX are the same files.
  Audit `export.downloaded` with `actor = user:<id>` (already done).
- Stays accountant-only: preparing / approving an export, `/verify`, the audit, the journal.
- The client sees nothing new before approval: no export exists without the accountant's separate approval.
- What changes outside my folders: Saif's security page row « Exporter les données » → Client « ✓ son dossier,
  après approbation », and his test (403 → 200 for Sami, + 404 for Leila). Soussia adds a « Télécharger l'export » link on the
  client page when an approved export exists.
- **Or keep 403:** then the CONTRACT §4 must say « export: accountant only; the client receives the approved summary ».
  That reading of « limité à sa portée » is also defensible.
→ **Saif, tell me which one.** If you agree, it's a 10-line change in `routes.py` + 3 tests, in the next zip.

### 3. Recette « parcours §10 » in one test (done)
`tests/dossiers/test_parcours.py::test_parcours_10_end_to_end` — real demo files, real routes, real agent + fake
model, two sessions:
refuse → inbox empty → new proposal → approve ×2 (200, 409) → 1 message → photo → 9 values typed by the cabinet → 2/3
→ PDF → 2/3 (photo duplicate) → rectificative → `confirm-version` → 3/3 + journal open → journal reminder approved →
journal v2 → summary 2 026,000 approved → done → export approved → `verify` OK (3 lines, 2 026,000) → « restart »
(new engine on the same SQLite file) → same status, counters, proposals, links, documents, 3 messages,
old A-103 kept as `superseded`.

### Note for Saif — CONTRACT §7 wording on `export_allowed`
§7 says « export only when a summary is approved at the current revision ». My code is a bit looser. When **no summary
was ever approved**, the export still has its own separate approval, as before. Otherwise your
`test_export_needs_its_own_approval_and_client_cannot_download` and Soussia's `test_approved_export_offers_csv_and_excel`
would break. It is blocked only when an approved summary is **older** than the case (a piece came after it).
If you want the strict rule, tell me: one line in `export_allowed`, and your two tests must approve a summary first.

## v1.7 (00:30)
`python -m pytest -q` → **189 passed, 8 failed**. The 8 failures are in the C and D test folders. They fail
**only because the rectificative rule changed as the mission asks**: the A-103 line is now « à vérifier » until
the expert confirms the version. Bilel and Soussia adapt their tests (lists below). Every test in `tests/dossiers/` is green.

### For Saif (A)
1. **New table, nothing to do:** `b_version_decisions` lives in `app/dossiers/models.py`. `init_db()` already imports this
   module, and `create_all` adds the table to an existing SQLite file.
2. **`docs/CONTRACT.md` (please add):**
   - `checks.pending_versions`, `checks.compare_versions` and `service.confirm_version`
   - `service.relaunch_analysis`, `service.last_rejection` and `service.export_allowed`
   - `export.verify_export`
   - the 3 routes listed below
   - new state transition: `done → received` (a new piece reopens a closed case)
3. **Merge order:** the 8 C/D tests turn green when Bilel's and Soussia's 00:30 zips arrive. If one zip is late,
   these 8 failures are expected and do not come from my code.
   - C: `tests/agent/test_agent_defects_2130.py::test_subject_is_built_by_the_code_from_kind_and_period` · `::test_summary_totals_appear_once` · `tests/agent/test_agent_journal.py::test_three_of_three_but_journal_gap_asks_only_for_the_journal_then_summary` · `::test_duplicated_journal_line_is_reported` · `::test_without_b_journal_module_the_agent_still_works` · `tests/agent/test_agent_scenario.py::test_scenario_reminder_then_summary` · `::test_photo_waiting_for_the_cabinet_asks_nothing_of_the_client`
   - D: `tests/ui/test_pages.py::test_version_diff_and_stale_proposal`

### Rules that changed (everyone)
- **Rectificative = the cabinet decides.** A-103 v1 and A-103-R both stay `active` and visible. The line paid by them is
  `review`, and its reason starts with « À vérifier — rectificatif à confirmer : « A-103 » (document x) ou « A-103-R »
  (document y) : l'expert confirme la version retenue ». It is not counted in the totals until the expert confirms.
  The same applies to two documents with the same number and different amounts (`kind: "same_number"`).
  **A strict duplicate stays automatic** (photo then PDF, or the same file twice → `duplicate`, counted once).
- After `confirm_version`, the other version becomes `superseded` (never deleted) with
  `status_reason` « Écartée par décision du cabinet : version retenue … — <motif> ». The decision is stored and
  re-applied at every analysis.
- **Rejection → automatic re-analysis.** `POST /api/cases/{id}/proposals/{p}/decision` with `reject` sends nothing,
  moves the case to `manual_review`, then relaunches the analysis right away. The answer has `case_status: "analyzing"`.
- **A new piece after a closed case (`done`) reopens it** (`received`, reason « Nouvelle pièce après clôture :
  dossier rouvert »). The approved summary stays approved and stays in the client inbox. **No export is allowed**
  (409 « Export bloqué : … ») until a new summary is approved at the current revision. A correction of a field, of the journal or
  of a version on a `done` case also reopens it.

### For Bilel (C) — exact signatures
```python
from app.dossiers import checks, service

checks.pending_versions(db, case) -> list[dict]
#   [{old_document_id, new_document_id, old_name, new_name, old_number, new_number,
#     kind: "rectificative" | "same_number", message}]   — pure read; [] when nothing waits
checks.case_alerts(db, case)  # each alert now has "cabinet_decision": bool
#   True  -> the CABINET decides (version to confirm): ask the client NOTHING for it, no summary while it waits.
#   new alert type "version_to_confirm" (code VERSION_TO_CONFIRM, document_id = the rectificative).
#   The bank-line alert of that line is type "review" with cabinet_decision True.
service.last_rejection(db, case) -> dict | None
#   {proposal_id, kind, reason, revision, decided_at} when the LAST decision on the case is a rejection, else None.
#   reason = the accountant's own text: context for the wording, never a fact (cannot remove a gap / add an amount).
```
- `checks.resolve_versions(db, case)` keeps the same signature. It returns flags
  `{"document_id": <A-103-R>, "flag": "VERSION_TO_CONFIRM", "old_document_id": <A-103>, "message": …}` →
  trace « rectificatif A-103-R reçu : confirmation de la version par le cabinet attendue ».
- `check_link(..., ambiguous_candidates=[A-103, A-103-R])`: two versions of the same invoice are not treated as ambiguous.
  The result is the same `review` « rectificatif à confirmer ».
- After `confirm_version` I relaunch the analysis myself, so your next run sees A-103 `superseded` and gives 3/3.
- **Your tests**: after uploading A-103-R, call
  `service.confirm_version(db, expert, case, a103r.id, "Rectificatif vérifié")` (or my route) before expecting 3/3.
  Before that, expect `review` on « VIR CAP SERVICES » and no summary.

### For Soussia (D) — exact signatures and routes
```python
checks.pending_versions(db, case) -> list[dict]      # see above; [] = nothing to show
checks.compare_versions(db, case, doc_a_id, doc_b_id) -> list[dict]
#   [{field, label, a, b, changed}] in this order: invoice_number « n° de facture », invoice_date « date »,
#   supplier_name « fournisseur », total_ht « total HT », vat_amount « TVA », total_ttc « total TTC »,
#   stamp_duty « timbre », amount_payable « net à payer ». Money already formatted « 695,000 »; None = unreadable.
#   ValueError if a document is not an invoice of this case.
service.confirm_version(db, user, case, keep_doc_id, reason) -> {keep_document_id, superseded: [ids], revision, status}
#   HTTPException 403 not accountant · 404 doc not in case · 400 empty reason · 409 analysing / nothing to confirm
service.relaunch_analysis(db, user, case, background) -> str   # status; does nothing on done/analyzing
service.export_allowed(db, case) -> (bool, reason | None)      # disable « Préparer l'export » + show the reason
export.verify_export(db, case, export_id) -> {export_id, lines, expected_lines, totals:{total_ht, total_vat,
#   total_ttc, total_stamp, total_payable, display:{…}}, expected:{same}, ok, problems:[str],
#   export_revision, case_revision}            — ValueError if the export is not in this case
```
JSON routes (accountant only, `load_case_for`):
- `GET  /api/cases/{id}/versions` → `[pending_versions item + "fields": compare_versions(old, new)]`
- `POST /api/cases/{id}/documents/{doc}/confirm-version` (form `reason`, CSRF) →
  `{keep_document_id, superseded, revision, status: "analyzing"}`
- `GET  /api/cases/{id}/exports/{e}/verify` → `verify_export` output (+ audit `export.verified`)

**What your UI routes need to change:**
1. `cabinet_decide`, on `action == "reject"`: after `service.decide(...)`, call `_restart_analysis(request, db, user,
   case, background)` (add `background: BackgroundTasks`). Show « Refusée — aucun envoi au client. Nouvelle proposition
   en préparation ».
2. Version confirmation: `service.confirm_version(db, user, case, doc_id, reason)` then `_restart_analysis(...)`.
   Detect pending pairs with `checks.pending_versions`. The other version: `status == "superseded"` and
   `status_reason` starts with « Écartée par décision du cabinet ».
3. `cabinet_decide`: a 409 whose detail starts with « Export bloqué » is not a stale proposal. Show `e.detail`.
4. Client page: the upload form can stay open on a `done` case (a new piece reopens it).
5. Verify button: `export.verify_export(db, case, e.id)`. Show « {lines} lignes relues · total payé
   {totals.display.total_payable} TND ✓ » or the `problems` list.
6. **Your test** `test_version_diff_and_stale_proposal`: confirm A-103-R first (`service.confirm_version`), then the
   « Nouvelle version » / « Écart résolu » view applies as before.

### README « recette » table — exact test names (all green)
| # | Proof | Tests |
|---|---|---|
| 1 | Double click / two sessions approve at once → one message | `tests/dossiers/test_workflow.py::test_two_parallel_approvals_give_exactly_one_message` · `tests/dossiers/test_flow.py::test_approve_twice_gives_one_message` |
| 2 | Stale decision (new document between display and click) → 409, no message | `tests/dossiers/test_flow.py::test_new_document_makes_proposal_stale` |
| 3 | Reject → client inbox empty, analysis relaunched, new proposal, approve twice → 1 message (§10) | `tests/dossiers/test_flow.py::test_reject_then_new_proposal_then_one_message` · `::test_reject_has_no_effect` · `tests/dossiers/test_workflow.py::test_reject_goes_to_manual_review` |
| 4 | Photo/PDF duplicate → counted once, automatic | `tests/dossiers/test_checks.py::test_photo_then_pdf_is_a_duplicate_counted_once` · `tests/dossiers/test_versions.py::test_strict_duplicate_stays_automatic` · `tests/dossiers/test_checks.py::test_acceptance_totals_2026_tnd` |
| 5 | F8 restart: same statuses, decisions, proofs, totals | `tests/dossiers/test_recette.py::test_f8_restart_same_sqlite_file_gives_identical_case` · `tests/dossiers/test_workflow.py::test_full_lifecycle_and_restart` |
| 6 | Export only after approval; CSV re-import 3 lines 2 026,000; XLSX formulas neutralized | `tests/dossiers/test_export.py::test_no_export_before_approval_nor_after_rejection` · `::test_csv_is_reimportable_utf8_with_3_lines_and_totals` · `::test_download_accountant_only_csv_and_xlsx` · `::test_xlsx_neutralizes_every_formula_prefix` |
| 7 | Audit: actor + time + inputs, no raw sensitive text | `tests/dossiers/test_recette.py::test_audit_events_have_actor_time_inputs_and_no_raw_text` |
| 8 | **Rectificative submitted to the expert** → 2/3 + 1 « à vérifier » → confirmation → 3/3 + journal still open; client 403, other case 404, twice 409 | `tests/dossiers/test_versions.py::test_rectificative_is_to_verify_then_confirmed_3_of_3_journal_still_open` · `::test_confirm_version_guards` · `tests/dossiers/test_checks.py::test_rectificative_waits_for_the_accountant_then_supersedes` · `::test_compare_versions_field_by_field` |
| 9 | **Verify the export** (re-read the real CSV + XLSX, compare totals; tampered file detected) | `tests/dossiers/test_export.py::test_verify_export_rereads_the_generated_csv_3_lines_2026` · `::test_verify_export_detects_a_tampered_file` · `::test_verify_export_route_accountant_only` |
| 10 | **New piece after the approved summary** → summary stays, case reopened, export blocked until a new summary | `tests/dossiers/test_recette.py::test_new_piece_after_approved_summary_reopens_case_and_blocks_export` |
| 11 | **Duplicated Excel line** (`demo/tests/journal_ligne_dupliquee.xlsx`) → `duplicate`, counted once | `tests/dossiers/test_journal.py::test_duplicated_line_is_counted_once_and_flagged` |
| 12 | **Unpaid invoice in the journal** (no debit) → `no_debit` informative, no reminder for it | `tests/dossiers/test_recette.py::test_unpaid_invoice_in_journal_is_informative_and_asks_nothing` · `tests/dossiers/test_journal.py::test_entry_without_debit_is_informative_not_open` |
| 13 | **Parcours §10 end to end** (refuse … restart, one test) | `tests/dossiers/test_parcours.py::test_parcours_10_end_to_end` |
| 14 | **Version only → « en attente de la décision du cabinet »**, queue first, no proposal / message | `tests/dossiers/test_versions.py::test_only_a_version_to_confirm_waits_for_the_cabinet_not_manual_review` |
| + | Journal correction → automatic re-analysis → 3/3, journal_open 0 | `tests/dossiers/test_journal.py::test_api_correction_relaunches_analysis_3_of_3_and_closes_the_gap` |
| + | F10: Sami / Leila independent; queue by due date then age | `tests/dossiers/test_workflow.py::test_two_clients_cases_are_independent` · `::test_priority_due_date_then_age_closed_last` · `::test_priority_reason_reads_in_5_seconds` |

## Earlier (v1.6, still valid)
- Journal correction route relaunches the analysis (`service.relaunch_analysis` now, same behaviour).
- F10: `checks.prioritize(summaries, today=None, client_replied=None)`: open cases by due date (default 28th of the
  month after the period), then oldest; `done` last; readable `priority_reason`.

## For D (UI) — earlier suggestions
- Export: « Excel » link = same URL + `?format=xlsx` (done in v1.7 ✓).
- Bank lines: show `scope_reason` when `in_scope` is false.
- Documents: show `status_reason` for `superseded` / `duplicate`.
- Proposals: a 409 « Analyse en cours : attendez la fin de l'analyse avant de décider » can happen.
