"""Data shapes exchanged between modules and returned by the JSON API. Owner: A — FROZEN.

Need a new field? Ask Saif. Adding an OPTIONAL field with a default is cheap; renaming/removing breaks others.
The Python functions each module must expose are listed in docs/CONTRACT.md.
"""
from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class DocumentOut(BaseModel):
    id: int
    family: str
    original_name: str
    mime: str
    pages: int | None = None
    status: str
    status_reason: str | None = None
    revision_added: int
    replaces_id: int | None = None
    duplicate_of_id: int | None = None
    created_at: datetime


class BankLineOut(BaseModel):
    id: int
    row_index: int
    op_date: date | None = None
    label: str
    amount_millimes: int
    amount_display: str
    currency: str
    in_scope: bool = True
    scope_reason: str | None = None


class JournalLineOut(BaseModel):
    id: int
    document_id: int | None = None
    sheet: str | None = None
    cell: str | None = None
    row_index: int = 0
    op_date: date | None = None
    supplier: str = ""
    reference: str | None = None
    raw_amount: str | None = None
    amount_millimes: int | None = None
    amount_display: str | None = None
    currency: str = "TND"
    active: bool = True
    replaces_id: int | None = None
    corrected_by: str | None = None
    correction_reason: str | None = None
    status: str | None = None          # B: "ok" | "conflict" | "duplicate" | "no_debit" | "review"
    bank_line_id: int | None = None    # B: the debit this entry was compared with
    message: str | None = None         # B: e.g. "Journal 696,000 ≠ débit 596,000 (écart 100,000)"


class FieldOut(BaseModel):
    id: int
    document_id: int
    name: str
    raw_value: str | None = None
    value_text: str | None = None
    value_millimes: int | None = None
    value_display: str | None = None
    page: int | None = None
    quote: str | None = None
    quality: str
    source: str


class LinkOut(BaseModel):
    id: int
    bank_line_id: int
    document_id: int | None = None
    status: str  # justified | missing | conflict | review
    reason: str


class CheckOut(BaseModel):
    id: int
    document_id: int | None = None
    bank_line_id: int | None = None
    code: str
    ok: bool
    expected: str | None = None
    observed: str | None = None
    message: str


class StepOut(BaseModel):
    step_no: int
    revision: int
    tool: str
    input_json: str
    output_summary: str
    rationale: str | None = None
    created_at: datetime


class ProposalOut(BaseModel):
    id: int
    kind: str
    revision: int
    recipient_client_id: int
    recipient_name: str
    subject: str
    body: str
    content_hash: str
    status: str  # pending | approved | rejected | stale
    created_by: str
    created_at: datetime


class MessageOut(BaseModel):
    id: int
    subject: str
    body: str
    created_at: datetime


class Counters(BaseModel):
    """Separate counters so a file count never hides an anomaly."""
    bank_lines_in_scope: int = 0
    justified: int = 0
    missing: int = 0
    conflict: int = 0
    review: int = 0
    documents_received: int = 0
    documents_active: int = 0
    # Journal (Excel) — kept SEPARATE from "paiement justifié" (brief §2: the Excel gap stays open at 3/3)
    journal_lines: int = 0       # active journal lines
    journal_open: int = 0        # open journal issues: conflict, duplicate, review (no_debit = informative, not counted)


class Totals(BaseModel):
    """Totals over the retained (active, non-duplicate, latest version) invoices linked as justified."""
    total_ht: int = 0
    total_vat: int = 0
    total_ttc: int = 0        # TTC hors timbre
    total_stamp: int = 0      # timbres fiscaux
    total_payable: int = 0    # montant payé
    display: dict[str, str] = Field(default_factory=dict)


class CaseSummary(BaseModel):
    id: int
    client_id: int
    client_name: str
    period: str | None = None
    intent: str | None = None
    lang: str
    status: str          # internal status (CaseStatus.*)
    client_status: str   # one of the 4 cahier states (received/waiting_documents/waiting_validation/done)
    status_reason: str | None = None
    revision: int
    due_date: date | None = None
    priority_rank: int | None = None
    priority_reason: str | None = None
    created_at: datetime
    updated_at: datetime
    counters: Counters = Field(default_factory=Counters)
    llm_used: bool | None = None   # last analysis used the model? None = unknown (UI: 'IA indisponible')


class CaseView(BaseModel):
    """Everything the accountant review screen needs. Clients get a reduced version (see dossiers.service)."""
    case: CaseSummary
    request_text: str
    documents: list[DocumentOut] = []
    bank_lines: list[BankLineOut] = []
    journal_lines: list[JournalLineOut] = []
    links: list[LinkOut] = []
    fields: list[FieldOut] = []
    checks: list[CheckOut] = []
    steps: list[StepOut] = []
    proposals: list[ProposalOut] = []
    messages: list[MessageOut] = []
    totals: Totals = Field(default_factory=Totals)


class AnalysisOutcome(BaseModel):
    """Returned by app.agent.service.run_analysis()."""
    case_id: int
    revision: int
    ok: bool
    steps: int = 0
    proposal_ids: list[int] = []
    intent: str | None = None
    period: str | None = None
    error: str | None = None        # human-readable, shown to the accountant
    llm_used: bool = False          # False when the stub/fallback ran (must be visible in the UI)


class DecisionIn(BaseModel):
    action: str                     # "approve" | "reject"
    seen_content_hash: str          # the hash displayed to the accountant
    subject: str | None = None      # edited text (optional)
    body: str | None = None
    reason: str | None = None       # required for reject


class DecisionOut(BaseModel):
    proposal_id: int
    status: str
    message_id: int | None = None
    export_id: int | None = None
    case_status: str
