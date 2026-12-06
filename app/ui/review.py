"""Presentation of a CaseView for the accountant review screen. Owner: D.

Pure formatting: every status, check result and amount comes from app.dossiers (plain code). Nothing here
decides whether a payment is justified; it only arranges the evidence so it reads in 5 seconds.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.core.contracts import (BankLineOut, CaseView, CheckOut, DocumentOut, FieldOut, JournalLineOut, LinkOut,
                                ProposalOut)
from app.core.models import DocStatus

FIELD_ORDER = ["supplier_name", "invoice_number", "invoice_date", "matricule_fiscal", "currency", "total_ht",
               "vat_rate", "vat_amount", "total_ttc", "stamp_duty", "amount_payable", "rectifies_invoice"]
MONEY_FIELDS = {"total_ht", "vat_amount", "total_ttc", "stamp_duty", "amount_payable"}
# Fields worth comparing between an invoice and its rectified version
VERSION_FIELDS = ["supplier_name", "invoice_number", "invoice_date", "total_ht", "vat_rate", "vat_amount",
                  "total_ttc", "stamp_duty", "amount_payable"]
# The 9 values the accountant types for a photo the agent could not read (same list as the agent's PHOTO_FIELDS_TO_TYPE)
PHOTO_FIELDS = ["supplier_name", "invoice_number", "invoice_date", "total_ht", "vat_rate", "vat_amount", "total_ttc",
                "stamp_duty", "amount_payable"]
# Severity order for the table: problems first, justified last
STATUS_ORDER = {"conflict": 0, "missing": 1, "review": 2, None: 3, "justified": 4}
# Journal (Excel) line statuses decided by B (app.dossiers.journal.check_journal); "ok" / "no_debit" are not problems
JOURNAL_PROBLEMS = {"conflict", "duplicate", "review"}


@dataclass
class Row:
    line: BankLineOut
    link: LinkOut | None
    doc: DocumentOut | None
    journal: list[JournalLineOut] = field(default_factory=list)   # active journal lines compared with this debit

    @property
    def journal_problem(self) -> bool:
        return any(j.status in JOURNAL_PROBLEMS for j in self.journal)


@dataclass
class Calc:
    code: str
    ok: bool
    terms: list[str]          # operands as displayed, e.g. ["500,000", "95,000"]
    op: str                   # "+", "×" or "" (plain comparison)
    result: str | None        # what the code computed
    printed: str | None       # what the document says (or the bank debit)
    message: str              # the check's own sentence (exact gap, etc.)


@dataclass
class Version:
    old: DocumentOut
    new: DocumentOut
    rows: list[tuple[str, str, str, bool]]   # (field name, old value, new value, changed)
    consequence: str                         # resolved | still_conflict | pending | to_confirm
    link: LinkOut | None = None
    old_label: str = ""                      # invoice number read on each version (else the file name)
    new_label: str = ""

    @property
    def to_confirm(self) -> bool:
        """Both versions still active: the firm must say which one is kept (cahier §2 « l'expert confirme »)."""
        return self.old.status == DocStatus.ACTIVE and self.new.status == DocStatus.ACTIVE

    @property
    def replaced(self) -> bool:
        return self.old.status == DocStatus.SUPERSEDED


@dataclass
class Step:
    no: int
    revision: int
    tool: str
    target: str               # human description of what the tool looked at
    observation: str
    rationale: str | None
    time: str
    highlight: str | None = None   # "refused" (the code said no) | "journal_open" (Excel gap still open)
                                   # | "rejection" (the agent took the firm's rejection reason into account)
    kind: str = "check"            # icon family: read, understand, search, match, check, draft, security, rules, cost, decision
    tone: str = "ok"               # card colour: ok (green), warn (amber), bad (red), info (blue), draft (gold), muted (grey)
    plain: str | None = None       # the same step in one everyday sentence (FR), technical text kept under « Détails »


@dataclass
class PhotoEntry:
    doc: DocumentOut
    fields: list[tuple[str, FieldOut | None]]   # PHOTO_FIELDS in order, current value (None = never read)
    needed: bool                                # True = the agent asked the firm to type them


@dataclass
class Change:
    """What changed between the pending proposal and the previous one of the same kind (stale/rejected)."""
    previous: ProposalOut
    added: list[str]
    removed: list[str]


@dataclass
class Uncounted:
    """An invoice received but NOT in the official totals (display only; totals stay B's calculation)."""
    doc_id: int
    name: str
    number: str | None
    amount: str | None       # net payable (or TTC) as read on the invoice
    reason: str              # i18n key: unc_period | unc_gap | unc_no_debit | unc_no_values


@dataclass
class Review:
    rows: list[Row]
    out_of_scope: list[Row]
    selected_row: Row | None
    selected_doc: DocumentOut | None
    fields: list[FieldOut]
    calcs: list[Calc]
    other_checks: list[CheckOut]
    versions: list[Version]
    steps_by_rev: list[tuple[int, list[Step]]]
    pending: list[ProposalOut]
    stale: list[ProposalOut]
    history: list[ProposalOut]
    is_stub: bool = False
    docs: dict[int, DocumentOut] = field(default_factory=dict)
    live: list[Step] = field(default_factory=list)
    journal_unmatched: list[JournalLineOut] = field(default_factory=list)  # active lines not compared to a debit
    selected_journal: JournalLineOut | None = None
    journal_history: list[JournalLineOut] = field(default_factory=list)    # older versions of selected_journal
    photo_entries: list[PhotoEntry] = field(default_factory=list)
    changes: dict[int, Change] = field(default_factory=dict)               # pending proposal id -> Change
    journal_line: BankLineOut | None = None      # bank debit the selected journal line is compared with (F9)
    journal_payable: FieldOut | None = None      # net payable read on the invoice of that debit
    rules_completed: bool = False                # last run finished by the firm's rules while the model answered
    uncounted: list[Uncounted] = field(default_factory=list)   # invoices received, not in the totals, and why
    no_bank: bool = False                        # no bank statement received yet


def _fields_by_doc(view: CaseView) -> dict[int, dict[str, FieldOut]]:
    out: dict[int, dict[str, FieldOut]] = {}
    for f in view.fields:
        out.setdefault(f.document_id, {})[f.name] = f
    return out


def _val(f: FieldOut | None) -> str:
    if f is None:
        return "—"
    return f.value_display or f.value_text or "—"


def _calc(ch: CheckOut, fm: dict[str, FieldOut]) -> Calc:
    """Lay a check out as an equation. Operands are the values read on the document; result and comparison
    come from the check itself (computed in app.dossiers.checks)."""
    terms, op = [], ""
    if ch.code == "TTC_EQUALS_HT_PLUS_VAT":
        terms, op = [_val(fm.get("total_ht")), _val(fm.get("vat_amount"))], "+"
    elif ch.code == "PAYABLE_EQUALS_TTC_PLUS_STAMP":
        terms, op = [_val(fm.get("total_ttc")), _val(fm.get("stamp_duty"))], "+"
    elif ch.code == "VAT_EQUALS_RATE_X_HT":
        rate = fm.get("vat_rate")
        terms, op = [f"{(rate.value_text or '?') if rate else '?'} %", _val(fm.get("total_ht"))], "×"
    elif ch.code == "PAYABLE_EQUALS_DEBIT":
        # expected = bank debit, observed = net payable printed on the invoice
        return Calc(ch.code, ch.ok, [], "", ch.observed, ch.expected, ch.message)
    return Calc(ch.code, ch.ok, terms, op, ch.expected, ch.observed, ch.message)


EQUATION_CODES = {"TTC_EQUALS_HT_PLUS_VAT", "PAYABLE_EQUALS_TTC_PLUS_STAMP", "VAT_EQUALS_RATE_X_HT",
                  "PAYABLE_EQUALS_DEBIT"}


_RECTIFIED = re.compile(r"[\s_/-]*R(?:ECT\w*)?\d*$", re.I)


def _norm(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _version_pairs(view: CaseView, docs: dict[int, DocumentOut],
                   fbd: dict[int, dict[str, FieldOut]]) -> list[tuple[DocumentOut, DocumentOut]]:
    """(old, new) invoice versions, from what B resolved (replaces_id) or, while both are still active and
    waiting for the firm's choice, from what was read: "rectifies_invoice", or "A-103-R" next to "A-103"
    from the same supplier. Display only: B decides which version counts."""
    pairs: list[tuple[DocumentOut, DocumentOut]] = []
    for d in view.documents:
        if d.replaces_id and d.replaces_id in docs:
            pairs.append((docs[d.replaces_id], d))
    seen = {(a.id, b.id) for a, b in pairs} | {(b.id, a.id) for a, b in pairs}
    invoices = [(doc_id, fm) for doc_id, fm in fbd.items()
                if doc_id in docs and docs[doc_id].status in (DocStatus.ACTIVE, DocStatus.SUPERSEDED)]
    by_number = {_norm(_val(fm.get("invoice_number"))): doc_id for doc_id, fm in invoices}
    for doc_id, fm in invoices:
        number = (fm.get("invoice_number").value_text or "") if fm.get("invoice_number") else ""
        target = fm.get("rectifies_invoice")
        old_id = by_number.get(_norm(target.value_text)) if target and target.value_text else None
        if old_id is None and number and _RECTIFIED.search(number):
            base = _RECTIFIED.sub("", number)
            cand = by_number.get(_norm(base)) if base and _norm(base) != _norm(number) else None
            if cand is not None and _norm(_val(fbd[cand].get("supplier_name"))) == _norm(_val(fm.get("supplier_name"))):
                old_id = cand
        if old_id and old_id != doc_id and (old_id, doc_id) not in seen:
            pairs.append((docs[old_id], docs[doc_id]))
            seen |= {(old_id, doc_id), (doc_id, old_id)}
    return pairs


def _versions(view: CaseView, docs: dict[int, DocumentOut], fbd: dict[int, dict[str, FieldOut]],
              link_by_doc: dict[int, LinkOut]) -> list[Version]:
    out = []
    for old, new in _version_pairs(view, docs, fbd):
        fo, fn = fbd.get(old.id, {}), fbd.get(new.id, {})
        rows = [(name, _val(fo.get(name)), _val(fn.get(name)), _val(fo.get(name)) != _val(fn.get(name)))
                for name in VERSION_FIELDS if name in fo or name in fn]
        lk = link_by_doc.get(new.id) or link_by_doc.get(old.id)
        consequence = "pending" if lk is None else ("resolved" if lk.status == "justified" else "still_conflict")
        v = Version(old, new, rows, consequence, lk,
                    old_label=_val(fo.get("invoice_number")) if fo.get("invoice_number") else old.original_name,
                    new_label=_val(fn.get("invoice_number")) if fn.get("invoice_number") else new.original_name)
        if v.to_confirm:
            v.consequence = "to_confirm"
        out.append(v)
    return out


def apply_comparison(v: Version, compared: list[dict], money: set[str], fmt) -> None:
    """Replace the field rows with B's compare_versions(...) result: [{field, a, b, changed}]."""
    rows = []
    for item in compared:
        name = str(item.get("field", ""))

        def show(x):
            if x is None or x == "":
                return "—"
            return fmt(x) if isinstance(x, int) and name in money else str(x)
        rows.append((name, show(item.get("a")), show(item.get("b")), bool(item.get("changed"))))
    if rows:
        v.rows = rows


def _target(inp: dict, docs: dict[int, DocumentOut], lines: dict[int, BankLineOut]) -> str:
    parts = []
    doc = docs.get(inp.get("document_id")) if isinstance(inp.get("document_id"), int) else None
    line = lines.get(inp.get("bank_line_id")) if isinstance(inp.get("bank_line_id"), int) else None
    if line:
        parts.append(f"{line.op_date.strftime('%d/%m') if line.op_date else ''} {line.label} "
                     f"{line.amount_display}".strip())
    if doc:
        parts.append(f"« {doc.original_name} »")
    for k in ("period",):  # the intent is already in words in the observation
        if isinstance(inp.get(k), str) and inp[k]:
            parts.append(inp[k])
    return " → ".join(parts)


def _journal_history(line: JournalLineOut, by_id: dict[int, JournalLineOut]) -> list[JournalLineOut]:
    """Older versions of a journal line (replaces_id chain), newest first: originals stay visible, struck through."""
    out, seen, cur = [], {line.id}, line
    while cur.replaces_id and cur.replaces_id in by_id and cur.replaces_id not in seen:
        cur = by_id[cur.replaces_id]
        seen.add(cur.id)
        out.append(cur)
    return out


_REFUSED = re.compile(r"^\s*refus|refusé|rejeté|rejetée|arguments illisibles", re.I)
# Step where the agent reads the firm's rejection reason (C: name in REQUESTS-C.md; these are the names announced)
REJECTION_TOOLS = {"motif_refus", "refus_expert", "refus_precedent", "last_rejection", "prise_en_compte_refus"}
_REJECTION = re.compile(r"proposition précédente|motif du refus|a refusé la proposition", re.I)
_JOURNAL_GAPS = re.compile(r"(\d+)\s*écart\(s\)", re.I)


def _highlight(tool: str, observation: str | None) -> str | None:
    """The two moments the pitch shows: the code refusing the model, and the Excel gap still open.
    Read from the agent's own trace (tool name + the French summary C writes); nothing is decided here."""
    obs = observation or ""
    if tool in REJECTION_TOOLS or _REJECTION.search(obs):
        return "rejection"
    if tool == "outil_refuse" or _REFUSED.search(obs):
        return "refused"
    if tool == "check_journal":
        m = _JOURNAL_GAPS.search(obs)
        if m and int(m.group(1)) > 0:
            return "journal_open"
    return None


_KINDS = {
    "read": {"read_documents", "read_journal", "list_documents", "list_bank_lines", "ingest", "extract_invoice"},
    "understand": {"understand_request", "controle_periode", "reponse_sans_outil"},
    "search": {"find_candidates"},
    "match": {"link", "rapprochement_evident"},
    "check": {"get_alerts", "check_journal", "resolve_versions", "classify_scope", "actions_ouvertes"},
    "draft": {"propose_reminder", "propose_clarification", "propose_summary"},
    "security": {"security_alert", "outil_refuse"},
    "rules": {"complete_par_regle", "stub"},
    "cost": {"cout_modele"},
    "decision": REJECTION_TOOLS | {"confirm_version", "attente_cabinet", "version_a_confirmer"},
}
_TOOL_KIND = {tool: kind for kind, tools in _KINDS.items() for tool in tools}
_BAD_OBS = re.compile(r"→\s*(missing|conflict)\b|\b(manquante?|écart de|injoignable|illisible|floue)\b", re.I)
_WARN_OBS = re.compile(r"→\s*review\b|à vérifier|à préciser|ambigu|indisponible|attente", re.I)


_AMT = r"([\d   ]+,\d{3})"
_INTENTS = {"missing_documents": "pièces manquantes", "summary": "synthèse du mois", "status": "état du dossier",
            "vat": "préparation de la TVA"}


def _plain(tool: str, obs: str, highlight: str | None) -> str | None:
    """Display only (A, v2.5): what the step means for an accountant who is not a computer person.
    Built from the agent's own trace text; when nothing is recognised, the card keeps the technical text."""
    o = obs or ""
    if highlight == "refused":
        return "Le système a bloqué une action non autorisée de l'IA. Rien n'a été envoyé."
    if highlight == "rejection":
        return "Votre refus et son motif ont été transmis à l'IA pour le prochain message."
    if tool == "read_documents":
        return "Lecture des fichiers reçus." + (" Une photo est floue : une copie lisible sera demandée."
                                                if re.search(r"floue|illisible", o, re.I) else "")
    if tool == "read_journal":
        return "Lecture du journal des achats (Excel)."
    if tool == "list_bank_lines":
        m = re.search(r"(\d+) débit\(s\) à justifier", o)
        return f"{m.group(1)} paiement(s) à vérifier sur le relevé bancaire." if m else "Lecture du relevé bancaire."
    if tool == "classify_scope":
        return ("Aucun frais bancaire ni salaire à mettre de côté." if "aucune ligne" in o
                else "Frais bancaires ou salaires mis de côté : pas de facture attendue pour eux.")
    if tool == "extract_invoice":
        if "déjà lue" in o:
            return "Facture déjà lue auparavant : rien à refaire."
        if "saisi(s) par le cabinet" in o:
            return "Valeurs saisies par le cabinet reprises telles quelles."
        if "À VÉRIFIER" in o or "copie lisible demandée" in o:
            return "Photo non lue automatiquement : le cabinet saisit les valeurs."
        m = re.search(r":\s*(.+?) n° (\S+) du (\S+), net à payer " + _AMT, o)
        where = "Photo lue sur cet ordinateur" if "OCR local" in o else "Facture lue"
        if m:
            check = " Certaines valeurs sont à vérifier." if "à vérifier" in o else ""
            return f"{where} : {m.group(1)}, n° {m.group(2)}, {m.group(4).strip()} TND à payer.{check}"
        return where + "."
    if tool == "link":
        m = re.search(r"« (.+?) » " + _AMT + r" → (\w+)", o)
        if m:
            what = f"Paiement « {m.group(1)} » de {m.group(2).strip()} TND"
            return what + {"justified": " : la facture correspond.",
                           "missing": " : aucune facture trouvée.",
                           "conflict": " : la facture ne correspond pas au montant payé.",
                           "review": " : plusieurs factures possibles, à vérifier."}.get(m.group(3), ".")
    if tool == "check_journal":
        m = re.search(r"(\d+) ligne\(s\) conforme\(s\), (\d+) écart", o)
        if m:
            return f"Journal Excel comparé à la banque : {m.group(1)} ligne(s) correcte(s), {m.group(2)} écart(s)."
    if tool == "understand_request":
        if "ambigu" in o:
            return "La période demandée n'est pas claire : une question sera posée au client."
        m = re.search(r"Intention « (\w+) », période (\d{4})-(\d{2})", o)
        if m:
            return f"Demande comprise : {_INTENTS.get(m.group(1), m.group(1))} pour {m.group(3)}/{m.group(2)}."
    if tool == "get_alerts":
        m = re.search(r"(\d+) alerte", o)
        return f"Bilan : {m.group(1)} point(s) à régler." if m else None
    if tool == "resolve_versions":
        return ("Recherche de doublons et de factures corrigées : rien à signaler." if "aucune" in o
                else "Doublon ou facture corrigée repéré : voir le détail.")
    if tool in ("propose_reminder", "propose_summary", "propose_clarification"):
        return "Message préparé pour le client. Il attend votre validation : rien n'est envoyé sans vous."
    if tool == "security_alert":
        return "Une pièce contient une consigne cachée adressée à l'IA : elle a été ignorée."
    if tool == "actions_ouvertes":
        return ("Tous les paiements sont traités : le système autorise la préparation du message."
                if "ambiguë" not in o else "Période floue : le système n'autorise qu'une question au client.")
    if tool == "controle_periode":
        m = re.search(r"Hors période : (\S+) : Facture datée du (\S+)", o)
        if m:
            return f"La facture {m.group(1)} est datée du {m.group(2).rstrip(',')}, hors de la période : gardée, mais pas comptée."
        return "Vérification des dates des factures par rapport à la période."
    if tool == "complete_par_regle":
        return "Travail terminé par les règles automatiques du système."
    if tool == "attente_cabinet":
        return "Rien à demander au client : c'est au cabinet d'agir."
    if tool == "collecte_du_mois":
        return "Factures gardées pendant le mois ; le relevé bancaire sera demandé à la fin du mois."
    if tool in ("version_a_confirmer", "confirm_version"):
        return "Une facture corrigée est arrivée : le cabinet choisit la version à garder."
    if tool == "reponse_sans_outil":
        return "L'IA a répondu hors cadre : le système lui a redemandé."
    if tool == "cout_modele":
        m = re.search(r"(\d+) appel", o)
        return f"Coût : {m.group(1)} appel(s) à l'IA locale, 0 TND." if m else None
    return None


def _tone_kind(tool: str, observation: str | None, highlight: str | None) -> tuple[str, str]:
    """Display only (A, premium trace): which icon and which colour a step gets. Read from the trace C wrote;
    nothing is decided here. Red = the code blocked something or a real problem; amber = to look at; green = normal."""
    kind = _TOOL_KIND.get(tool, "check")
    obs = observation or ""
    if highlight == "refused" or kind == "security":
        return "bad", kind
    if highlight == "rejection":
        return "info", "decision"
    if highlight == "journal_open":
        return "warn", kind
    if kind == "cost":
        return "muted", kind
    if kind == "draft":
        return "draft", kind
    if kind == "decision":
        return "info", kind
    if _BAD_OBS.search(obs):
        return "bad", kind
    if _WARN_OBS.search(obs):
        return "warn", kind
    return "ok", kind


def _photo_entries(view: CaseView, fbd: dict[int, dict[str, FieldOut]]) -> list[PhotoEntry]:
    out = []
    # B (v1.9): « photo à saisir par le cabinet » on the case = the photo may have no field at all yet
    cabinet_photo = "photo à saisir" in (view.case.status_reason or "").lower()
    for d in view.documents:
        if not (d.mime or "").startswith("image/") or d.status != DocStatus.ACTIVE:
            continue
        fm = fbd.get(d.id, {})
        values = [(n, fm.get(n)) for n in PHOTO_FIELDS]
        missing = any(f is None or not (f.value_display or f.value_text) for _, f in values)
        asked = "vérifier" in (d.status_reason or "").lower()
        if asked or (missing and (fm or cabinet_photo)):
            out.append(PhotoEntry(d, values, needed=True))
    return out


def _changes(pending: list[ProposalOut], older: list[ProposalOut]) -> dict[int, Change]:
    out = {}
    for p in pending:
        prev = max((o for o in older if o.kind == p.kind and o.id != p.id), key=lambda o: o.id, default=None)
        if prev is None:
            continue
        # line sets, not a positional diff: a line that only moved is not a change (ndiff showed it as − and +)
        a = [" ".join(ln.split()) for ln in (prev.subject + "\n" + prev.body).splitlines() if ln.strip()]
        b = [" ".join(ln.split()) for ln in (p.subject + "\n" + p.body).splitlines() if ln.strip()]
        out[p.id] = Change(prev, [ln for ln in b if ln not in set(a)][:8], [ln for ln in a if ln not in set(b)][:8])
    return out


def _local(dt: datetime) -> datetime:
    """Stored in UTC (SQLite gives it back naive): show the laptop's local time (Monastir)."""
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone()


def _current_run(steps: list[Step]) -> list[Step]:
    """A re-run keeps the same revision: show only the steps of the run in progress, which starts with
    read_documents (the agent's first step), not the end of the previous run."""
    starts = [i for i, s in enumerate(steps) if s.tool == "read_documents"]
    return steps[starts[-1]:] if starts else steps


def _uncounted(view: CaseView, fbd: dict[int, dict[str, FieldOut]], link_by_doc: dict) -> list[Uncounted]:
    out_of_period = {c.document_id for c in view.checks if c.code == "INVOICE_DATE_IN_PERIOD" and not c.ok}
    out = []
    for d in view.documents:
        if d.family != "invoice" or d.status != DocStatus.ACTIVE:
            continue
        lk = link_by_doc.get(d.id)
        if lk is not None and lk.status == "justified":
            continue
        fm = fbd.get(d.id, {})
        pay = next((fm[n] for n in ("amount_payable", "total_ttc") if fm.get(n) and fm[n].value_display), None)
        num = fm["invoice_number"].value_text if fm.get("invoice_number") else None
        reason = ("unc_period" if d.id in out_of_period else "unc_no_values" if pay is None
                  else "unc_gap" if lk is not None else "unc_no_debit")
        out.append(Uncounted(d.id, d.original_name, num, pay.value_display if pay else None, reason))
    return out


def build_review(view: CaseView, line_id: int | None, doc_id: int | None,
                 journal_id: int | None = None) -> Review:
    docs = {d.id: d for d in view.documents}
    lines = {b.id: b for b in view.bank_lines}
    fbd = _fields_by_doc(view)
    link_by_line = {lk.bank_line_id: lk for lk in view.links}
    link_by_doc = {lk.document_id: lk for lk in view.links if lk.document_id}

    journal_by_id = {j.id: j for j in view.journal_lines}
    active_journal = sorted((j for j in view.journal_lines if j.active), key=lambda j: (j.sheet or "", j.row_index))
    rows, out_of_scope = [], []
    for b in view.bank_lines:
        lk = link_by_line.get(b.id)
        row = Row(b, lk, docs.get(lk.document_id) if lk and lk.document_id else None,
                  [j for j in active_journal if j.bank_line_id == b.id])
        (rows if b.in_scope else out_of_scope).append(row)
    # problems first; at equal status a journal gap comes first (3/3 justified can still hide an Excel gap)
    rows.sort(key=lambda r: (STATUS_ORDER.get(r.link.status if r.link else None, 3), not r.journal_problem,
                             r.line.row_index))
    shown = {j.id for r in rows + out_of_scope for j in r.journal}
    journal_unmatched = [j for j in active_journal if j.id not in shown]

    selected_journal = journal_by_id.get(journal_id) if journal_id else None
    if selected_journal and line_id is None and selected_journal.bank_line_id:
        line_id = selected_journal.bank_line_id
    selected_row = next((r for r in rows + out_of_scope if r.line.id == line_id), None) if line_id else None
    if selected_row is None and doc_id is None and journal_id is None and rows:
        selected_row = rows[0]  # open on the most serious problem: what the jury should see first
    if selected_journal is None and journal_id is None and selected_row and selected_row.journal:
        selected_journal = next((j for j in selected_row.journal if j.status in JOURNAL_PROBLEMS),
                                selected_row.journal[0])
    selected_doc = docs.get(doc_id) if doc_id else (selected_row.doc if selected_row else None)
    if doc_id and selected_row is None:
        selected_row = next((r for r in rows if r.doc and r.doc.id == doc_id), None)

    fields, calcs, other = [], [], []
    if selected_doc:
        fm = fbd.get(selected_doc.id, {})
        fields = [fm[n] for n in FIELD_ORDER if n in fm] + [f for n, f in fm.items() if n not in FIELD_ORDER]
        doc_checks = [c for c in view.checks if c.document_id == selected_doc.id and
                      (c.bank_line_id is None or (selected_row and c.bank_line_id == selected_row.line.id))]
        for ch in sorted(doc_checks, key=lambda c: c.ok):  # failures first
            if ch.code in EQUATION_CODES:
                calcs.append(_calc(ch, fm))
            else:
                other.append(ch)

    steps: dict[int, list[Step]] = {}
    for s in view.steps:
        try:
            inp = json.loads(s.input_json or "{}")
        except ValueError:
            inp = {}
        steps.setdefault(s.revision, []).append(Step(
            s.step_no, s.revision, s.tool, _target(inp if isinstance(inp, dict) else {}, docs, lines),
            s.output_summary, s.rationale, _local(s.created_at).strftime("%H:%M:%S"), _highlight(s.tool, s.output_summary)))
        st = steps[s.revision][-1]
        st.tone, st.kind = _tone_kind(st.tool, st.observation, st.highlight)
        st.plain = _plain(st.tool, st.observation or "", st.highlight)

    journal_line = journal_payable = None
    if selected_journal and selected_journal.bank_line_id in lines:
        journal_line = lines[selected_journal.bank_line_id]
        lk = link_by_line.get(journal_line.id)
        if lk and lk.document_id:
            journal_payable = fbd.get(lk.document_id, {}).get("amount_payable")

    current = _current_run(steps.get(view.case.revision, []))
    rules_completed = any(s.tool == "complete_par_regle" for s in current) and \
        "injoignable" not in (view.case.status_reason or "").lower()

    pending = [p for p in view.proposals if p.status == "pending"]
    stale = [p for p in view.proposals if p.status == "stale"]
    history = [p for p in view.proposals if p.status in {"approved", "rejected"}]
    is_stub = any(s.tool == "stub" for s in view.steps) or any("[STUB" in p.body for p in pending)
    return Review(rows=rows, out_of_scope=out_of_scope, selected_row=selected_row, selected_doc=selected_doc,
                  fields=fields, calcs=calcs, other_checks=other,
                  versions=_versions(view, docs, fbd, link_by_doc),
                  steps_by_rev=sorted(steps.items(), reverse=True), pending=pending, stale=stale[:1],
                  history=history, is_stub=is_stub, docs=docs,
                  live=_current_run(steps.get(view.case.revision, [])) if view.case.status == "analyzing" else [],
                  journal_unmatched=journal_unmatched, selected_journal=selected_journal,
                  journal_history=_journal_history(selected_journal, journal_by_id) if selected_journal else [],
                  photo_entries=_photo_entries(view, fbd), changes=_changes(pending, stale + history),
                  journal_line=journal_line, journal_payable=journal_payable, rules_completed=rules_completed,
                  uncounted=_uncounted(view, fbd, link_by_doc), no_bank=not view.bank_lines)


def client_doc_state(d: DocumentOut) -> str:
    """Words a client understands for each document status."""
    return {DocStatus.ACTIVE: "doc_active", DocStatus.DUPLICATE: "doc_duplicate",
            DocStatus.SUPERSEDED: "doc_superseded", DocStatus.UNREADABLE: "doc_unreadable",
            DocStatus.REJECTED: "doc_rejected"}.get(d.status, "doc_active")
